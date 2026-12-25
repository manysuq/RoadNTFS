#!/usr/bin/env python3
"""Actual drain-before-new mutation cuts for allocation7/grow12/free13,
MOVE11 incl same staged nonresident inode, and index10/14/15/16.
Independent existing raw NTFS oracles; all private regular image clones.
"""
import pathlib,tempfile,os,struct,importlib.util
import run as vm
def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+".py"))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod
jt=load("journal-test");rt=load("resident-test");ct=load("create-test")
a=load("allocation-test");g=load("grow-test");f=load("free-one-test")
nt=load("nameedit-test");mv=load("moveedit-test")
ic=load("index-create-test");ir=load("index-resize-test");im=load("index-name-test")
B=4096
def guest(mode,disk,cut=False,writable=True,cfg=None):
    d=disk.parent;arc=vm.initramfs("stagingnew-"+mode,d);log=d/(mode+".log")
    vm.qemu(arc,[disk],log,writable=writable,fault_config=cfg,cut_marker="STAGINGNEW_POWER_CUT_READY" if cut else None)
    assert ("STAGINGNEW_POWER_CUT_READY" if cut else "STAGINGNEW_GUEST=PASS") in log.read_text()
    vm.persist(log,"stagingnew-"+mode)
def patches():
    return [(off,bytes((i*19+phase*37+73)%251 for i in range(n))) for phase,off,n in ((0,13,37),(1,101,19))]
def patched(raw,runs):
    for off,b in patches():jt.payload_at(raw,runs,off,b)
def synthetic_after_data(root,seed,runs):
    _,view=jt.new_guest_dir(root,"oracle-after-prior-data",seed)
    assert runs[0][0]==0 and runs[0][2]>=B
    for off,b in patches():a.write_patch(view,runs[0][1]+off,b)
    return view
def nonresident_move(seed,img,base,slot):
    hdr=ct.header(img,base,slot);state,kind,num,seq,par,pseq,entries,old,new=hdr
    assert state==2 and kind==11 and len(entries)==4
    raw=img.read_bytes();dest,dseq,n=struct.unpack_from("<QQI",raw,base+slot*B+108);assert n==0
    target,rs=rt.record_loc(seed,num);parent,_=rt.record_loc(seed,par);dparent,_=rt.record_loc(seed,dest);dirty,_=rt.record_loc(seed,3)
    plan=[x//B*B for x in (dirty,target,parent,dparent)]
    assert len(set(plan))==4 and [x[0] for x in entries]==plan
    raw=seed.read_bytes()
    for disk,picture in zip(plan,old):assert raw[disk:disk+B]==picture
    r0=rt.decoded(old[1],target%B,rs);r1=rt.decoded(new[1],target%B,rs)
    for r in (r0,r1):assert struct.unpack_from("<HH",r,16)==(seq,1)
    for typ in (0x50,0x80):
        _,attr0=a.get_attr(r0,typ);_,attr1=a.get_attr(r1,typ)
        assert attr0==attr1
    _,data=a.get_attr(r1,0x80);assert data[8]==1 and struct.unpack_from("<QQQ",data,40)==(8192,8192,8192)
    at,n=rt.attr_value(r0,0x30);k0=r0[at:at+n]
    at,n=rt.attr_value(r1,0x30);k1=r1[at:at+n]
    assert struct.unpack_from("<Q",k0)[0]==par|(pseq<<48)
    assert struct.unpack_from("<Q",k1)[0]==dest|(dseq<<48)
    assert k0[66:].decode("utf-16le")=="native-renamed.bin" and k1[66:].decode("utf-16le")=="n.bin"
    assert struct.unpack_from("<QQ",k1,40)==(8192,8192)
    ref=num|(seq<<48);src=("native-renamed.bin",ref,k0);dst=("n.bin",ref,k1)
    oldsrc=nt.index(rt.decoded(old[2],parent%B,rs));newsrc=nt.index(rt.decoded(new[2],parent%B,rs))
    olddst=nt.index(rt.decoded(old[3],dparent%B,rs));newdst=nt.index(rt.decoded(new[3],dparent%B,rs))
    assert src in oldsrc and newsrc==[x for x in oldsrc if x!=src]
    assert dst in newdst and olddst==[x for x in newdst if x!=dst]
    for i,where in ((1,target),(2,parent),(3,dparent)):
        off=where%B;assert new[i][:off]==old[i][:off] and new[i][off+rs:]==old[i][off+rs:]
    exp=bytearray(old[0]);rt.dirty(exp,dirty%B,rs);assert exp==new[0]
    print("Independent same staged nonresident inode MOVE: preserved exact DATA/run/security, source/dest I30/FN, dirty.")
    return plan,old,new
def run_case(root,seed,jbase,op,target,oracle):
    seed_sha=vm.sha(seed);state=jt.latest(seed,jbase);assert state[1]==0
    runs=jt.mapping(seed,target);assert runs and runs[0][0]==0 and runs[0][2]>=B
    with tempfile.TemporaryDirectory(prefix=op+"-",dir=root) as temp:
        case=pathlib.Path(temp);d,img=jt.new_guest_dir(case,"run",seed)
        guest(op,img,cut=True)
        status=jt.latest(img,jbase);assert status[1]==0 and status[0]==state[0]+5,(op,status,state)
        slot=1-status[2]
        hdr=ct.header(img,jbase,slot);assert hdr[0]==2
        expected=jt.normalized(seed,jbase);patched(expected,runs)
        # For grow/free of the same previously staged inode, the metadata
        # transaction's independent OLD image includes the already durable
        # prior data write. Construct that exact oracle view on a disposable
        # clone, never on a mounted/actual output volume.
        view=synthetic_after_data(case,seed,runs) if op in ("grow","free") else seed
        plan,old,new=oracle(view,img,jbase,hdr,slot)
        for loc,picture in zip(plan[1:],new[1:]):expected[loc:loc+B]=picture
        assert jt.normalized(img,jbase)==expected,op
        ans=vm.sha(img);d,verify=jt.new_guest_dir(case,"verify",img)
        guest("verify-"+op,verify,writable=False);assert vm.sha(verify)==ans
        print("Independent staged data then new metadata kind",hdr[1],"exact raw + native RO:",op,flush=True)
    assert vm.sha(seed)==seed_sha
def main():
    if os.geteuid()==0:raise RuntimeError("no root")
    os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError("no symlink")
        p.mkdir(exist_ok=True)
    vm.run("make","-j2")
    vm.complex_images()
    original=vm.IMAGES/"complex.img";before=vm.sha(original)
    with tempfile.TemporaryDirectory(prefix="stagingnew-",dir=vm.TMP) as path:
        root=pathlib.Path(path)
        # Dual mounts must not share different durability modes. Test fresh
        # marker-free geometry and a proven journal image with exact identity.
        guard=root/"mode-raw";guard.mkdir();disk=guard/"volume.img";vm.format_image(disk,32*1024**2)
        sha=vm.sha(disk);guest("mode-raw",disk);assert vm.sha(disk)==sha
        print("Shared superblock raw/RO/RW mode checks: byte-identical image, clean unload.",flush=True)
        # Agent's own independently proven stale free-cluster seed.
        ar=root/"allocation";ar.mkdir();clean,jbase=a.prepare(ar)
        run_case(root,clean,jbase,"alloc","occupied.bin",
                 lambda seed,img,base,hdr,slot:(a.oracle(seed,img,base,hdr,slot),hdr[-2],hdr[-1]))
        _,promoted=jt.new_guest_dir(ar,"promoted",clean);a.guest("success",promoted);a.native_bytes(promoted,clean)
        guard=root/"mode-journal";guard.mkdir();_,disk=jt.new_guest_dir(guard,"run",promoted)
        sha=vm.sha(disk);guest("mode-journal",disk);assert vm.sha(disk)==sha==vm.sha(promoted)
        print("Shared superblock journal/deferred/init mismatch checks: byte-identical image, clean unload.",flush=True)
        # No successful metadata mutation: no-op and early unsupported
        # mode/permission/unlink guards must not commit an older window.
        with tempfile.TemporaryDirectory(prefix="refuse-",dir=root) as temp:
            _,refused=jt.new_guest_dir(pathlib.Path(temp),"run",promoted)
            before_refuse=vm.sha(promoted);guest("refuse",refused,cut=True)
            assert vm.sha(refused)==before_refuse==vm.sha(promoted)
            print("No-op truncate and early permission/mode/unlink refusals: exact raw identity; pending data not drained.",flush=True)
        # A real target write failure while draining must never start the
        # following metadata operation. Recover exact old data and MFT.
        with tempfile.TemporaryDirectory(prefix="grow-drain-fault-",dir=root) as temp:
            case=pathlib.Path(temp);d,failed=jt.new_guest_dir(case,"run",promoted)
            prior=jt.latest(promoted,jbase);runs=jt.mapping(promoted,a.TARGET)
            assert len(runs)==1 and runs[0][2]==B
            guest("grow-fail",failed,cut=True,cfg=jt.conf(d/"fault.conf",runs[0][1]//512))
            info=jt.latest(failed,jbase);assert info[0]==prior[0]+1 and info[1]==1
            raw=failed.read_bytes();header=jbase+info[2]*B
            version,=struct.unpack_from("<I",raw,header+8);assert version==3
            kind,=struct.unpack_from("<I",raw,header+104);assert kind==1  # KIND_DATA, not metadata
            assert struct.unpack_from("<I",raw,header+68)==(1,)
            assert struct.unpack_from("<QQ",raw,header+88)==(13,107)
            where,crc,_=struct.unpack_from("<QII",raw,header+128)
            assert where==runs[0][1] and crc==jt.crc32c(raw[jbase+2*B:jbase+3*B])
            old=jt.normalized(promoted,jbase);new=old.copy();patched(new,runs)
            actual=jt.normalized(failed,jbase);expected=old.copy()
            for i in range(runs[0][1],runs[0][1]+B):
                assert actual[i] in (old[i],new[i]);expected[i]=actual[i]
            assert expected==actual
            _,recovered=jt.new_guest_dir(case,"recover",failed);guest("recover-grow",recovered)
            assert jt.latest(recovered,jbase)[1]==0 and jt.normalized(recovered,jbase)==old
            assert vm.run("ntfscat",recovered,"/"+a.TARGET,capture_output=True).stdout==vm.run("ntfscat",promoted,"/"+a.TARGET,capture_output=True).stdout
            print("Actual staged-target EIO before same-inode grow: only pending data PREPARED, no metadata change, exact old recovery/native bytes.",flush=True)
        run_case(root,promoted,jbase,"grow",a.TARGET,
                 lambda seed,img,base,hdr,slot:(g.oracle(seed,img,base,hdr,slot=slot),hdr[-2],hdr[-1]))
        run_case(root,promoted,jbase,"free",a.TARGET,
                 lambda seed,img,base,hdr,slot:(f.oracle(seed,img,base,hdr,slot),hdr[-2],hdr[-1]))
        # Native plain nonresident and resident cross-parent MOVE seed.
        mr=root/"move";mr.mkdir();d,seed=jt.new_guest_dir(mr,"native-prep",original)
        log=d/"prep.log";vm.qemu(vm.initramfs("ns-prep",d),[seed],log,writable=True);assert "NS_PREP=PASS" in log.read_text()
        payload=d/"payload.bin";vm.exclusive(payload,data=bytes((i*37)%251 for i in range(8192)))
        tiny=d/"pad";vm.exclusive(tiny,data=b"x")
        for i in range(3):vm.run("ntfscp","-f",seed,tiny,f"/reserve/pad-{i}.txt")
        vm.run("ntfscp","-f",seed,payload,"/sandbox/native.bin")
        jbase=jt.mapping(seed,jt.JNAME)[0][1]
        _,clean=jt.new_guest_dir(mr,"init",seed);mv.guest("init-keep",clean);mv.native_rename_oracle(seed,clean)
        def resident_move(seed,img,base,hdr,slot):
            status,plan,old,new=mv.oracle(seed,img,base,slot);return plan,old,new
        run_case(root,clean,jbase,"move","sandbox/native-renamed.bin",resident_move)
        run_case(root,clean,jbase,"move-data","sandbox/native-renamed.bin",
                 lambda seed,img,base,hdr,slot:nonresident_move(seed,img,base,slot))
        # Nonresident INDX leaf index mutations, same proven native fixture.
        ix=root/"indexed";ix.mkdir();d=ix/"native-prep";d.mkdir();seed=d/"volume.img";vm.format_image(seed,64*1024**2)
        log=d/"prep.log";vm.qemu(vm.initramfs("index-create-prep",d),[seed],log,writable=True);assert "INDEX_PREP=PASS" in log.read_text()
        jbase=jt.mapping(seed,jt.JNAME)[0][1]
        _,empty=jt.new_guest_dir(ix,"base",seed);ic.guest("base",empty)
        run_case(root,empty,jbase,"index-create","reserve/crosslink-src",
                 lambda seed,img,base,hdr,slot:(ic.oracle(seed,hdr),hdr[-2],hdr[-1]))
        _,created=jt.new_guest_dir(ix,"created",empty);ic.guest("success",created)
        _,ready=jt.new_guest_dir(ix,"ready",created);ir.guest("init",ready)
        run_case(root,ready,jbase,"index-resize","reserve/crosslink-src",
                 lambda seed,img,base,hdr,slot:(ir.oracle(seed,hdr),hdr[-2],hdr[-1]))
        for op in ("rename","unlink"):
            run_case(root,ready,jbase,"index-"+op,"reserve/crosslink-src",
                     lambda seed,img,base,hdr,slot:(im.oracle(seed,hdr,op),hdr[-2],hdr[-1]))
    assert vm.sha(original)==before
    print("STAGINGNEW_SUITE=PASS: all original fixtures unchanged.")
if __name__=="__main__":main()
