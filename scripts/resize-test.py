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
jt=load("journal-test");rt=load("resident-test");ct=load("create-test")
B=4096
def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs("resize-"+variant,d);log=d/(variant+".log")
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker="JOURNAL_POWER_CUT_READY" if cut else None)
    if cut:assert "JOURNAL_POWER_CUT_READY" in log.read_text()
    else:assert "RESIZE_GUEST=PASS" in log.read_text()
    vm.persist(log,"resize-"+variant)
def oracle(seed,failed,base,hdr):
    state,kind,num,seq,par,pseq,entries,old,new=hdr
    assert kind==4 and len(entries)==3 and state in (1,2)
    raw=failed.read_bytes();slot=jt.latest(failed,base)[2]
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
        baseline=jt.normalized(clean,jbase)
        # 6 old/new payload writes, PREPARED(7), dirty(8), target(9),
        # parent(10), COMMITTED(11), dirty-clear(12), CLEAN(13).
        scenarios=[("parent",10,1,2,False),("commit",11,1,3,False),
                   ("dirty-clear",12,2,3,True),("clean-header",13,2,3,True)]
        for label,ordinal,expected_state,applied,committed in scenarios:
            d,failed=jt.new_guest_dir(root,label+"-failure",clean)
            guest("fail",failed,ct.ordinal_conf(d/"fault.conf",ordinal),cut=True)
            hdr=ct.header(failed,jbase);assert hdr[0]==expected_state
            plan=oracle(clean,failed,jbase,hdr)
            old,new=hdr[-2:];pending=baseline.copy()
            for i in range(applied):pending[plan[i]:plan[i]+B]=new[i]
            if label=="clean-header":pending[plan[0]:plan[0]+B]=old[0]
            assert jt.normalized(failed,jbase)==pending
            expected_new=baseline.copy()
            for i in range(1,3):expected_new[plan[i]:plan[i]+B]=new[i]
            src=failed
            if label=="commit":
                d,interrupted=jt.new_guest_dir(root,"rollback-failure",failed)
                guest("recovery-fail",interrupted,rt.config(d/"fault.conf",plan[2]//512),cut=True)
                assert jt.latest(interrupted,jbase)[1]==1
                pending[plan[1]:plan[1]+B]=old[1];assert jt.normalized(interrupted,jbase)==pending
                src=interrupted
            d,recovered=jt.new_guest_dir(root,label+"-recover",src)
            guest("recover-new" if committed else "recover-old",recovered)
            assert jt.latest(recovered,jbase)[1]==0
            assert jt.normalized(recovered,jbase)==(expected_new if committed else baseline)
            print("Exact whole-volume resident resize rollback/finalization after",label,"interruption.")
    assert vm.sha(source)==before
    print("RESIZE_SUITE=PASS: original synthetic seed unchanged.")
if __name__=="__main__":main()
