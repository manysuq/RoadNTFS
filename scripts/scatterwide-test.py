#!/usr/bin/env python3
"""Large scatter windows, actual QEMU only, independent byte and native oracles."""
import os,pathlib,tempfile,importlib.util,re,gzip
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+".py");sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
jt=load("journal-test");bt=load("buffered-test")
B=4096;LEN=1024*B
def logical(i):return (i*37+7)%1024
def pattern(p,n):return bytes((i*19+p*37+5)%251 for i in range(n))
def first_partial_pair(cap):
    active={logical(i) for i in range(cap-1)}
    return next(b for b in map(logical,range(cap-1)) if b<1023 and b+1 not in active)
def fnv(data):
    h=14695981039346656037
    for b in data:h=((h^b)*1099511628211)&((1<<64)-1)
    return f"{h:016x}"
def guest(cap,mode,img,cfg=None,writable=True):
    d=img.parent;kind=f"scatterwide-{cap}-{mode}";log=d/(mode+".log");cut=mode not in ("mode","native")
    vm.qemu(vm.initramfs(kind,d),[img],log,writable=writable,fault_config=cfg,cut_marker="SW_POWER_CUT_READY" if cut else None)
    t=log.read_text();assert ("SW_POWER_CUT_READY" if cut else "SW_GUEST=PASS") in t
    vm.persist(log,kind);return t
def payload(raw,runs):
    out=bytearray(LEN)
    for logical,disk,n in runs:
        length=min(n,LEN-logical)
        assert length>=0;out[logical:logical+length]=raw[disk:disk+length]
    return bytes(out)
def main():
    if os.geteuid()==0:raise RuntimeError("no root")
    os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True)
    if vm.TMP.is_symlink():raise RuntimeError("no symlink")
    vm.run("make","-j2")
    with tempfile.TemporaryDirectory(prefix="scatterwide-",dir=vm.TMP) as path:
        root=pathlib.Path(path);source=root/"seed.img";vm.format_image(source,64*1024**2)
        data=bytes((i*37+(i>>9)+13)%251 for i in range(LEN));vm.exclusive(root/"payload",data=data)
        vm.run("ntfscp","-f",source,root/"payload","/bench.bin");vm.run("ntfscp","-f",source,root/"payload","/other.bin")
        a=jt.mapping(source,"bench.bin");b=jt.mapping(source,"other.bin");assert a and b and sum(x[2] for x in a)>=LEN and sum(x[2] for x in b)>=LEN
        baseline=source.read_bytes();sha=vm.sha(source);assert payload(baseline,a)==payload(baseline,b)==data
        for cap in (64,128):
            for mode in ("mode","before","overflow","overflow-multi","fsync","rmw-fail","write-fail","flush-fail","other"):
                with tempfile.TemporaryDirectory(prefix=f"{cap}-{mode}-",dir=root) as temp:
                    case=pathlib.Path(temp);d,img=jt.new_guest_dir(case,"run",source);cfg=None
                    if mode=="rmw-fail":cfg=jt.conf(d/"fault.conf",bt.physical(a,(first_partial_pair(cap)+1)*B)//512,"read_aio")
                    elif mode=="write-fail":cfg=jt.conf(d/"fault.conf",bt.physical(a,logical(cap//2)*B)//512)
                    elif mode=="flush-fail":cfg=bt.flush_conf(d/"fault.conf")
                    guest(cap,mode,img,cfg);raw=img.read_bytes();expect=bytearray(baseline)
                    if mode in ("mode","before"):assert raw==baseline
                    else:
                        count=cap+1 if mode=="fsync" else cap-1 if mode in ("rmw-fail","overflow-multi") else cap
                        offsets=[logical(i)*B for i in range(count)]
                        for i,off in enumerate(offsets):jt.payload_at(expect,a,off,pattern(11+i,B))
                        if mode=="fsync":jt.payload_at(expect,a,logical(0)*B+123,pattern(230,257))
                        if mode=="other":jt.payload_at(expect,b,13,pattern(240,37))
                        if mode in ("overflow","overflow-multi","write-fail","flush-fail"):bt.mix_blocks(raw,baseline,expect,a,offsets)
                        else:assert raw==expect,mode
                    if mode not in ("mode","before"):
                        d,verify=jt.new_guest_dir(case,"native",img);old=vm.sha(verify)
                        first=payload(raw,a);second=payload(raw,b)
                        t=guest(cap,"native",verify,writable=False)
                        assert f"SW_NATIVE first={fnv(first)} second={fnv(second)}" in t
                        assert vm.run("ntfscat",verify,"/bench.bin",capture_output=True).stdout==first
                        assert vm.run("ntfscat",verify,"/other.bin",capture_output=True).stdout==second
                        assert vm.sha(verify)==old==vm.sha(img)
                    detail=("byte-identical whole image" if mode in ("mode","before") else
                            "bounded target mixture + native RO" if mode in ("overflow","overflow-multi","write-fail","flush-fail") else
                            "exact whole image + native RO")
                    print(f"SW independently verified slots={cap} case={mode}: {detail}",flush=True)
        # True physically sparse islands: no hole allocation at wider capacity.
        sparse=root/"sparse.img"
        with gzip.open(vm.ROOT/"tests/fixtures/sparse-real.img.gz","rb") as f:
            data=f.read(32*1024**2+1);assert len(data)==32*1024**2;vm.exclusive(sparse,data=data)
        assert vm.sha(sparse)==vm.SPARSE_SHA
        sr=jt.mapping(sparse,"sparse.bin");original_data=vm.run("ntfscat",sparse,"/sparse.bin",capture_output=True).stdout
        for cap in (64,128):
            for mode in ("sparse-before","sparse-fsync"):
                with tempfile.TemporaryDirectory(prefix=f"{cap}-{mode}-",dir=root) as temp:
                    _,img=jt.new_guest_dir(pathlib.Path(temp),"run",sparse);guest(cap,mode,img)
                    expected=bytearray(data);content=bytearray(original_data)
                    if mode=="sparse-fsync":
                        for phase,off,n in ((241,13,37),(242,1024*1024+7,19)):
                            patch=pattern(phase,n);jt.payload_at(expected,sr,off,patch);content[off:off+n]=patch
                    assert img.read_bytes()==expected
                    assert vm.run("ntfscat",img,"/sparse.bin",capture_output=True).stdout==content
                    print(f"SW independently verified slots={cap} case={mode}: exact raw + ntfscat, holes untouched",flush=True)
        assert vm.sha(sparse)==vm.SPARSE_SHA and vm.sha(source)==sha
        # Native-created fragmented file, 96 slots permuted across multiple
        # physical runs. This exercises the physically sorted batch with a
        # nontrivial logical-to-disk association, independently verified.
        vm.IMAGES.mkdir(exist_ok=True);vm.complex_images();fragmented=vm.IMAGES/"complex.img";oldsha=vm.sha(fragmented)
        fr=jt.mapping(fragmented,"fragment.bin");assert len(fr)>1
        fbase=fragmented.read_bytes();data=bytearray(vm.run("ntfscat",fragmented,"/fragment.bin",capture_output=True).stdout);assert len(data)==96*B
        expect=bytearray(fbase)
        for i in range(96):
            off=((i*37+7)%96)*B;patch=pattern(260+i,B);jt.payload_at(expect,fr,off,patch);data[off:off+B]=patch
        for cap in (64,128):
            with tempfile.TemporaryDirectory(prefix=f"{cap}-fragment-",dir=root) as temp:
                _,img=jt.new_guest_dir(pathlib.Path(temp),"run",fragmented);guest(cap,"fragment",img)
                assert img.read_bytes()==expect
                assert vm.run("ntfscat",img,"/fragment.bin",capture_output=True).stdout==data
                print(f"SW independently verified slots={cap} case=fragment: {len(fr)} native-created physical runs, exact raw + ntfscat",flush=True)
        assert vm.sha(fragmented)==oldsha
    print("SW_SUITE=PASS: all original synthetic fixtures unchanged.")
if __name__=="__main__":main()
