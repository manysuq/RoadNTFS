#!/usr/bin/env python3
"""Matched actual cross-owner O_DSYNC pairs; private prepared seeds only."""
import argparse,csv,importlib.util,os,pathlib,random,shutil,tempfile
import run as vm

def load(name):
    p=pathlib.Path(__file__).with_name(name+".py");spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
a=load("redo-epoch-multiowner-test");e=load("epoch-bench")
m2=a.m2;frag=a.frag;gc=e.gc
MODES=("v3","group","bundle","bio","native")
FIELDS=tuple(p+"_"+k for p in ("FIRST","WARM") for k in (
    "TOTAL_NS","A_PWRITE_NS","B_PWRITE_NS","A_TOTAL_NS","B_TOTAL_NS",
    "READ_IOS","WRITE_IOS","WRITE_SECTORS","FLUSH_IOS"))+(
    "SUSTAIN_WRITE_NS","DRAIN_NS","SUSTAIN_TOTAL_NS","SUSTAIN_WRITE_IOS",
    "SUSTAIN_WRITE_SECTORS","SUSTAIN_FLUSH_IOS","SUSTAIN_ACK_P50_NS",
    "SUSTAIN_ACK_P95_NS","SUSTAIN_ACK_MAX_NS","EPOCH_GROUPS","EPOCH_MEMBERS",
    "GROUP_PAIRS","GROUP_ATTEMPTED","GROUP_COMMITTED","GROUP_UNMERGED","GROUP_SOLO",
    "MULTIOWNER_GROUPS","BUNDLE_GROUPS","BUNDLE_LARGE",
    "LOG_BIO_SPANS","LOG_BIO_BLOCKS","LOG_BIO_FALLBACK","LOG_BIO_FAILED")
SOURCE=pathlib.Path.home()/"projects/rust-ntfs-kernel-epoch-multiowner/tmp/redo-multiowner-suite-r2skah6q"
HASHES={1:"ff28db6a036c3b956ac49aadbb9c4f5739b6a492f33ac113826b8f5ce9d8b027",32:"45d9857a8eb72517ad7af3a618ac019e5688a2f2d754b8707c0c29e31203866e"}

def guest(mode,img):
    frag.guard();d=img.parent;arc=vm.initramfs("multiowner-bench-"+mode,d);log=d/(mode+".log")
    vm.qemu(arc,[img],log,writable=True)
    s=log.read_text();assert "MULTIOWNER_BENCH_GUEST=PASS" in s,s[-3000:]
    vm.persist(log,"multiowner-bench-"+mode);return s

def main():
    if os.geteuid()==0:raise RuntimeError("No host root tests")
    p=argparse.ArgumentParser();p.add_argument("--rounds",type=int,default=6)
    p.add_argument("--modes",nargs="+",choices=MODES,default=("v3","group","native"))
    p.add_argument("--layouts",nargs="+",choices=(1,32),type=int,default=(1,32));o=p.parse_args()
    assert 1<=o.rounds<=6 and len(set(o.modes))==len(o.modes) and len(set(o.layouts))==len(o.layouts)
    os.chdir(vm.ROOT);frag.guard()
    root=pathlib.Path(tempfile.mkdtemp(prefix="multiowner-bench-suite-",dir=vm.TMP))
    module=vm.sha(vm.ROOT/"rust_ntfs.ko")
    assert b"RNTFS_REDO_TEST_SNAPSHOT_DELAY" not in (vm.ROOT/"rust_ntfs.ko").read_bytes()
    print("PRIVATE_MULTIOWNER_BENCH",root,"MODULE_SHA",module,flush=True)
    seeds={}
    for n in o.layouts:
        src=SOURCE/f"seed-{n}/volume.img";assert vm.sha(vm.regular(src))==HASHES[n]
        owners=a.maps_of(src);assert len(owners[a.A][3])==n and len(owners[a.C][3])==1
        raw=src.read_bytes()
        for name in a.NAMES:assert a.raw_data(raw,owners[name])==a.OLD[name]
        jr=m2.mapping(src,m2.JNAME);base=jr[0][1]
        assert jr==[(0,base,m2.JLEN)] and not any(raw[base:base+m2.JLEN])
        original_volume,_,_,_=frag.layout_info(src,a.OLD[a.A])
        seeds[n]=(src,raw,base,owners,original_volume)
    rng=random.Random(92082);output=root/"matrix.csv";want=a.contents(17)
    with output.open("x",newline="") as out:
        writer=csv.DictWriter(out,fieldnames=("round","runs","mode")+FIELDS);writer.writeheader()
        for r in range(1,o.rounds+1):
            order=[(n,m) for n in o.layouts for m in o.modes];rng.shuffle(order)
            for n,m in order:
                src,seed,base,owners,original_volume=seeds[n];img=m2.clone(root,f"bench-{r}-{n}-{m}",src)
                s=guest(m,img);row=gc.values(s,FIELDS)
                for phase in ("FIRST","WARM"):
                    for who in ("A","B"):
                        assert 0<row[phase+"_"+who+"_PWRITE_NS"]<=row[phase+"_"+who+"_TOTAL_NS"]<=row[phase+"_TOTAL_NS"]
                assert row["SUSTAIN_TOTAL_NS"]==row["SUSTAIN_WRITE_NS"]+row["DRAIN_NS"]
                assert 0<row["SUSTAIN_ACK_P50_NS"]<=row["SUSTAIN_ACK_P95_NS"]<=row["SUSTAIN_ACK_MAX_NS"]
                if m in ("group","bundle","bio"):
                    assert row["EPOCH_GROUPS"]==row["GROUP_COMMITTED"]==row["MULTIOWNER_GROUPS"]<=18
                    assert row["EPOCH_MEMBERS"]==2*row["EPOCH_GROUPS"]
                    assert row["GROUP_PAIRS"]==row["GROUP_ATTEMPTED"]+row["GROUP_UNMERGED"]
                    assert row["GROUP_ATTEMPTED"]==row["GROUP_COMMITTED"]
                    assert row["BUNDLE_GROUPS"]==(row["EPOCH_GROUPS"] if m=="bundle" else 0)
                    assert row["BUNDLE_LARGE"]==0
                else: assert not any(row[k] for k in FIELDS if k.startswith(("EPOCH_","GROUP_","MULTIOWNER_","BUNDLE_")))
                if m=="bio":
                    assert row["LOG_BIO_SPANS"]+row["LOG_BIO_FALLBACK"]==36
                    assert row["LOG_BIO_BLOCKS"]==9*row["LOG_BIO_SPANS"] and row["LOG_BIO_FAILED"]==0
                else: assert not any(row[k] for k in FIELDS if k.startswith("LOG_BIO_"))
                raw=img.read_bytes()
                if m=="native":
                    # Native timestamp/metadata writes allowed; exact maps,
                    # data and anchor unchanged. Same file readback inside guest.
                    assert a.maps_of(img)==owners
                    for name in a.NAMES:assert a.raw_data(raw,owners[name])==want[name]
                    assert raw[base:base+m2.JLEN]==seed[base:base+m2.JLEN]
                    native_volume,_,_,_=frag.layout_info(img,want[a.A])
                    assert original_volume.total==native_volume.total
                    assert all(original_volume.bit(i)==native_volume.bit(i) for i in range(native_volume.total))
                else:a.verify_image(seed,img,base,owners,want,36)
                assert m2.mapping(img,m2.JNAME)==[(0,base,m2.JLEN)]
                assert vm.sha(vm.ROOT/"rust_ntfs.ko")==module and vm.sha(src)==HASHES[n]
                print("MULTIOWNER_MATCHED_EXACT",r,n,m,flush=True)
                writer.writerow(dict(round=r,runs=n,mode=m,**row));out.flush()
                shutil.rmtree(img.parent) # own successful disposable sample only; logs preserved
    print("MULTIOWNER_MATCHED_MATRIX",output,flush=True)
if __name__=="__main__":main()
