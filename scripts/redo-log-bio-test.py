#!/usr/bin/env python3
"""Actual log-only BIO completion gate, exact disposable QEMU fixtures only."""
import importlib.util,os,pathlib,re,struct,tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+".py");spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
fua=load("redo-fua-test");m5=fua.m5;m2=fua.m2;gc=fua.gc;frag=fua.frag;B=m2.B
e=load("redo-epoch-test");a=load("redo-epoch-multiowner-test")
HOME=pathlib.Path.home()/"projects"
SOURCE=HOME/"rust-ntfs-kernel-redo/tmp/redo-m2-suite-7x_9bf2w/init/volume.img"
SOURCE_SHA="446005633ce564120179a7cdbd5a44ec5527ed2cd499c7aadff81ce4d87628b2"
MULTI=HOME/"rust-ntfs-kernel-epoch-multiowner/tmp/redo-multiowner-suite-r2skah6q/seed-32/volume.img"
MULTI_SHA="45d9857a8eb72517ad7af3a618ac019e5688a2f2d754b8707c0c29e31203866e"
WARM=HOME/"rust-ntfs-kernel-epoch/tmp/redo-epoch-suite-f8gk05ea/options/volume.img"
WARM_SHA="45677ffa6e540a985517eac0c645dab1aa9039c1a1ed9e95bf75090cb496e60b"
MODES=("clean","max-cut","payload-fail","marker-fail","postflush-fail","warm-retry","multi-cut","warm-epoch")
def guest(kind,img,cut=False,fault=None):
    assert kind in MODES;frag.guard()
    d=img.parent;arc=vm.initramfs("redo-log-bio-"+kind,d);log=d/(kind+".log")
    marker="REDO_MULTIOWNER_CUT_READY" if kind=="multi-cut" else "REDO_M3_POWER_CUT_READY"
    vm.qemu(arc,[img],log,writable=True,cut_marker=marker if cut else None,fault_config=fault)
    s=log.read_text()
    success="REPLAY_GUARD_GUEST=PASS" if kind=="warm-epoch" else "REDO_M3_GUEST=PASS"
    assert (marker if cut else success) in s,s[-3000:]
    vm.persist(log,"redo-log-bio-"+kind);return s

def trace(s,stage,descriptor,marker,selected=0):
    t=s.split("M10_TRACE_BEGIN",1)[1].split("M10_TRACE_END",1)[0]
    iss=[(int(m[1]),int(m[2]),m.start()) for m in re.finditer(r"block_rq_issue: \d+,\d+ W\w* \d+ \(\) (\d+) \+ (\d+) ",t) if int(m[2])>0]
    comp=[(int(m[1]),int(m[2]),int(m[3]),m.start()) for m in re.finditer(r"block_rq_complete: \d+,\d+ W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]",t) if int(m[2])>0]
    flush=[(int(m[1]),m.start()) for m in re.finditer(r"block_rq_complete: \d+,\d+ F\w* \(\) \d+ \+ 0 .*?\[(-?\d+)\]",t)]
    start=descriptor//512;end=marker//512
    if stage=="payload":
        assert any(p<=selected<p+n and status==-5 for p,n,status,_ in comp),(iss,comp,selected)
        assert not any(p==end for p,n,_ in iss) and not flush,(iss,flush)
    else:
        # May be split into several actual block requests; verify all
        # exact contiguous descriptor+payload completions before the
        # original payload durability flush. Not a hardware single-I/O claim.
        part=sorted((p,n,pos) for p,n,status,pos in comp if start<=p<p+n<=end and status==0)
        cursor=start
        for p,n,pos in part:assert p==cursor;cursor=p+n
        assert cursor==end and part and flush and flush[0][0]==0
        assert max(pos for _,_,pos in part)<flush[0][1]
        marks=[(status,pos) for p,n,status,pos in comp if p==end and n==8]
        assert len(marks)==1 and flush[0][1]<marks[0][1]
        if stage=="marker":assert marks[0][0]==-5
        else:assert marks[0][0]==0 and len(flush)==2 and flush[1][0]==-5 and marks[0][1]<flush[1][1]
    print("actual direct log BIO trace",stage,"issues",iss,"completions",comp,"flushes",flush,flush=True)

def main():
    if os.geteuid()==0:raise RuntimeError("No host root tests")
    os.chdir(vm.ROOT);frag.guard()
    for p,h in ((SOURCE,SOURCE_SHA),(MULTI,MULTI_SHA),(WARM,WARM_SHA)):
        assert vm.sha(vm.regular(p))==h
    module=vm.sha(vm.ROOT/"rust_ntfs.ko")
    root=pathlib.Path(tempfile.mkdtemp(prefix="redo-log-bio-suite-",dir=vm.TMP))
    print("LOG_BIO_SUITE_DIR",root,"MODULE_SHA",module,flush=True)
    data=m2.mapping(SOURCE,"large.bin");jr=m2.mapping(SOURCE,m2.JNAME);base=jr[0][1];assert jr==[(0,base,m2.JLEN)]
    old=m2.norm(SOURCE.read_bytes(),base)
    img=m2.clone(root,"clean",SOURCE);s=guest("clean",img)
    v=gc.values(s,("LOG_BIO_SPANS","LOG_BIO_BLOCKS","LOG_BIO_FALLBACK","LOG_BIO_FAILED"))
    assert v["LOG_BIO_SPANS"]+v["LOG_BIO_FALLBACK"]==41 and v["LOG_BIO_SPANS"]>0 and v["LOG_BIO_FAILED"]==0
    expected_blocks=sum(1+((B-13+(i%4)*19+B+27+B-1)//B-(B-13+(i%4)*19)//B) for i in range(24))+16*33+2
    if not v["LOG_BIO_FALLBACK"]:assert v["LOG_BIO_BLOCKS"]==expected_blocks,(v,expected_blocks)
    want=old.copy();m2.patch(want,data,0,b"\x8f"*(128*1024));m2.patch(want,data,255123-17,b"\x55"*17)
    raw=img.read_bytes();assert m2.norm(raw,base)==want and m2.latest(raw,base)[1]==42
    print("direct log BIO real clean/wrap/full+partial/EOF exact",v,flush=True)

    want=old.copy();m2.patch(want,data,0,b"\xd5"*(128*1024))
    descriptor=base+(2+34)*B;marker=descriptor+33*B
    img=m2.clone(root,"max-cut",SOURCE);s=guest("max-cut",img,True)
    assert "PASS: actual maximum33-block direct log BIO" in s
    raw=img.read_bytes();assert m2.latest(raw,base)[1]==1 and m2.marker(raw,base,2) and m2.norm(raw,base)==old
    assert struct.unpack_from("<I",raw,descriptor+104)[0]==32
    rec=m2.clone(root,"max-recover",img);m5.guest("recover-max",rec)
    assert m2.norm(rec.read_bytes(),base)==want and m2.latest(rec.read_bytes(),base)[1]==2
    print("actual max direct log BIO ACK before home and native exact replay",flush=True)
    for stage in ("payload","marker","postflush"):
        img=m2.clone(root,stage+"-fail",SOURCE);cfg=img.parent/"fault.conf"
        sector=(descriptor+17*B)//512 if stage=="payload" else marker//512
        fua.fault_config(cfg,stage,sector)
        s=guest(stage+"-fail",img,True,cfg);trace(s,stage,descriptor,marker,sector)
        raw=img.read_bytes();valid=m2.marker(raw,base,2)
        assert m2.latest(raw,base)[1]==1 and m2.norm(raw,base)==old
        assert valid==(stage=="postflush")
        if stage=="payload":assert "RNTFS_REDO_LOG_BIO_FAILED" in s
        rec=m2.clone(root,stage+"-recover",img)
        if valid:m5.guest("recover-max",rec)
        else:m2.guest("recover-old",rec)
        raw=rec.read_bytes();assert m2.norm(raw,base)==(want if valid else old) and m2.latest(raw,base)[1]==(2 if valid else 1)
        print("actual direct log BIO",stage,"EIO valid cert",valid,"exact independent replay",flush=True)
    img=m2.clone(root,"warm-retry",SOURCE);cfg=img.parent/"fault.conf";sector=(descriptor+17*B)//512
    fua.fault_config(cfg,"payload",sector);s=guest("warm-retry",img,True,cfg);trace(s,"payload",descriptor,marker,sector)
    assert "PASS: warm reuse actual full durable write" in s and "PASS: actual direct BIO success after failed slot reuse" in s
    raw=img.read_bytes();assert m2.latest(raw,base)[1]==1 and m2.marker(raw,base,2) and m2.norm(raw,base)==old
    rec=m2.clone(root,"warm-retry-recover",img);m5.guest("recover-max",rec)
    raw=rec.read_bytes();assert m2.norm(raw,base)==want and m2.latest(raw,base)[1]==2
    print("actual failed direct slot warm remount + reuse, no stale log cache, native exact",flush=True)

    seed=MULTI.read_bytes();owners=a.maps_of(MULTI);_,mbase,_=m2.mapping(MULTI,m2.JNAME)[0]
    img=m2.clone(root,"multi-cut",MULTI);s=guest("multi-cut",img,True)
    assert "PASS: both actual member direct log BIO completions before one cert" in s
    raw=img.read_bytes();assert e.tail(raw,mbase)[1]==0
    a.check_pair(raw,mbase,owners);a.exact_data(seed,raw,mbase,owners,a.OLD)
    rec=m2.clone(root,"multi-recover",img);a.guest("recover-new",rec)
    a.verify_image(seed,rec,mbase,owners,a.contents(),2)
    print("actual cross-owner two direct BIO spans one durable cert, raw old before native replay",flush=True)

    # Real warm remount cache coherence after direct payload succeeded and
    # final group marker flush returns EIO; existing recovery guard flush.
    _,_,wds,_=frag.layout_info(WARM,frag.oldbytes);wbase=m2.mapping(WARM,m2.JNAME)[0][1]
    img=m2.clone(root,"warm-epoch",WARM);cfg=img.parent/"fault.conf";e.conf(cfg,"postflush",0)
    s=guest("warm-epoch",img,False,cfg)
    assert "PASS: both actual direct payload BIO completions before ambiguous cert" in s
    assert "PASS: warm remount succeeded without reboot" in s
    t=s.split("EPOCH_TRACE_BEGIN",1)[1].split("EPOCH_TRACE_END",1)[0]
    f=re.search(r"block_rq_complete: \d+,\d+ F\w* \(\) \d+ \+ 0 .*?\[0\]",t)
    w=re.search(r"block_rq_issue: \d+,\d+ W\w* \d+ \(\) \d+ \+ [1-9]\d* ",t)
    assert f and w and f.start()<w.start(),t
    e.exact(WARM,img,wbase,e.want(),2)
    print("actual direct-BIO warm ambiguous certificate recovery, flush before home, native exact",flush=True)
    assert vm.sha(SOURCE)==SOURCE_SHA and vm.sha(MULTI)==MULTI_SHA and vm.sha(WARM)==WARM_SHA
    assert vm.sha(vm.ROOT/"rust_ntfs.ko")==module
    print("LOG_BIO_SUITE=PASS",root,flush=True)
if __name__=="__main__":main()
