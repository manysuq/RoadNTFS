#!/usr/bin/env python3
"""Actual resident I30 create with MFT bitmap reuse, stock NTFS oracle,
interrupted metadata transactions and exact old/new raw-block checks."""
import pathlib
import tempfile
import struct
import re
import importlib.util
import run as vm

def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+".py"))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod
jt=load("journal-test")
rt=load("resident-test")
B=4096
def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs("create-"+variant,d);log=d/(variant+".log")
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker="JOURNAL_POWER_CUT_READY" if cut else None)
    if cut:assert "JOURNAL_POWER_CUT_READY" in log.read_text()
    else:assert "CREATE_GUEST=PASS" in log.read_text()
    vm.persist(log,"create-"+variant)

def ordinal_conf(path,ordinal):
    text=f'[inject-error]\nevent = "write_aio"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nstate = "{ordinal}"\n'
    for i in range(1,ordinal):
        text+=f'\n[set-state]\nevent = "write_aio"\nstate = "{i}"\nnew_state = "{i+1}"\n'
    vm.exclusive(path,data=text.encode());return path

def header(img,base):
    generation,state,slot=jt.latest(img,base)
    raw=img.read_bytes()
    h=raw[base+slot*B:base+(slot+1)*B]
    count=struct.unpack_from("<I",h,68)[0]
    number=struct.unpack_from("<Q",h,72)[0];seq=struct.unpack_from("<H",h,80)[0]
    parent,pseq=struct.unpack_from("<QQ",h,88)
    kind=struct.unpack_from("<I",h,104)[0]
    entries=[struct.unpack_from("<QII",h,128+i*16) for i in range(count)]
    old=[raw[base+(2+i)*B:base+(3+i)*B] for i in range(count)]
    new=[raw[base+(2+count+i)*B:base+(3+count+i)*B] for i in range(count)]
    for (disk,crc,ncrc),a,b in zip(entries,old,new):
        assert jt.crc32c(a)==crc and jt.crc32c(b)==ncrc
    return state,kind,number,seq,parent,pseq,entries,old,new

def bitmap_loc(img,n):
    _,pairs=rt.mftmap(img)
    text=vm.run("ntfscluster","-I","0",img,capture_output=True,text=True).stdout
    bmp=text.split("0xb0 - non-resident")[1]
    bp=[(int(v)*B,int(l)*B,int(k)*B) for v,l,k in re.findall(r"^\s*(\d+)\s+(\d+)\s+(\d+)\s*$",bmp,re.M)]
    off=n//8
    for v,l,k in bp:
        if v<=off<v+k:return l+off-v
    raise RuntimeError("bitmap mapping")

def independent_create_oracle(seed,failed,base,hdr):
    state,kind,num,seq,par,pseq,entries,old,new=hdr
    assert kind==3 and len(entries)==4 and state in (1,2)
    target,rs=rt.record_loc(seed,num);parent,_=rt.record_loc(seed,par);dirty,_=rt.record_loc(seed,3)
    bitmap=bitmap_loc(seed,num)
    plan=[dirty//B*B,target//B*B,bitmap//B*B,parent//B*B]
    assert [x[0] for x in entries]==plan
    raw=seed.read_bytes()
    for disk,a in zip(plan,old):assert raw[disk:disk+B]==a
    rec=rt.decoded(new[1],target%B,rs)
    assert struct.unpack_from("<HH",rec,16)==(seq,1)
    assert struct.unpack_from("<H",rec,22)[0]==1
    at,n=rt.attr_value(rec,0x80);assert n==0
    at,n=rt.attr_value(rec,0x30);key=rec[at:at+n]
    assert struct.unpack_from("<Q",key,0)[0]==(par|(pseq<<48))
    assert key[66:].decode("utf-16le")=="gamma.txt"
    parent_rec=rt.decoded(new[3],parent%B,rs)
    # Independent parse of named resident $I30, because attr_value expects
    # unnamed attribute. Check key and file reference without Rust parser.
    at=struct.unpack_from("<H",parent_rec,20)[0]
    index=None
    while struct.unpack_from("<I",parent_rec,at)[0]!=0xffffffff:
        typ,l=struct.unpack_from("<II",parent_rec,at)
        if typ==0x90:
            n,vo=struct.unpack_from("<IH",parent_rec,at+16);index=parent_rec[at+vo:at+vo+n];break
        at+=l
    assert index
    h=index[16:];pos,used,allocated=struct.unpack_from("<III",h)
    names=[];found=False
    while pos<used:
        ref,l,kl,flags=struct.unpack_from("<QHHH",h,pos)
        if flags==2:break
        k=h[pos+16:pos+16+kl]
        name=k[66:].decode("utf-16le");names.append(name)
        if name=="gamma.txt":
            assert ref==num|(seq<<48) and k==key
            found=True
        pos+=l
    assert found and names==sorted(names,key=str.upper)
    assert old[2][bitmap%B]&(1<<(num%8))==0
    expected_bitmap=bytearray(old[2]);expected_bitmap[bitmap%B]|=1<<(num%8)
    assert new[2]==expected_bitmap
    for idx,loc in [(1,target),(3,parent)]:
        off=loc%B
        assert new[idx][:off]==old[idx][:off] and new[idx][off+rs:]==old[idx][off+rs:]
    expected_dirty=bytearray(old[0]);rt.dirty(expected_dirty,dirty%B,rs)
    assert expected_dirty==new[0]
    print("Independent MFT record, resident I30 order, bitmap single-bit and dirty oracle all correct.")
    return plan

def main():
    if vm.os.geteuid()==0:raise RuntimeError("Do not run host script as root")
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError("No symlink directories")
        p.mkdir(exist_ok=True)
    vm.simple();vm.complex_images();vm.run("make","-j2")
    source=vm.IMAGES/"complex.img";before=vm.sha(source)
    with tempfile.TemporaryDirectory(prefix="create-suite-",dir=vm.TMP) as path:
        root=pathlib.Path(path);d,seed=jt.new_guest_dir(root,"native-prep",source)
        log=d/"prep.log";vm.qemu(vm.initramfs("ns-prep",d),[seed],log,writable=True)
        assert "NS_PREP=PASS" in log.read_text()
        runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN
        jbase=runs[0][1]
        d,clean=jt.new_guest_dir(root,"init",seed);guest("init",clean)
        assert jt.latest(clean,jbase)[1]==0
        baseline=jt.normalized(clean,jbase)
        # 8 old/new image writes, PREPARED(9), dirty(10), MFT(11),
        # bitmap(12), parent(13), COMMITTED(14), dirty-clear(15), CLEAN(16).
        scenarios=[("bitmap",12,1,2,False),("parent",13,1,3,False),
                   ("commit",14,1,4,False),("dirty-clear",15,2,4,True),
                   ("clean-header",16,2,4,True)]
        for label,ordinal,expected_state,applied,committed in scenarios:
            d,failed=jt.new_guest_dir(root,label+"-failure",clean)
            guest("fail",failed,ordinal_conf(d/"fault.conf",ordinal),cut=True)
            hdr=header(failed,jbase)
            assert hdr[0]==expected_state
            plan=independent_create_oracle(clean,failed,jbase,hdr)
            old,new=hdr[-2:]
            pending=baseline.copy()
            for i in range(applied):pending[plan[i]:plan[i]+B]=new[i]
            if label=="clean-header":pending[plan[0]:plan[0]+B]=old[0]
            assert jt.normalized(failed,jbase)==pending
            expected_new=baseline.copy()
            for i in range(1,4):expected_new[plan[i]:plan[i]+B]=new[i]
            src=failed
            if label=="commit":
                d,interrupted=jt.new_guest_dir(root,"rollback-failure",failed)
                guest("recovery-fail",interrupted,rt.config(d/"fault.conf",plan[2]//512),cut=True)
                assert jt.latest(interrupted,jbase)[1]==1
                pending[plan[1]:plan[1]+B]=old[1]
                assert jt.normalized(interrupted,jbase)==pending
                src=interrupted
            d,recovered=jt.new_guest_dir(root,label+"-recover",src)
            guest("recover-new" if committed else "recover-old",recovered)
            assert jt.latest(recovered,jbase)[1]==0
            assert jt.normalized(recovered,jbase)==(expected_new if committed else baseline)
            print("Exact whole-volume bounded create rollback/finalization after",label,"interruption.")
    assert vm.sha(source)==before
    print("CREATE_SUITE=PASS: original synthetic seed unchanged.")
if __name__=="__main__":main()
