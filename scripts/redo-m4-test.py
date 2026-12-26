#!/usr/bin/env python3
"""Actual explicit durable fences and whole-record checkpoint coalescing."""
import os,pathlib,tempfile,importlib.util,re
import run as vm
spec=importlib.util.spec_from_file_location("m3",pathlib.Path(__file__).with_name("redo-m3-test.py"))
m3=importlib.util.module_from_spec(spec);spec.loader.exec_module(m3)
m2=m3.m2;B=m2.B
def guest(kind,img,config=None,cut=False):
    d=img.parent;arc=vm.initramfs("redo-m4-"+kind,d);log=d/(kind+".log")
    vm.qemu(arc,[img],log,writable=True,fault_config=config,
            cut_marker="REDO_M3_POWER_CUT_READY" if cut else None)
    s=log.read_text()
    if cut:assert "REDO_M3_POWER_CUT_READY" in s
    else:assert "REDO_M3_GUEST=PASS" in s,s[-4000:]
    vm.persist(log,"redo-m4-"+kind);return s
def main():
    if os.geteuid()==0:raise RuntimeError("No host root tests")
    os.chdir(vm.ROOT)
    source=vm.TMP/"redo-m2-suite-7x_9bf2w"/"init"/"volume.img"
    before=vm.sha(source);root=pathlib.Path(tempfile.mkdtemp(prefix="redo-m4-suite-",dir=vm.TMP))
    print("Private suite:",root,flush=True)
    data=m2.mapping(source,"large.bin");runs=m2.mapping(source,m2.JNAME)
    assert len(runs)==1 and runs[0][2]==m2.JLEN;base=runs[0][1]
    initial=m2.norm(source.read_bytes(),base)
    image=m2.clone(root,"fence-cut",source);s=guest("fence-cut",image,cut=True)
    assert "already durable ACK fsync fence" in s and "already durable ACK syncfs fence" in s
    raw=image.read_bytes()
    assert m2.latest(raw,base)[1]==1,"not an early-durable-fence proof: worker already retired"
    assert m2.marker(raw,base,2) and m2.marker(raw,base,3) and m2.norm(raw,base)==initial
    want=initial.copy();m2.patch(want,data,B-7,b"\xa1"*(B+17));m2.patch(want,data,B+3,b"\xb2"*19)
    rec=m2.clone(root,"recovered-fence",image);m3.guest("recover-success",rec)
    raw=rec.read_bytes();assert m2.norm(raw,base)==want and m2.latest(raw,base)[1]==3
    print("M4 actual pwrite+fsync+syncfs ACK while raw home OLD, exact replay",flush=True)
    image=m2.clone(root,"worker-fail",source)
    fault=image.parent/"fault.conf";m2.conf(fault,data[0][1])
    guest("worker-fail",image,fault,True)
    raw=image.read_bytes();assert m2.marker(raw,base,2) and m2.latest(raw,base)[1]==1
    want=initial.copy();m2.patch(want,data,0,b"\xc3"*(3*B))
    rec=m2.clone(root,"recovered-worker",image);m3.guest("recover-worker",rec)
    raw=rec.read_bytes();assert m2.norm(raw,base)==want and m2.latest(raw,base)[1]==2
    print("M4 worker EIO after ACK with optimized fences, exact new recovery",flush=True)
    image=m2.clone(root,"clean",source);s=guest("clean",image)
    skipped=int(re.search(r"REDO_COALESCED_RECORDS=(\d+)",s).group(1));assert skipped>0
    want=initial.copy()
    for i in range(24):m2.patch(want,data,B-13+(i%4)*19,bytes([0x40+i])*(B+27))
    m2.patch(want,data,0,b"\x8f"*(128*1024))
    raw=image.read_bytes();assert m2.norm(raw,base)==want and m2.latest(raw,base)[1]==41
    assert vm.sha(source)==before
    print("M4 40 actual commits, wholly superseded records skipped",skipped,"whole raw exact; REDO_M4_SUITE=PASS",flush=True)
if __name__=="__main__":main()
