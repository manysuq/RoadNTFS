#!/usr/bin/env python3
"""Verified pending-log recovery barrier: private regular QEMU images only."""
import argparse
import importlib.util
import os
import pathlib
import re
import tempfile
import run as vm

def load(name):
    p=pathlib.Path(__file__).with_name(name+".py")
    spec=importlib.util.spec_from_file_location(name,p)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
epoch=load("redo-epoch-test")
m2=epoch.m2;frag=epoch.frag;B=m2.B
PEER=pathlib.Path.home()/"projects/rust-ntfs-kernel-epoch/tmp/redo-epoch-suite-f8gk05ea"
SOURCE=epoch.SEED
INIT=PEER/"options/volume.img"
PENDING=PEER/"cut/volume.img"
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--cold-only",action="store_true");args=ap.parse_args()
    if os.geteuid()==0:raise RuntimeError("No host root tests")
    os.chdir(vm.ROOT);frag.guard()
    for p in (SOURCE,INIT,PENDING):
        vm.regular(p);assert p.is_file() and not p.is_symlink() and p.stat().st_nlink==1
    hashes={p:vm.sha(p) for p in (SOURCE,INIT,PENDING)}
    assert hashes[SOURCE]==epoch.SEED_SHA
    module=vm.sha(vm.ROOT/"rust_ntfs.ko")
    _,num,ds,runs=frag.layout_info(SOURCE,frag.oldbytes);assert len(runs)==32
    base=m2.mapping(SOURCE,m2.JNAME)[0][1]
    epoch.exact(SOURCE,INIT,base,frag.oldbytes,0)
    assert m2.mapping(SOURCE,"occupied.bin")==[(0,8768*B,B)]
    raw=PENDING.read_bytes();assert raw[8768*B:8769*B]==b"O"*B
    assert epoch.tail(raw,base)[1]==0
    epoch.check_pair(raw,base,num,ds)
    assert m2.norm(raw,base)==m2.norm(SOURCE.read_bytes(),base)
    root=pathlib.Path(tempfile.mkdtemp(prefix="redo-replay-guard-",dir=vm.TMP))
    print("REPLAY_GUARD_DIR",root,"module",module,"inputs",hashes,flush=True)
    def stage(tag,seed,mode,cut=False,warm=False,home_failure=False):
        frag.guard();img=m2.clone(root,tag,seed);d=img.parent
        cfg=d/"fault.conf"
        if warm:
            epoch.conf(cfg,"postflush",0)
            if home_failure:
                sec=ds[0]*(B//512)
                with cfg.open("ab") as f:
                    f.write(f'\n[inject-error]\nevent = "write_aio"\niotype = "write"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{sec}"\n'.encode())
        else:
            vm.exclusive(cfg,data=b'[inject-error]\nevent = "flush_to_disk"\niotype = "flush"\nerrno = "5"\nonce = "on"\nimmediately = "on"\n')
        arc=vm.initramfs("redo-replay-"+mode,d)
        log=d/(mode+".log")
        vm.qemu(arc,[img],log,writable=True,fault_config=cfg,cut_marker="REPLAY_GUARD_CUT_READY" if cut else None)
        s=log.read_text()
        assert ("REPLAY_GUARD_CUT_READY" if cut else "REPLAY_GUARD_GUEST=PASS") in s,s[-3000:]
        vm.persist(log,"redo-replay-"+mode)
        return img,s
    def trace(s,expected,positive_write):
        t=s.split("EPOCH_TRACE_BEGIN",1)[1].split("EPOCH_TRACE_END",1)[0]
        fs=list(re.finditer(r"block_rq_complete: \d+,\d+ F\w* \(\) \d+ \+ 0 .*?\[(-?\d+)\]",t))
        writes=list(re.finditer(r"block_rq_issue: \d+,\d+ W\w* \d+ \(\) \d+ \+ ([1-9]\d*) ",t))
        assert fs and int(fs[0].group(1))==expected,t
        if positive_write:
            assert writes and fs[0].start()<writes[0].start(),t
        else:
            assert not writes,t
        print("actual recovery trace first durable FLUSH result",expected,"positive home/tail issue after flush" if positive_write else "NO WRITE",flush=True)
    if not args.cold_only:
        img,s=stage("warm",INIT,"warm",warm=True)
        assert "PASS: both callers EIO after ambiguous commit" in s and "PASS: warm remount succeeded without reboot" in s
        trace(s,0,True);epoch.exact(SOURCE,img,base,epoch.want(),2)
        print("actual same-device warm remount after failed final marker flush, exact native recovery",flush=True)
        img,s=stage("warm-home-fail",INIT,"warm-home-fail",True,True,True)
        assert "PASS: warm recovery after durable replay barrier, home WRITE EIO" in s
        trace(s,0,True)
        sector=ds[0]*(B//512)
        assert re.search(fr"I/O error, dev vda, sector {sector} op 0x1:\(WRITE\)",s)
        raw=img.read_bytes()
        assert epoch.tail(raw,base)[1]==0;epoch.check_pair(raw,base,num,ds)
        changed=epoch.old_or_new_home(SOURCE,img,base,ds,epoch.want())
        rec=m2.clone(root,"warm-home-recovery",img);epoch.guest("recover-new",rec);epoch.exact(SOURCE,rec,base,epoch.want(),2)
        print("actual warm remount home WRITE EIO then cut, exact recovered group, changed raw blocks",changed,flush=True)
    img,s=stage("replay-flush-fail",PENDING,"recover-flush-fail",True)
    assert "PASS: verified pending replay preflush EIO, mount refused" in s
    trace(s,-5,False)
    assert img.read_bytes()==PENDING.read_bytes(),"failed recovery barrier mutated image"
    rec=m2.clone(root,"replay-flush-recovery",img);epoch.guest("recover-new",rec);epoch.exact(SOURCE,rec,base,epoch.want(),2)
    assert all(vm.sha(p)==h for p,h in hashes.items()) and vm.sha(vm.ROOT/"rust_ntfs.ko")==module
    print("REPLAY_GUARD_COLD=PASS" if args.cold_only else "REPLAY_GUARD_SUITE=PASS",root,flush=True)
if __name__=="__main__":main()
