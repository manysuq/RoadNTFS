#!/usr/bin/env python3
"""Matched ordinary hot and mixed workloads, actual kernel snapshot opt-in.
Never run this harness with correctness-only delayed module.
"""
import argparse,csv,importlib.util,os,pathlib,random,re,shutil,tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+".py");spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
rb=load("redo-bench");ot=load("redo-overlap-test");gc=ot.gc;frag=gc.frag;m2=gc.m2
FIELDS=rb.FIELDS+("OVERLAP_APPENDS","OVERLAP_HOME_ACKS","OVERLAP_PREFIXES","OVERLAP_SUFFIX","OVERLAP_WAITS","MERGED_OMITTED","MERGED_BATCHES","BORROW_FULL","BORROW_PARTIAL","BORROW_SCRATCH","FUA_MARKERS","LOG_BIO_SPANS","LOG_BIO_BLOCKS","LOG_BIO_FALLBACK","LOG_BIO_FAILED")
MODES=("batch","overlap","native","mixbase","mixoverlap","mixnative","merge","mixmerge","borrow","mixborrow","fua","mixfua","logbio","mixlogbio")
def want(m):
    if not m.startswith("mix"):return frag.lastbytes,18
    out=bytearray(frag.lastbytes)
    for i in range(1,65):
        off,data=ot.updates(i,True);out[off:off+len(data)]=data
    return bytes(out),66
def main():
    if os.geteuid()==0:raise RuntimeError("No host root tests")
    p=argparse.ArgumentParser();p.add_argument("--rounds",type=int,default=6);p.add_argument("--modes",nargs="+",choices=MODES,default=MODES);o=p.parse_args()
    if not 1<=o.rounds<=6 or len(set(o.modes))!=len(o.modes):raise RuntimeError("bounded matrix")
    os.chdir(vm.ROOT);rb.guard();module=vm.ROOT/"rust_ntfs.ko";binary=vm.sha(module)
    assert b"RNTFS_REDO_TEST_SNAPSHOT_DELAY" not in module.read_bytes()
    root=pathlib.Path(tempfile.mkdtemp(prefix="redo-overlap-bench-",dir=vm.TMP));print("PRIVATE_OVERLAP_BENCH",root,"MODULE_SHA",binary,flush=True)
    source=pathlib.Path.home()/"projects/rust-ntfs-kernel-redo/tmp/redo-bench-suite-2r3xgr9j"
    hashes={1:"d5de620a1a875105d0ff4407c05342da74276f3d27c266ef37a9ca5b272103b8",32:"3ece80993a7f427064e2cad6c4e40665cb492d5afef63316c21302629d648961"}
    prepared={}
    for n in (1,32):
        image=source/f"seed-{n}/volume.img";assert vm.sha(vm.regular(image))==hashes[n]
        v,num,ds,runs=frag.layout_info(image,frag.oldbytes);assert len(runs)==n
        jr=m2.mapping(image,m2.JNAME);assert jr==[(0,jr[0][1],m2.JLEN)]
        prepared[n]=(image,jr[0][1])
    before=dict(hashes)
    output=root/"matrix.csv";rng=random.Random(92071)
    with output.open("x",newline="") as out:
        writer=csv.DictWriter(out,fieldnames=("round","runs","mode")+FIELDS);writer.writeheader()
        for r in range(1,o.rounds+1):
            order=[(n,m) for n in (1,32) for m in o.modes];rng.shuffle(order)
            for n,m in order:
                source,base=prepared[n];img=m2.clone(root,f"bench-{r}-{n}-{m}",source)
                s=rb.guest(m,img);row=gc.values(s,FIELDS)
                for phase in ("FIRST","WARM"):
                    assert row[phase+"_TOTAL_NS"]==sum(row[phase+"_"+k] for k in ("PWRITE_NS","FSYNC_NS","SYNCFS_NS"))
                assert row["SUSTAIN_TOTAL_NS"]==row["SUSTAIN_WRITE_NS"]+row["DRAIN_NS"]
                assert row["OVERLAP_APPENDS"]>=row["OVERLAP_HOME_ACKS"]
                if m not in ("overlap","mixoverlap","merge","mixmerge","borrow","mixborrow","fua","mixfua","logbio","mixlogbio"):assert not any(row[k] for k in FIELDS if k.startswith("OVERLAP_"))
                if m in ("merge","mixmerge","borrow","mixborrow","fua","mixfua","logbio","mixlogbio"):assert row["MERGED_BATCHES"]>0
                else:assert row["MERGED_OMITTED"]==row["MERGED_BATCHES"]==0
                expected,c=want(m)
                if m in ("borrow","mixborrow"):assert row["BORROW_FULL"]==c and row["BORROW_PARTIAL"]==0 and row["BORROW_SCRATCH"]==c-1
                else:assert not any(row[k] for k in FIELDS if k.startswith("BORROW_"))
                assert row["FUA_MARKERS"]==(c if m in ("fua","mixfua") else 0)
                if m in ("logbio","mixlogbio"):
                    assert row["LOG_BIO_SPANS"]+row["LOG_BIO_FALLBACK"]==c and row["LOG_BIO_FAILED"]==0
                    if not row["LOG_BIO_FALLBACK"]:assert row["LOG_BIO_BLOCKS"]==(594 if m=="logbio" else 418)
                else: assert not any(row[k] for k in FIELDS if k.startswith("LOG_BIO_"))
                gc.check_clean(source,img,base,n,expected,None if m in ("native","mixnative") else c)
                assert vm.sha(module)==binary
                print("M7_MATCHED_INDEPENDENT_VERIFIED",r,n,m,flush=True)
                writer.writerow(dict(round=r,runs=n,mode=m,**row));out.flush();shutil.rmtree(img.parent)
    assert all(vm.sha(p)==before[n] for n,(p,_) in prepared.items())
    print("REDO_OVERLAP_MATRIX",output,flush=True)
if __name__=="__main__":main()
