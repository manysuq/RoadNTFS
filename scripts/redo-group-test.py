#!/usr/bin/env python3
"""Actual adjacent ordinary async redo pair and matched native benchmark.
Only bounded private regular-file QEMU clones, no host device changes.
"""
import argparse,csv,importlib.util,os,pathlib,random,re,shutil,struct,tempfile
import run as vm
def load(name):
    spec=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+".py"));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
m2=load("redo-m2-test");frag=load("fragment-write-bench");gc=load("group-commit-bench")
B=m2.B;SIZE=frag.SIZE
FIELDS=gc.FIELDS+("SUSTAIN_WRITE_NS","DRAIN_NS","SUSTAIN_TOTAL_NS","SUSTAIN_WRITE_IOS","SUSTAIN_WRITE_SECTORS","SUSTAIN_FLUSH_IOS")
MODES=("ungrouped","static","adaptive","native","overlapstatic","overlapadaptive","mergestatic","mergeadaptive","borrowstatic","borrowadaptive","fuastatic","fuaadaptive")
FIELDS+=("OVERLAP_APPENDS","OVERLAP_HOME_ACKS","OVERLAP_PREFIXES","OVERLAP_SUFFIX","OVERLAP_WAITS","MERGED_OMITTED","MERGED_BATCHES","BORROW_FULL","BORROW_PARTIAL","BORROW_SCRATCH","FUA_MARKERS")
def guest(kind,img,cut=False,fault=None):
    frag.guard();d=img.parent;arc=vm.initramfs("redo-group-"+kind,d);log=d/(kind+".log")
    vm.qemu(arc,[img],log,writable=True,fault_config=fault,cut_marker="JOURNAL_POWER_CUT_READY" if cut else None)
    s=log.read_text();assert ("JOURNAL_POWER_CUT_READY" if cut else "GROUP_COMMIT_GUEST=PASS") in s,s[-3000:]
    vm.persist(log,"redo-group-"+kind);return s
def values(s,fields):return {k:int(re.search(r"^"+k+r"=(\d+)\s*$",s,re.M).group(1)) for k in fields}
def check_clean(seed,img,base,n,want,commits):
    v,num,ds,runs=frag.layout_info(seed,frag.oldbytes)
    w,nn,nd,rr=frag.layout_info(img,want)
    assert num==nn and ds==nd and runs==rr and len(rr)==n
    assert all(v.bit(i)==w.bit(i) for i in range(v.total))
    assert m2.mapping(seed,m2.JNAME)==m2.mapping(img,m2.JNAME)
    raw=img.read_bytes()
    if commits is None:
        assert raw[base:base+m2.JLEN]==seed.read_bytes()[base:base+m2.JLEN]
    else:
        expected=m2.norm(seed.read_bytes(),base)
        m2.patch(expected,m2.mapping(seed,frag.TARGET),0,want)
        assert m2.norm(raw,base)==expected,"non-target mutation"
        assert m2.latest(raw,base)[1]==commits,(m2.latest(raw,base),commits)
def seed(n):
    image=vm.TMP/"redo-bench-suite-2r3xgr9j"/f"seed-{n}"/"volume.img"
    v,num,ds,runs=frag.layout_info(image,frag.oldbytes);assert len(runs)==n
    jr=m2.mapping(image,m2.JNAME);assert jr==[(0,jr[0][1],m2.JLEN)]
    return image,jr[0][1]
def record(raw,base,n,ds):
    at=base+2*B;desc=raw[at:at+B]
    assert m2.sealed(desc,b"RNTFRD02") and m2.marker(raw,base,1)
    assert struct.unpack_from("<Q",desc,64)[0]==1
    assert struct.unpack_from("<Q",desc,72)[0]==n
    assert struct.unpack_from("<QQI",desc,88)==(0,SIZE,32)
    assert raw[at+B:at+B+SIZE]==frag.firstbytes
    for i,disk in enumerate(ds):
        target,check=struct.unpack_from("<QI",desc,128+i*16)
        assert target==disk*B and check==m2.crc32c(frag.firstbytes[i*B:(i+1)*B])
    assert not any(m2.marker(raw,base,i) for i in range(2,9)),"more than one actual marker"
def suite(root):
    source,base=seed(32);before=vm.sha(source);v,num,ds,runs=frag.layout_info(source,frag.oldbytes)
    old=m2.norm(source.read_bytes(),base)
    img=m2.clone(root,"options",source);guest("options",img);check_clean(source,img,base,32,frag.oldbytes,0)
    img=m2.clone(root,"pair-cut",source);s=guest("cut",img,True)
    assert "BOTH_REDO_FENCES_AND_OVERLAY_SUCCEEDED" in s
    raw=img.read_bytes();assert m2.latest(raw,base)[1]==0 and m2.norm(raw,base)==old
    record(raw,base,num,ds)
    recovered=m2.clone(root,"pair-recovered",img);guest("recover-new",recovered);check_clean(source,recovered,base,32,frag.firstbytes,1)
    print("actual two successful adjacent callers, one durable 32-postimage marker, raw home old, native exact new",flush=True)
    img=m2.clone(root,"pair-fail",source);conf=img.parent/"fault.conf";m2.conf(conf,base+2*B)
    s=guest("fail",img,True,conf);assert "one attempted failed group (not independent fallback)" in s
    raw=img.read_bytes();assert m2.latest(raw,base)[1]==0 and not m2.marker(raw,base,1) and m2.norm(raw,base)==old
    recovered=m2.clone(root,"pair-failed-recovered",img);guest("recover-old",recovered);check_clean(source,recovered,base,32,frag.oldbytes,0)
    print("one actual combined payload WRITE failure, both callers EIO, no marker/home mutation, native exact old",flush=True)
    for kind in ("nonadj","different","solo"):
        img=m2.clone(root,kind,source);s=guest(kind,img);row=values(s,gc.FIELDS)
        assert row["GROUP_PAIRS"]==row["GROUP_COMMITTED"]==0
        commits=2 if kind=="solo" else 4
        if kind=="solo":assert row["GROUP_SOLO"]==row["ADAPTIVE_HINT"]==0 and row["ADAPTIVE_DIRECT"]==2
        check_clean(source,img,base,32,gc.final_bytes(kind),commits)
    assert vm.sha(source)==before
    print("REDO_GROUP_SUITE=PASS",flush=True)
def bench(root,rounds,modes):
    prepared={n:seed(n) for n in (1,32)};before={n:vm.sha(p) for n,(p,_) in prepared.items()}
    binary=vm.sha(vm.ROOT/"rust_ntfs.ko");print("MODULE_SHA",binary,flush=True)
    rng=random.Random(3107);output=root/"matrix.csv"
    with output.open("x",newline="") as out:
        writer=csv.DictWriter(out,fieldnames=("round","runs","mode")+FIELDS);writer.writeheader()
        for r in range(1,rounds+1):
            order=[(n,m) for n in (1,32) for m in modes];rng.shuffle(order)
            for n,m in order:
                source,base=prepared[n];img=m2.clone(root,f"bench-{r}-{n}-{m}",source)
                s=guest("bench-"+m,img);row=values(s,FIELDS)
                assert row["SUSTAIN_TOTAL_NS"]==row["SUSTAIN_WRITE_NS"]+row["DRAIN_NS"]
                assert row["GROUP_COMMITTED"]==row["GROUP_ATTEMPTED"] and row["GROUP_PAIRS"]==row["GROUP_ATTEMPTED"]+row["GROUP_UNMERGED"]
                if m in ("native","ungrouped"):assert row["GROUP_COMMITTED"]==row["GROUP_PAIRS"]==0
                commits=36-row["GROUP_COMMITTED"]
                if m.startswith("borrow"):assert row["BORROW_FULL"]==commits and row["BORROW_PARTIAL"]==0 and row["BORROW_SCRATCH"]==commits-1
                else:assert not any(row[k] for k in FIELDS if k.startswith("BORROW_"))
                assert row["FUA_MARKERS"]==(commits if m.startswith("fua") else 0)
                check_clean(source,img,base,n,frag.lastbytes,None if m=="native" else commits)
                assert vm.sha(vm.ROOT/"rust_ntfs.ko")==binary
                print("REDO_GROUP_INDEPENDENT_VERIFIED",r,n,m,row["GROUP_COMMITTED"],flush=True)
                writer.writerow(dict(round=r,runs=n,mode=m,**row));out.flush();shutil.rmtree(img.parent)
    assert all(vm.sha(p)==before[n] for n,(p,_) in prepared.items())
    print("REDO_GROUP_MATRIX",output,flush=True)
def main():
    if os.geteuid()==0:raise RuntimeError("No host root tests")
    p=argparse.ArgumentParser();p.add_argument("--bench",action="store_true");p.add_argument("--rounds",type=int,default=6);p.add_argument("--modes",nargs="+",choices=MODES,default=MODES);o=p.parse_args()
    if not 1<=o.rounds<=6 or len(set(o.modes))!=len(o.modes):raise RuntimeError("bounded matrix")
    os.chdir(vm.ROOT);frag.guard();root=pathlib.Path(tempfile.mkdtemp(prefix="redo-group-suite-",dir=vm.TMP));print("PRIVATE_GROUP_DIR",root,flush=True)
    bench(root,o.rounds,o.modes) if o.bench else suite(root)
if __name__=="__main__":main()
