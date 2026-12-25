#!/usr/bin/env python3
"""Real QEMU cuts after data staging + each supported metadata mutation.
Independent metadata-specific old/new oracles prove drain before mutation.
"""
import pathlib,tempfile,os,struct,importlib.util
import run as vm
def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+".py"))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod
jt=load("journal-test");rt=load("resident-test");ct=load("create-test");nt=load("nameedit-test")
rst=load("resize-test");dt=load("diredit-test")
B=4096
def guest(mode,disk,cut=False,writable=True):
    d=disk.parent;arc=vm.initramfs("deferredmeta-"+mode,d);log=d/(mode+".log")
    vm.qemu(arc,[disk],log,writable=writable,cut_marker="DEFERMETA_POWER_CUT_READY" if cut else None)
    assert ("DEFERMETA_POWER_CUT_READY" if cut else "DEFERMETA_GUEST=PASS") in log.read_text()
    vm.persist(log,"deferredmeta-"+mode)
def patch(raw,runs,phase,off,size):
    jt.payload_at(raw,runs,off,bytes((j*19+phase*37+73)%251 for j in range(size)))
def data_expected(raw,runs):
    patch(raw,runs,0,17,8192);patch(raw,runs,1,B+123,5000);patch(raw,runs,2,3*B,B)
def truncate_oracle(seed,disk,base,hdr,slot):
    state,kind,num,seq,par,pseq,entries,old,new=hdr
    assert state==2 and kind==4 and len(entries)==3
    with vm.regular(disk).open("rb") as f:f.seek(base+slot*B+108);args=struct.unpack("<QQI",f.read(20))
    assert args==(2,0,0),args
    target,rs=rt.record_loc(seed,num);parent,_=rt.record_loc(seed,par);dirty,_=rt.record_loc(seed,3)
    plan=[dirty//B*B,target//B*B,parent//B*B]
    assert [x[0] for x in entries]==plan
    raw=seed.read_bytes()
    for a,b in zip(plan,old):assert raw[a:a+B]==b
    before=rt.decoded(old[1],target%B,rs);after=rt.decoded(new[1],target%B,rs)
    at,n=rt.attr_value(before,0x80);assert before[at:at+n]==b"base"
    at,n=rt.attr_value(after,0x80);assert n==2 and after[at:at+n]==b"ba"
    at,n=rt.attr_value(after,0x30);key=after[at:at+n]
    assert struct.unpack_from("<QQ",key,40)==(2,2)
    ref=num|(seq<<48)
    oldkeys=nt.index(rt.decoded(old[2],parent%B,rs));newkeys=nt.index(rt.decoded(new[2],parent%B,rs))
    assert ("resize.txt",ref,key) in newkeys
    assert [x for x in oldkeys if x[1]!=ref]==[x for x in newkeys if x[1]!=ref]
    for i,loc in [(1,target),(2,parent)]:
        off=loc%B;assert new[i][:off]==old[i][:off] and new[i][off+rs:]==old[i][off+rs:]
    exp=bytearray(old[0]);rt.dirty(exp,dirty%B,rs);assert exp==new[0]
    return plan
def resident_oracle(seed,disk,base,slot,expected):
    target,rs=rt.record_loc(seed,rt.inode(seed,"sandbox/resize.txt"));dirty,_=rt.record_loc(seed,3)
    plan=[dirty//B*B,target//B*B];raw=seed.read_bytes()
    old=[raw[a:a+B] for a in plan]
    dirty_new=bytearray(old[0]);rt.dirty(dirty_new,dirty%B,rs)
    rt.patch_resident(expected,target,rs,0,b"TEST")
    new=[dirty_new,expected[plan[1]:plan[1]+B]]
    with vm.regular(disk).open("rb") as f:
        f.seek(base+slot*B);h=f.read(B)
        assert h[:8]==b"RNTFSU01" and jt.crc32c(h[:-4])==struct.unpack_from("<I",h,B-4)[0]
        assert struct.unpack_from("<I",h,12)[0]==2 and struct.unpack_from("<I",h,104)[0]==2
        assert struct.unpack_from("<I",h,68)[0]==2
        for i,(off,a,b) in enumerate(zip(plan,old,new)):
            assert struct.unpack_from("<QII",h,128+i*16)==(off,jt.crc32c(a),jt.crc32c(b))
            f.seek(base+(2+i)*B);assert f.read(B)==a
def main():
    if os.geteuid()==0:raise RuntimeError("no root")
    os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError("no symlink")
        p.mkdir(exist_ok=True)
    vm.complex_images();vm.run("make","-j2")
    original=vm.IMAGES/"complex.img";before=vm.sha(original)
    with tempfile.TemporaryDirectory(prefix="deferredmeta-",dir=vm.TMP) as path:
        root=pathlib.Path(path);d,seed=jt.new_guest_dir(root,"native-prep",original)
        log=d/"prep.log";vm.qemu(vm.initramfs("ns-prep",d),[seed],log,writable=True)
        assert "NS_PREP=PASS" in log.read_text()
        jr=jt.mapping(seed,jt.JNAME);assert len(jr)==1 and jr[0][0]==0 and jr[0][2]==jt.JLEN
        jbase=jr[0][1];runs=jt.mapping(seed,"bench.bin")
        setups={}
        for name in ("empty","resize","victim","dir"):
            d,disk=jt.new_guest_dir(root,"setup-"+name,seed);guest("setup-"+name,disk)
            setups[name]=disk
        for op,setup in (("create","empty"),("resident","resize"),("extend","resize"),("truncate","resize"),
                         ("rename","victim"),("unlink","victim"),("mkdir","empty"),("rmdir","dir")):
            clean=setups[setup];clean_sha=vm.sha(clean);state=jt.latest(clean,jbase);assert state[1]==0
            with tempfile.TemporaryDirectory(prefix=op+"-",dir=root) as temp:
                case=pathlib.Path(temp);d,disk=jt.new_guest_dir(case,"run",clean)
                guest(op,disk,cut=True)
                st=jt.latest(disk,jbase)
                # Exactly one coalesced data transaction followed by one
                # metadata transaction, even though no fsync/read occurred.
                assert st[1]==0 and st[0]==state[0]+5,(op,st,state)
                slot=1-st[2]
                expected=jt.normalized(clean,jbase);data_expected(expected,runs)
                if op=="resident":
                    resident_oracle(clean,disk,jbase,slot,expected)
                else:
                    hdr=ct.header(disk,jbase,slot)
                    if op=="create":plan=ct.independent_create_oracle(clean,disk,jbase,hdr)
                    elif op=="extend":plan=rst.oracle(clean,disk,jbase,hdr,slot)
                    elif op=="truncate":plan=truncate_oracle(clean,disk,jbase,hdr,slot)
                    elif op in ("rename","unlink"):plan=nt.oracle(clean,hdr,op)
                    else:plan=dt.oracle(clean,hdr,op)
                    for off,b in zip(plan[1:],hdr[-1][1:]):expected[off:off+B]=b
                assert jt.normalized(disk,jbase)==expected,op
                digest=vm.sha(disk)
                # Fresh readonly clone for native guest, avoiding old archive
                # directory collisions and proving no further modifications.
                d,verify=jt.new_guest_dir(case,"verify",disk);guest("verify-"+op,verify,writable=False)
                assert vm.sha(verify)==digest
                print("Independent exact data then metadata durability, native RO verified:",op,st)
            assert vm.sha(clean)==clean_sha
        clean=setups["resize"];checksum=vm.sha(clean)
        with tempfile.TemporaryDirectory(prefix="concurrent-",dir=root) as temp:
            case=pathlib.Path(temp);d,disk=jt.new_guest_dir(case,"run",clean)
            guest("stress",disk)
            assert jt.latest(disk,jbase)[1]==0
            before_data=vm.run("ntfscat",clean,"/bench.bin",capture_output=True).stdout
            after_data=vm.run("ntfscat",disk,"/bench.bin",capture_output=True).stdout
            expected=bytearray(before_data)
            for block in range(128):
                expected[block*B:(block+1)*B]=bytes((block*13+j*7+19)%251 for j in range(B))
            assert after_data==expected
            assert vm.run("ntfscat",disk,"/sandbox/resize.txt",capture_output=True).stdout==b"DONE"
            assert vm.sha(clean)==checksum
            print("Concurrent data writer, reader and metadata mutation: exact native data, clean teardown.")
    assert vm.sha(original)==before
    print("DEFERMETA_SUITE=PASS: all original fixtures unchanged.")
if __name__=="__main__":main()
