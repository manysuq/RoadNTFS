#!/usr/bin/env python3
"""M9 normal borrowing actual ordinary aligned, partial and group guest proof."""
import os,pathlib,tempfile,importlib.util,struct,re
import run as vm
def load(name):
    spec=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+".py"));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
m5=load("redo-m5-test");m2=m5.m2;gc=load("redo-group-test");frag=gc.frag;B=m2.B
def guest(kind,img,cut=False,fault=None):
    frag.guard();d=img.parent;arc=vm.initramfs("redo-m9-"+kind,d);log=d/(kind+".log")
    cut_marker="JOURNAL_POWER_CUT_READY" if kind=="group-cut" else "REDO_M3_POWER_CUT_READY"
    vm.qemu(arc,[img],log,writable=True,fault_config=fault,cut_marker=cut_marker if cut else None)
    s=log.read_text();assert (cut_marker if cut else "REDO_M3_GUEST=PASS") in s,s[-3000:]
    vm.persist(log,"redo-m9-"+kind);return s
def main():
    if os.geteuid()==0:raise RuntimeError("No host root tests")
    os.chdir(vm.ROOT);frag.guard();root=pathlib.Path(tempfile.mkdtemp(prefix="redo-borrow-suite-",dir=vm.TMP));print("PRIVATE_BORROW_DIR",root,flush=True)
    source=vm.TMP/"redo-m2-suite-7x_9bf2w"/"init"/"volume.img";before=vm.sha(source)
    data=m2.mapping(source,"large.bin");jr=m2.mapping(source,m2.JNAME);assert jr==[(0,jr[0][1],m2.JLEN)];base=jr[0][1]
    old=m2.norm(source.read_bytes(),base)
    img=m2.clone(root,"clean",source);s=guest("clean",img)
    assert gc.values(s,("BORROW_FULL","BORROW_PARTIAL","BORROW_SCRATCH"))=={"BORROW_FULL":16,"BORROW_PARTIAL":25,"BORROW_SCRATCH":40}
    want=old.copy()
    for i in range(24):m2.patch(want,data,B-13+(i%4)*19,bytes([0x40+i])*(B+27))
    m2.patch(want,data,0,b"\x8f"*(128*1024));m2.patch(want,data,255123-17,b"\x55"*17)
    raw=img.read_bytes();assert m2.norm(raw,base)==want and m2.latest(raw,base)[1]==42
    print("actual borrowed full16 partial25 scratch40, including final cluster slack exact native/raw",flush=True)
    img=m2.clone(root,"max-cut",source);guest("max-cut",img,True)
    raw=img.read_bytes();assert m2.latest(raw,base)[1]==1 and m2.marker(raw,base,2) and m2.norm(raw,base)==old
    descriptor=base+(2+34)*B;assert struct.unpack_from("<I",raw,descriptor+104)[0]==32
    want=old.copy();m2.patch(want,data,0,b"\xd5"*(128*1024))
    rec=m2.clone(root,"max-recovered",img);m5.guest("recover-max",rec)
    raw=rec.read_bytes();assert m2.norm(raw,base)==want and m2.latest(raw,base)[1]==2
    img=m2.clone(root,"payload-fail",source);fault=img.parent/"fault.conf";m2.conf(fault,descriptor)
    guest("payload-fail",img,True,fault);raw=img.read_bytes();assert m2.latest(raw,base)[1]==1 and not m2.marker(raw,base,2) and m2.norm(raw,base)==old
    rec=m2.clone(root,"payload-recovered",img);m2.guest("recover-old",rec);raw=rec.read_bytes();assert m2.norm(raw,base)==old and m2.latest(raw,base)[1]==1
    assert vm.sha(source)==before
    source,base=gc.seed(32);before=vm.sha(source);v,num,ds,runs=frag.layout_info(source,frag.oldbytes)
    img=m2.clone(root,"group-cut",source);s=guest("group-cut",img,True);assert "BOTH_REDO_FENCES_AND_OVERLAY_SUCCEEDED" in s
    raw=img.read_bytes();assert m2.latest(raw,base)[1]==0 and m2.norm(raw,base)==m2.norm(source.read_bytes(),base);gc.record(raw,base,num,ds)
    rec=m2.clone(root,"group-recovered",img);gc.guest("recover-new",rec);gc.check_clean(source,rec,base,32,frag.firstbytes,1)
    assert vm.sha(source)==before
    print("actual borrowed max ACK/cut and merged payload EIO, actual adjacent combined-owned input cut, exact native recovery; REDO_BORROW_SUITE=PASS",flush=True)
if __name__=="__main__":main()
