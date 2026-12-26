#!/usr/bin/env python3
"""Actual 33-block descriptor+payload submit, private guest images only."""
import os,pathlib,tempfile,importlib.util,struct
import run as vm
spec=importlib.util.spec_from_file_location("m4",pathlib.Path(__file__).with_name("redo-m4-test.py"))
m4=importlib.util.module_from_spec(spec);spec.loader.exec_module(m4)
m2=m4.m2;B=m2.B
def guest(kind,img,config=None,cut=False):
    d=img.parent;arc=vm.initramfs("redo-m5-"+kind,d);log=d/(kind+".log")
    vm.qemu(arc,[img],log,writable=True,fault_config=config,cut_marker="REDO_M3_POWER_CUT_READY" if cut else None)
    if cut:assert "REDO_M3_POWER_CUT_READY" in log.read_text()
    else:assert "REDO_M3_GUEST=PASS" in log.read_text()
    vm.persist(log,"redo-m5-"+kind)
def main():
    if os.geteuid()==0:raise RuntimeError("No host root tests")
    os.chdir(vm.ROOT)
    source=vm.TMP/"redo-m2-suite-7x_9bf2w"/"init"/"volume.img"
    before=vm.sha(source);root=pathlib.Path(tempfile.mkdtemp(prefix="redo-m5-suite-",dir=vm.TMP))
    print("Private suite:",root,flush=True)
    data=m2.mapping(source,"large.bin");runs=m2.mapping(source,m2.JNAME)
    assert len(runs)==1 and runs[0][2]==m2.JLEN;base=runs[0][1]
    initial=m2.norm(source.read_bytes(),base)
    image=m2.clone(root,"max-cut",source);guest("max-cut",image,cut=True)
    raw=image.read_bytes();assert m2.latest(raw,base)[1]==1 and m2.marker(raw,base,2)
    assert m2.norm(raw,base)==initial
    descriptor=base+(2+34)*B
    assert struct.unpack_from("<I",raw,descriptor+104)[0]==32
    want=initial.copy();m2.patch(want,data,0,b"\xd5"*(128*1024))
    rec=m2.clone(root,"recovered-max",image);guest("recover-max",rec)
    raw=rec.read_bytes();assert m2.norm(raw,base)==want and m2.latest(raw,base)[1]==2
    print("M5 real maximum33-block phase ACK before home, exact replay",flush=True)
    image=m2.clone(root,"payload-fail",source)
    fault=image.parent/"fault.conf";m2.conf(fault,descriptor)
    guest("payload-fail",image,fault,True)
    raw=image.read_bytes();assert m2.latest(raw,base)[1]==1 and not m2.marker(raw,base,2)
    assert m2.norm(raw,base)==initial
    rec=m2.clone(root,"recovered-old",image);m2.guest("recover-old",rec)
    raw=rec.read_bytes();assert m2.norm(raw,base)==initial and m2.latest(raw,base)[1]==1
    assert vm.sha(source)==before
    print("M5 actual merged descriptor/payload EIO no marker, old exact; REDO_M5_SUITE=PASS",flush=True)
if __name__=="__main__":main()
