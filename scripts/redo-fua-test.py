#!/usr/bin/env python3
"""M10 equivalent PREFLUSH/FUA marker BIO ordinary correctness, guest only."""
import os,pathlib,tempfile,importlib.util,struct,re
import run as vm
def load(name):
    spec=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+".py"));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
b=load("redo-borrow-test");m5=b.m5;m2=b.m2;gc=b.gc;frag=b.frag;B=m2.B
def guest(kind,img,cut=False,fault=None):
    frag.guard();d=img.parent;arc=vm.initramfs("redo-m10-"+kind,d);log=d/(kind+".log")
    marker="JOURNAL_POWER_CUT_READY" if kind=="group-cut" else "REDO_M3_POWER_CUT_READY"
    vm.qemu(arc,[img],log,writable=True,fault_config=fault,cut_marker=marker if cut else None)
    s=log.read_text();assert (marker if cut else "REDO_M3_GUEST=PASS") in s,s[-3000:]
    vm.persist(log,"redo-m10-"+kind);return s
def fault_config(path,stage,sector):
    # Official QEMU blkdebug phase rules; the initialized clean seed has
    # no pending home/recovery write. First WRITE is the payload phase.
    if stage in ("payload","marker"):
        text=f'[inject-error]\nevent = "write_aio"\niotype = "write"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{sector}"\n'
    else:
        text='[set-state]\nevent = "write_aio"\nstate = "1"\nnew_state = "2"\n'
        if stage=="postflush":
            text+='[set-state]\nevent = "flush_to_disk"\nstate = "2"\nnew_state = "3"\n[set-state]\nevent = "write_aio"\nstate = "3"\nnew_state = "4"\n'
        text+=f'[inject-error]\nevent = "flush_to_disk"\niotype = "flush"\nstate = "{4 if stage=="postflush" else 2}"\nerrno = "5"\nonce = "on"\nimmediately = "on"\n'
    vm.exclusive(path,data=text.encode())
def verify_trace(s,stage,descriptor,marker):
    trace=s.split("M10_TRACE_BEGIN",1)[1].split("M10_TRACE_END",1)[0]
    events=[]
    for line in trace.splitlines():
        m=re.search(r"block_rq_(issue|complete):\s+\d+,\d+\s+(\S+).*?\(\)\s+(\d+)\s+\+\s+(\d+)",line)
        if m:
            kind,op,sector,n=m.groups();status=None
            if kind=="complete":status=int(re.search(r"\[(-?\d+)\]\s*$",line).group(1))
            events.append((kind,op,int(sector),int(n),status))
    assert events,trace
    fi=[i for i,(k,o,*_) in enumerate(events) if k=="issue" and o.startswith("F")]
    fc=[(i,e[-1]) for i,e in enumerate(events) if e[0]=="complete" and e[1].startswith("F")]
    mi=[i for i,e in enumerate(events) if e[0]=="issue" and e[1].startswith("W") and e[2]==marker//512 and e[3]==8]
    mc=[i for i,e in enumerate(events) if e[0]=="complete" and e[1].startswith("W") and e[2]==marker//512 and e[3]==8 and e[4]==0]
    payload=[i for i,e in enumerate(events) if e[0]=="complete" and e[1].startswith("W") and descriptor//512<=e[2]<marker//512 and e[4]==0]
    assert fi and payload and max(payload)<fi[0],events
    if stage=="preflush":assert len(fi)==len(fc)==1 and fc[0][1]==-5 and not mi,events
    else:assert len(fi)==len(fc)==2 and fc[0][1]==0 and fc[1][1]==-5 and len(mi)==len(mc)==1 and fc[0][0]<mi[0]<mc[0]<fi[1]<fc[1][0],events
    print("actual block request trace verified",stage,events,flush=True)
def main():
    if os.geteuid()==0:raise RuntimeError("No host root tests")
    os.chdir(vm.ROOT);frag.guard();root=pathlib.Path(tempfile.mkdtemp(prefix="redo-fua-suite-",dir=vm.TMP));print("PRIVATE_FUA_DIR",root,flush=True)
    source=vm.TMP/"redo-m2-suite-7x_9bf2w"/"init"/"volume.img";before=vm.sha(source)
    data=m2.mapping(source,"large.bin");jr=m2.mapping(source,m2.JNAME);assert jr==[(0,jr[0][1],m2.JLEN)];base=jr[0][1]
    old=m2.norm(source.read_bytes(),base)
    img=m2.clone(root,"clean",source);s=guest("clean",img)
    assert gc.values(s,("FUA_MARKERS","BORROW_FULL","BORROW_PARTIAL","BORROW_SCRATCH"))=={"FUA_MARKERS":41,"BORROW_FULL":16,"BORROW_PARTIAL":25,"BORROW_SCRATCH":40}
    want=old.copy()
    for i in range(24):m2.patch(want,data,B-13+(i%4)*19,bytes([0x40+i])*(B+27))
    m2.patch(want,data,0,b"\x8f"*(128*1024));m2.patch(want,data,255123-17,b"\x55"*17)
    raw=img.read_bytes();assert m2.norm(raw,base)==want and m2.latest(raw,base)[1]==42
    print("actual 41 durable marker BIOs, wrap+unaligned/EOF exact native/raw",flush=True)
    img=m2.clone(root,"max-cut",source);guest("max-cut",img,True)
    raw=img.read_bytes();assert m2.latest(raw,base)[1]==1 and m2.marker(raw,base,2) and m2.norm(raw,base)==old
    descriptor=base+(2+34)*B;marker=descriptor+33*B;assert struct.unpack_from("<I",raw,descriptor+104)[0]==32
    want=old.copy();m2.patch(want,data,0,b"\xd5"*(128*1024))
    rec=m2.clone(root,"max-recovered",img);m5.guest("recover-max",rec)
    raw=rec.read_bytes();assert m2.norm(raw,base)==want and m2.latest(raw,base)[1]==2
    for stage in ("payload","preflush","marker","postflush"):
        img=m2.clone(root,stage+"-fail",source);fault=img.parent/"fault.conf"
        fault_config(fault,stage,(descriptor if stage=="payload" else marker)//512)
        s=guest(stage+"-fail",img,True,fault)
        if stage=="payload":assert "RNTFS_REDO_FUA_MARKER_FAILED" not in s
        else:assert "RNTFS_REDO_FUA_MARKER_FAILED" in s
        if stage in ("preflush","postflush"):
            # blk-mq may report original marker WRITE error to submitter
            # even if its internal flush request failed. Inspect actual
            # guest block trace rather than mislabeling the console log.
            verify_trace(s,stage,descriptor,marker)
        else:assert "(WRITE)" in s and f"sector {(descriptor if stage=='payload' else marker)//512} " in s
        raw=img.read_bytes();valid=m2.marker(raw,base,2)
        assert m2.latest(raw,base)[1]==1 and m2.norm(raw,base)==old
        if stage in ("payload","preflush"):assert not valid
        rec=m2.clone(root,stage+"-recovery",img)
        if valid:m5.guest("recover-max",rec)
        else:m2.guest("recover-old",rec)
        raw=rec.read_bytes();assert m2.norm(raw,base)==(want if valid else old) and m2.latest(raw,base)[1]==(2 if valid else 1)
        print("M10 actual",stage,"EIO, durable marker",valid,"exact native recovery",flush=True)
    assert vm.sha(source)==before
    source,base=gc.seed(32);before=vm.sha(source);v,num,ds,runs=frag.layout_info(source,frag.oldbytes)
    img=m2.clone(root,"group-cut",source);s=guest("group-cut",img,True);assert "BOTH_REDO_FENCES_AND_OVERLAY_SUCCEEDED" in s
    raw=img.read_bytes();assert m2.latest(raw,base)[1]==0 and m2.norm(raw,base)==m2.norm(source.read_bytes(),base);gc.record(raw,base,num,ds)
    rec=m2.clone(root,"group-recovered",img);gc.guest("recover-new",rec);gc.check_clean(source,rec,base,32,frag.firstbytes,1)
    assert vm.sha(source)==before
    print("actual adjacent group single durable FUA marker, exact recovery; REDO_FUA_SUITE=PASS",flush=True)
if __name__=="__main__":main()
