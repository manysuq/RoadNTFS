#!/usr/bin/env python3
"""Actual concurrent prefix checkpoint; private regular-file QEMU only."""
import argparse,os,pathlib,tempfile,importlib.util,re,struct
import run as vm
def load(name):
    spec=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+".py"));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
gc=load("redo-group-test");m2=gc.m2;frag=gc.frag;B=m2.B;SIZE=frag.SIZE;CALLS=80
def guest(kind,img,cut=False,fault=None):
    frag.guard();d=img.parent;arc=vm.initramfs("redo-m7-"+kind,d);log=d/(kind+".log")
    vm.qemu(arc,[img],log,writable=True,fault_config=fault,cut_marker="REDO_OVERLAP_POWER_CUT_READY" if cut else None)
    s=log.read_text();assert ("REDO_OVERLAP_POWER_CUT_READY" if cut else "REDO_OVERLAP_GUEST=PASS") in s,s[-3000:]
    vm.persist(log,"redo-m7-"+kind);return s
def updates(i,coalesce=False):
    if (i-1)%8<4:
        off,n=(((i-1)%4)*(SIZE//4),SIZE//4) if coalesce else (0,SIZE)
    else:off,n=(i%32)*B,B
    data=bytes((i*53+j*19+(j>>8)*7)%251+1 for j in range(n));return off,data
def history(n,coalesce=False):
    image=bytearray(frag.oldbytes);out=[bytes(image)]
    for i in range(1,n+1):
        off,data=updates(i,coalesce);image[off:off+len(data)]=data;out.append(bytes(image))
    return out

def pending(raw,base,retired,total,num,ds,coalesce=False):
    assert 0<=retired<total<=CALLS and total-retired<=8
    for seq in range(retired+1,total+1):
        assert m2.marker(raw,base,seq)
        slot=(seq-1)%8;at=base+(2+34*slot)*B
        desc=raw[at:at+B];off,data=updates(seq,coalesce)
        assert m2.sealed(desc,b"RNTFRD02") and struct.unpack_from("<QQ",desc,64)==(seq,num)
        assert struct.unpack_from("<QQI",desc,88)==(off,len(data),len(data)//B)
        assert raw[at+B:at+B+len(data)]==data
        for i in range(len(data)//B):
            target,crc=struct.unpack_from("<QI",desc,128+i*16)
            assert target==ds[off//B+i]*B and crc==m2.crc32c(data[i*B:(i+1)*B])
def raw_partial(source,raw,base,ds,hist,min_retired=0):
    initial=m2.norm(source.read_bytes(),base);actual=m2.norm(raw,base)
    for i,disk in enumerate(ds):
        block=actual[disk*B:(disk+1)*B]
        assert block in [x[i*B:(i+1)*B] for x in hist[min_retired:]]
        initial[disk*B:(disk+1)*B]=block
    assert initial==actual

def main():
    if os.geteuid()==0:raise RuntimeError("No host root tests")
    p=argparse.ArgumentParser();p.add_argument("--pressure-only",action="store_true");o=p.parse_args()
    os.chdir(vm.ROOT);frag.guard();root=pathlib.Path(tempfile.mkdtemp(prefix="redo-overlap-suite-",dir=vm.TMP));print("PRIVATE_OVERLAP_DIR",root,flush=True)
    source,base=gc.seed(32);before=vm.sha(source);v,num,ds,runs=frag.layout_info(source,frag.oldbytes)
    if o.pressure_only:
        img=m2.clone(root,"pressure",source);s=guest("pressure",img)
        gc.check_clean(source,img,base,32,history(CALLS)[-1],CALLS)
        assert int(re.search(r"^OVERLAP_WAITS=(\d+)\s*$",s,re.M).group(1))>0
        print("actual full ring clean wake and exact native",flush=True)
        img=m2.clone(root,"pressure-fail",source);fault=img.parent/"fault.conf";m2.conf(fault,ds[0]*B)
        s=guest("pressure-fail",img,True,fault)
        assert "actual full-ring waiter entered" in s and [int(n) for n in re.findall(r"^M7_ACK=(\d+)\s*$",s,re.M)]==list(range(1,9))
        raw=img.read_bytes();assert m2.latest(raw,base)[1]==0;hist=history(8)
        pending(raw,base,0,8,num,ds);raw_partial(source,raw,base,ds,hist)
        rec=m2.clone(root,"pressure-recovery",img);guest("recover",rec);gc.check_clean(source,rec,base,32,hist[-1],8)
        assert vm.sha(source)==before
        print("actual full ring waiter wakes on worker WRITE EIO, exact eight ACK native recovery; REDO_OVERLAP_PRESSURE=PASS",flush=True);return
    for kind in ("clean","coalesce"):
        img=m2.clone(root,kind,source);s=guest(kind,img)
        want=history(CALLS,kind=="coalesce")[-1];gc.check_clean(source,img,base,32,want,CALLS)
        print("M7_ACTUAL_CLEAN",kind,[(k,int(re.search(r"^"+k+r"=(\d+)\s*$",s,re.M).group(1))) for k in ("OVERLAP_APPENDS","OVERLAP_HOME_ACKS","OVERLAP_PREFIXES","OVERLAP_SUFFIX","OVERLAP_WAITS")],flush=True)
    img=m2.clone(root,"cut",source);s=guest("cut",img,True)
    assert "M7_ACTUAL_OVERLAP_BEFORE_CUT" in s
    acks=[int(n) for n in re.findall(r"^M7_ACK=(\d+)\s*$",s,re.M)];assert acks==list(range(1,len(acks)+1));n=len(acks)
    raw=img.read_bytes();retired=m2.latest(raw,base)[1];hist=history(n)
    pending(raw,base,retired,n,num,ds);raw_partial(source,raw,base,ds,hist,retired)
    rec=m2.clone(root,"cut-recovery",img);guest("recover",rec);gc.check_clean(source,rec,base,32,hist[-1],n)
    print("M7 actual overlap cut: acknowledged",n,"durable retired prefix",retired,"pending suffix",n-retired,"exact native replay",flush=True)
    img=m2.clone(root,"worker-fail",source);fault=img.parent/"fault.conf";m2.conf(fault,ds[0]*B)
    guest("worker-fail",img,True,fault)
    raw=img.read_bytes();assert m2.latest(raw,base)[1]==0;hist=history(1)
    pending(raw,base,0,1,num,ds);raw_partial(source,raw,base,ds,hist)
    rec=m2.clone(root,"worker-recovery",img);guest("recover",rec);gc.check_clean(source,rec,base,32,hist[-1],1)
    assert vm.sha(source)==before
    print("M7 actual snapshot worker EIO after ACK, latched fences/I/O, exact native recovery; REDO_OVERLAP_SUITE=PASS",flush=True)
if __name__=="__main__":main()
