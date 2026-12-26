#!/usr/bin/env python3
"""Actual async ordinary redo guest tests; only private regular synthetic images."""
import os,pathlib,tempfile,importlib.util
import run as vm
spec=importlib.util.spec_from_file_location("m2",pathlib.Path(__file__).with_name("redo-m2-test.py"))
m2=importlib.util.module_from_spec(spec);spec.loader.exec_module(m2)
B=m2.B
def guest(kind,img,config=None,cut=False):
    d=img.parent;arc=vm.initramfs("redo-m3-"+kind,d);log=d/(kind+".log")
    vm.qemu(arc,[img],log,writable=True,fault_config=config,
            cut_marker="REDO_M3_POWER_CUT_READY" if cut else None)
    if cut:assert "REDO_M3_POWER_CUT_READY" in log.read_text()
    else:assert "REDO_M3_GUEST=PASS" in log.read_text(),log.read_text()[-4000:]
    vm.persist(log,"redo-m3-"+kind)
def main():
    if os.geteuid()==0:raise RuntimeError("No host root tests")
    os.chdir(vm.ROOT)
    # Exact M2 verified synthetic source, only make private regular clones.
    source=vm.TMP/"redo-m2-suite-7x_9bf2w"/"init"/"volume.img"
    before=vm.sha(source);root=pathlib.Path(tempfile.mkdtemp(prefix="redo-m3-suite-",dir=vm.TMP))
    print("Private suite:",root,flush=True)
    data=m2.mapping(source,"large.bin");runs=m2.mapping(source,m2.JNAME)
    assert len(runs)==1 and runs[0][2]==m2.JLEN;base=runs[0][1]
    initial=m2.norm(source.read_bytes(),base)
    # Actual overlapping partial writes while two markers remain durable
    # and home bytes are still old, then abrupt cut immediately after ACK.
    image=m2.clone(root,"success-cut",source);guest("success-cut",image,cut=True)
    raw=image.read_bytes()
    assert m2.latest(raw,base)[1]==1,"worker already checkpointed; no genuine early ACK fixture"
    assert m2.marker(raw,base,2) and m2.marker(raw,base,3)
    assert m2.norm(raw,base)==initial,"home changed before early ACK cut"
    want=initial.copy();m2.patch(want,data,B-7,b"\xa1"*(B+17));m2.patch(want,data,B+3,b"\xb2"*19)
    rec=m2.clone(root,"recovered-success",image);guest("recover-success",rec)
    raw=rec.read_bytes();assert m2.norm(raw,base)==want and m2.latest(raw,base)[1]==3
    print("M3 actual two ACKs before any home checkpoint, exact overlay + recovery",flush=True)
    # Worker-only home write fault after durable successful pwrite.
    image=m2.clone(root,"worker-fail",source)
    fault=image.parent/"fault.conf";m2.conf(fault,data[0][1])
    guest("worker-fail",image,fault,True)
    raw=image.read_bytes();assert m2.marker(raw,base,2) and m2.latest(raw,base)[1]==1
    want=initial.copy();m2.patch(want,data,0,b"\xc3"*(3*B))
    rec=m2.clone(root,"recovered-worker",image);guest("recover-worker",rec)
    raw=rec.read_bytes();assert m2.norm(raw,base)==want and m2.latest(raw,base)[1]==2
    print("M3 actual background I/O error after ACK, recovered exact new",flush=True)
    # Ordinary wrap and clean shutdown, mixed partial write/read.
    image=m2.clone(root,"clean",source);guest("clean",image)
    want=initial.copy()
    for i in range(24):m2.patch(want,data,B-13+(i%4)*19,bytes([0x40+i])*(B+27))
    raw=image.read_bytes();assert m2.norm(raw,base)==want and m2.latest(raw,base)[1]==25
    assert vm.sha(source)==before
    print("M3 24 ordinary partial commits, exact clean drain/native data; REDO_M3_SUITE=PASS",flush=True)
if __name__=="__main__":main()
