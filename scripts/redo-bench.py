#!/usr/bin/env python3
"""Actual matched guest kernel redo/native benchmark, independent regular image clones."""
import argparse,csv,importlib.util,os,pathlib,random,re,shutil,tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+".py");spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
m2=load("redo-m2-test");frag=load("fragment-write-bench")
B=m2.B;FIELDS=frag.FIELDS+("SUSTAIN_WRITE_NS","DRAIN_NS","SUSTAIN_TOTAL_NS","SUSTAIN_WRITE_IOS","SUSTAIN_WRITE_SECTORS","SUSTAIN_FLUSH_IOS","SKIPPED")
def guard():
    if shutil.disk_usage(vm.TMP).free<10*1024**3:raise RuntimeError("10GiB disk reserve")
def guest(kind,img):
    guard();d=img.parent;arc=vm.initramfs("redo-bench-"+kind,d);log=d/(kind+".log")
    vm.qemu(arc,[img],log,writable=True)
    s=log.read_text();assert "REDO_BENCH_GUEST=PASS" in s,s[-4000:]
    vm.persist(log,"redo-bench-"+kind);return s
def seeds(root):
    # Earlier independently validated native-prepared synthetic layout sources,
    # read-only as source; fresh regular-file clone for native guest prep.
    prior=pathlib.Path.home()/"projects/rust-ntfs-kernel-adaptivegroup/tmp/adaptive-group-faults-8a91zwty"
    result={}
    for n in (1,32):
        source=prior/f"layout-{n}/volume.img";before=vm.sha(source)
        img=m2.clone(root,f"seed-{n}",source)
        v,num,ds,runs=frag.layout_info(img,frag.oldbytes);assert len(runs)==n
        guest("prep",img)
        r=m2.mapping(img,m2.JNAME)
        assert len(r)==1 and r[0][0]==0 and r[0][2]==m2.JLEN,("contiguous new anchor required",r)
        w,nn,nd,rr=frag.layout_info(img,frag.oldbytes);assert nn==num and nd==ds and rr==runs
        assert vm.sha(source)==before
        result[n]=(img,r[0][1]);print("REDO_BENCH_SEED",n,r,vm.sha(img),flush=True)
    return result
def sample(root,seed,base,n,mode,round):
    img=m2.clone(root,f"bench-{round}-{n}-{mode}",seed)
    s=guest(mode,img)
    row={k:int(re.search(r"^"+k+r"=(\d+)\s*$",s,re.M).group(1)) for k in FIELDS}
    for phase in ("FIRST","WARM"):
        assert row[phase+"_TOTAL_NS"]==sum(row[phase+"_"+k] for k in ("PWRITE_NS","FSYNC_NS","SYNCFS_NS"))
    assert row["SUSTAIN_TOTAL_NS"]==row["SUSTAIN_WRITE_NS"]+row["DRAIN_NS"]
    v,num,ds,runs=frag.layout_info(seed,frag.oldbytes)
    w,nn,nd,rr=frag.layout_info(img,frag.lastbytes)
    assert num==nn and ds==nd and runs==rr and len(rr)==n
    assert all(v.bit(i)==w.bit(i) for i in range(v.total))
    if mode!="native":
        expected=m2.norm(seed.read_bytes(),base)
        m2.patch(expected,m2.mapping(seed,frag.TARGET),0,frag.lastbytes)
        raw=img.read_bytes()
        assert m2.norm(raw,base)==expected
        assert m2.latest(raw,base)[1]==18 # 2 + 16 actual committed calls
    assert m2.mapping(seed,m2.JNAME)==m2.mapping(img,m2.JNAME)
    print("INDEPENDENT_REDO_BENCH_VERIFIED",round,n,mode,"exact native payload and untouched mapping/bitmap",flush=True)
    # Own disposable successful sample clone only; preserved raw guest log
    # already copied by persist, keep prepared seed and failed samples.
    shutil.rmtree(img.parent)
    return {"round":round,"runs":n,"mode":mode,**row}
def main():
    if os.geteuid()==0:raise RuntimeError("No host root tests")
    p=argparse.ArgumentParser();p.add_argument("--rounds",type=int,default=6)
    p.add_argument("--prep-only",action="store_true");p.add_argument("--seed-dir",type=pathlib.Path)
    p.add_argument("--variants",nargs="+",choices=("sync","async","native","coalesce","fence","both","batch"),default=("sync","async","native"))
    args=p.parse_args()
    if args.rounds<1 or args.rounds>8:raise RuntimeError("bounded rounds")
    os.chdir(vm.ROOT);guard()
    root=pathlib.Path(tempfile.mkdtemp(prefix="redo-bench-suite-",dir=vm.TMP))
    print("PRIVATE_BENCH_DIR",root,flush=True)
    if args.seed_dir:
        d=args.seed_dir.resolve();assert d.is_relative_to(vm.TMP.resolve()) and d.name.startswith("redo-bench-suite-")
        prepared={}
        for n in (1,32):
            img=d/f"seed-{n}"/"volume.img";r=m2.mapping(img,m2.JNAME)
            assert len(r)==1 and r[0][2]==m2.JLEN
            frag.layout_info(img,frag.oldbytes);prepared[n]=(img,r[0][1])
    else:prepared=seeds(root)
    if args.prep_only:return
    output=root/"matrix.csv";rng=random.Random(9217)
    with output.open("x",newline="") as out:
        writer=csv.DictWriter(out,fieldnames=("round","runs","mode")+FIELDS);writer.writeheader()
        for r in range(1,args.rounds+1):
            order=[(n,m) for n in (1,32) for m in args.variants];rng.shuffle(order)
            for n,m in order:
                row=sample(root,*prepared[n],n,m,r);writer.writerow(row);out.flush()
    print("REDO_BENCH_MATRIX",output,flush=True)
if __name__=="__main__":main()
