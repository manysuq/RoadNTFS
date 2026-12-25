#!/usr/bin/env python3
"""Resident growth/truncate actual VM and independent raw metadata oracle."""
import pathlib
import tempfile
import struct
import importlib.util
import run as vm
def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+".py"))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod
jt=load("journal-test");rt=load("resident-test");ct=load("create-test");ms=load("metadata-fault-sweep")
B=4096
def guest(variant,disk,cfg=None,cut=False,allow_complete=False):
    d=disk.parent;arc=vm.initramfs("resize-"+variant,d);log=d/(variant+".log")
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,
            cut_marker="JOURNAL_POWER_CUT_READY" if cut else None,
            completed_marker="METADATA_FAULT_SWEEP_COMPLETE" if allow_complete else None)
    output=log.read_text()
    actual_cut="JOURNAL_POWER_CUT_READY" in output
    if cut and not (allow_complete and "METADATA_FAULT_SWEEP_COMPLETE" in output):
        assert actual_cut
    else:
        if allow_complete:assert "I/O error, dev" not in output
        assert "RESIZE_GUEST=PASS" in output
    vm.persist(log,"resize-"+variant)
    return actual_cut

def oracle(seed,failed,base,hdr,slot=None):
    state,kind,num,seq,par,pseq,entries,old,new=hdr
    assert kind==4 and len(entries)==3 and state in (1,2)
    raw=failed.read_bytes()
    if slot is None:slot=jt.latest(failed,base)[2]
    args=struct.unpack_from("<QQI",raw,base+slot*B+108)
    assert args==(20,12,8),args
    target,rs=rt.record_loc(seed,num);parent,_=rt.record_loc(seed,par);dirty,_=rt.record_loc(seed,3)
    plan=[dirty//B*B,target//B*B,parent//B*B]
    assert [x[0] for x in entries]==plan
    raw=seed.read_bytes()
    for disk,a in zip(plan,old):assert raw[disk:disk+B]==a
    rec=rt.decoded(new[1],target%B,rs)
    assert struct.unpack_from("<H",rec,16)[0]==seq
    at,n=rt.attr_value(rec,0x80)
    assert n==20 and rec[at:at+n]==b"base"+b"\x00"*8+b"NEWDATA!"
    at,n=rt.attr_value(rec,0x30);key=rec[at:at+n]
    assert struct.unpack_from("<QQ",key,40)==(20,20)
    oldrec=rt.decoded(old[1],target%B,rs);at,n=rt.attr_value(oldrec,0x80);assert oldrec[at:at+n]==b"base"
    parent_rec=rt.decoded(new[2],parent%B,rs)
    at=struct.unpack_from("<H",parent_rec,20)[0]
    index=None
    while struct.unpack_from("<I",parent_rec,at)[0]!=0xffffffff:
        typ,l=struct.unpack_from("<II",parent_rec,at)
        if typ==0x90:
            n,vo=struct.unpack_from("<IH",parent_rec,at+16);index=parent_rec[at+vo:at+vo+n];break
        at+=l
    assert index
    h=index[16:];pos,used,allocated=struct.unpack_from("<III",h);found=False
    while pos<used:
        ref,l,kl,flags=struct.unpack_from("<QHHH",h,pos)
        if flags==2:break
        if ref==num|(seq<<48):
            assert h[pos+16:pos+16+kl]==key
            found=True
        pos+=l
    assert found
    for i,loc in [(1,target),(2,parent)]:
        off=loc%B
        assert new[i][:off]==old[i][:off] and new[i][off+rs:]==old[i][off+rs:]
    expected_dirty=bytearray(old[0]);rt.dirty(expected_dirty,dirty%B,rs);assert expected_dirty==new[0]
    print("Independent resident DATA, zero gap, FILE_NAME sizes, parent I30 duplicate key and dirty oracle all correct.")
    return plan

def main():
    if vm.os.geteuid()==0:raise RuntimeError("Do not run host script as root")
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError("No symlink directories")
        p.mkdir(exist_ok=True)
    vm.simple();vm.complex_images();vm.run("make","-j2")
    source=vm.IMAGES/"complex.img";before=vm.sha(source)
    with tempfile.TemporaryDirectory(prefix="resize-suite-",dir=vm.TMP) as path:
        root=pathlib.Path(path);d,seed=jt.new_guest_dir(root,"native-prep",source)
        log=d/"prep.log";vm.qemu(vm.initramfs("ns-prep",d),[seed],log,writable=True);assert "NS_PREP=PASS" in log.read_text()
        runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN
        jbase=runs[0][1]
        d,clean=jt.new_guest_dir(root,"init",seed);guest("init",clean)
        assert jt.latest(clean,jbase)[1]==0
        def inspect(img,slot=None):
            h=ct.header(img,jbase,slot)
            plan=oracle(clean,img,jbase,h,slot)
            return h[0],plan,h[-2],h[-1]
        ms.sweep(root,clean,jbase,"resize",guest,"fail","recover-old","recover-new","recovery-fail",inspect)
    assert vm.sha(source)==before
    print("RESIZE_SUITE=PASS: original synthetic seed unchanged.")
if __name__=="__main__":main()
