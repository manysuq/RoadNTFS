#!/usr/bin/env python3
"""M8 normal merged final-home completion private guest correctness."""
import os,pathlib,tempfile,importlib.util,re,struct
import run as vm
def load(name):
    spec=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+".py"));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
ot=load("redo-overlap-test");gc=ot.gc;m2=gc.m2;frag=gc.frag;B=m2.B;SIZE=frag.SIZE
def updates(i):
    phase=(i-1)%8
    off,n=((0,16*B),(12*B,16*B),(24*B,8*B),(0,B))[phase] if phase<4 else ((i%32)*B,B)
    return off,bytes((i*53+j*19+(j>>8)*7)%251+1 for j in range(n))
def history(n):
    raw=bytearray(frag.oldbytes);out=[bytes(raw)]
    for i in range(1,n+1):
        off,data=updates(i);raw[off:off+len(data)]=data;out.append(bytes(raw))
    return out
def guest(kind,img,cut=False,fault=None):
    frag.guard();d=img.parent;arc=vm.initramfs("redo-m8-"+kind,d);log=d/(kind+".log")
    vm.qemu(arc,[img],log,writable=True,fault_config=fault,cut_marker="REDO_OVERLAP_POWER_CUT_READY" if cut else None)
    s=log.read_text();assert ("REDO_OVERLAP_POWER_CUT_READY" if cut else "REDO_OVERLAP_GUEST=PASS") in s,s[-3000:]
    vm.persist(log,"redo-m8-"+kind);return s
def pending(raw,base,retired,total,num,ds):
    assert 0<=retired<total and total-retired<=8
    for seq in range(retired+1,total+1):
        assert m2.marker(raw,base,seq);at=base+(2+34*((seq-1)%8))*B;desc=raw[at:at+B]
        off,data=updates(seq)
        assert m2.sealed(desc,b"RNTFRD02") and struct.unpack_from("<QQ",desc,64)==(seq,num)
        assert struct.unpack_from("<QQI",desc,88)==(off,len(data),len(data)//B)
        assert raw[at+B:at+B+len(data)]==data
        for i in range(len(data)//B):
            target,crc=struct.unpack_from("<QI",desc,128+i*16)
            assert target==ds[off//B+i]*B and crc==m2.crc32c(data[i*B:(i+1)*B])
def main():
    if os.geteuid()==0:raise RuntimeError("No host root tests")
    os.chdir(vm.ROOT);frag.guard();root=pathlib.Path(tempfile.mkdtemp(prefix="redo-merge-suite-",dir=vm.TMP));print("PRIVATE_MERGE_DIR",root,flush=True)
    source,base=gc.seed(32);before=vm.sha(source);v,num,ds,runs=frag.layout_info(source,frag.oldbytes)
    img=m2.clone(root,"clean",source);s=guest("clean",img);gc.check_clean(source,img,base,32,history(80)[-1],80)
    print("actual merged clean80",gc.values(s,("MERGED_OMITTED","MERGED_BATCHES")),flush=True)
    img=m2.clone(root,"cut",source);s=guest("cut",img,True)
    assert "actual merged prefix durable retirement observed" in s
    assert [int(n) for n in re.findall(r"^M7_ACK=(\d+)\s*$",s,re.M)]==list(range(1,6))
    raw=img.read_bytes();assert m2.latest(raw,base)[1]==4;hist=history(5)
    pending(raw,base,4,5,num,ds);ot.raw_partial(source,raw,base,ds,hist,4)
    rec=m2.clone(root,"cut-recovery",img);ot.guest("recover",rec);gc.check_clean(source,rec,base,32,hist[-1],5)
    print("M8 actual merged retired4 prefix, pending fifth marker, exact native recovery",flush=True)
    img=m2.clone(root,"worker-fail",source);fault=img.parent/"fault.conf";m2.conf(fault,ds[0]*B)
    s=guest("worker-fail",img,True,fault)
    assert [int(n) for n in re.findall(r"^M7_ACK=(\d+)\s*$",s,re.M)]==list(range(1,5))
    raw=img.read_bytes();assert m2.latest(raw,base)[1]==0;hist=history(4)
    pending(raw,base,0,4,num,ds);ot.raw_partial(source,raw,base,ds,hist)
    rec=m2.clone(root,"worker-recovery",img);ot.guest("recover",rec);gc.check_clean(source,rec,base,32,hist[-1],4)
    assert vm.sha(source)==before
    print("M8 actual merged four-record home WRITE EIO after four ACKs, exact native recovery; REDO_MERGE_SUITE=PASS",flush=True)
if __name__=="__main__":main()
