#!/usr/bin/env python3
"""Actual explicit SI timestamps on disposable images, full raw journal oracle."""
import argparse,pathlib,tempfile,struct,os,shutil,importlib.util
import run as vm
def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
a=load('allocation-test');jt,rt,ct=a.jt,a.rt,a.ct;ms=load('metadata-fault-sweep');B=a.B
def guest(mode,img,cfg=None,cut=False,allow_complete=False):
    d=img.parent;arc=vm.initramfs("timesw-"+mode,d);log=d/(mode+".log")
    vm.qemu(arc,[img],log,writable=True,fault_config=cfg,cut_marker="JOURNAL_POWER_CUT_READY" if cut else None,
            completed_marker="METADATA_FAULT_SWEEP_COMPLETE" if allow_complete else None)
    out=log.read_text();actual="JOURNAL_POWER_CUT_READY" in out
    if cut and not (allow_complete and "METADATA_FAULT_SWEEP_COMPLETE" in out):assert actual
    else:assert "TIMESW_GUEST=PASS" in out
    vm.persist(log,'timesw-'+mode);return actual
def filetime(sec,nsec):return (sec+11644473600)*10_000_000+nsec//100
def oracle(clean,img,base,slot=None):
    state,kind,num,seq,mask,one,entries,old,new=ct.header(img,base,slot)
    assert kind==26 and mask==3 and one==1 and len(entries)==2
    assert num==rt.inode(clean,a.TARGET)
    at,rs=rt.record_loc(clean,num);dirty,_=rt.record_loc(clean,3)
    plan=[dirty//B*B,at//B*B];assert [e[0] for e in entries]==plan
    oldrec=rt.decoded(old[1],at%B,rs);newrec=rt.decoded(new[1],at%B,rs)
    assert struct.unpack_from('<H',oldrec,16)[0]==seq
    off,n=rt.attr_value(oldrec,0x10);assert n in (48,72)
    assert rt.attr_value(newrec,0x10)==(off,n)
    orig=struct.unpack_from('<QQQQ',oldrec,off);changed=struct.unpack_from('<QQQQ',newrec,off)
    assert orig[0]==changed[0] and 0<changed[2]<2**63
    assert orig[1]==filetime(1700000001,234567800) and orig[3]==filetime(1700000000,123456700)
    assert changed[1]==filetime(1720000001,876543200) and changed[3]==filetime(1720000000,987654300)
    # Independent raw reconstruction: only SI selected values/ctime and
    # precisely resealed USA; every other MFT record/FN/data byte identical.
    want=bytearray(old[1]);struct.pack_into('<QQQQ',oldrec,off,*changed)
    want[at%B:at%B+rs]=rt.seal(oldrec);assert want==new[1]
    want=bytearray(old[0]);rt.dirty(want,dirty%B,rs);assert want==new[0]
    print("Independent exact dirty/target USA SI-only oracle; FN/I30/DATA/all other bytes untouched.",flush=True)
    return state,plan,old,new
def main():
    p=argparse.ArgumentParser();p.add_argument('--smoke-only',action='store_true');p.add_argument('--keep',action='store_true');args=p.parse_args()
    if os.geteuid()==0:raise RuntimeError("Never host root")
    os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);os.environ.setdefault("RNTFS_CPUSET","0-1");vm.run("make","-j2")
    root=pathlib.Path(tempfile.mkdtemp(prefix="timesw-",dir=vm.TMP));success=False
    try:
        seed,base=a.prepare(root);before=vm.sha(seed)
        _,smoke=jt.new_guest_dir(root,"smoke",seed);guest("smoke",smoke)
        _,clean=jt.new_guest_dir(root,"old-times",seed);guest("init",clean)
        assert vm.sha(seed)==before
        if not args.smoke_only:
            ms.sweep(root,clean,base,"timesw",guest,"fail","recover-old","recover-new","recovery-fail",
                     lambda img,slot=None:oracle(clean,img,base,slot))
        print("TIMES_WRITE_SUITE=PASS: original synthetic baseline unchanged",flush=True);success=True
    finally:
        if success and not args.keep:shutil.rmtree(root)
        else:print("Preserved synthetic fixture",root,flush=True)
if __name__=="__main__":main()
