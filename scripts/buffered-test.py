#!/usr/bin/env python3
"""Actual marker-free data-only buffered mode crash/durability/error proof."""
import pathlib,tempfile,os,importlib.util,gzip
import run as vm
def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+".py"))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod
jt=load("journal-test")
dt=load("deferred-test")
B=4096
def guest(mode,disk,cfg=None,cut=False,writable=True):
    d=disk.parent;arc=vm.initramfs("buffered-"+mode,d);log=d/(mode+".log")
    vm.qemu(arc,[disk],log,writable=writable,fault_config=cfg,cut_marker="BUFFERED_POWER_CUT_READY" if cut else None)
    assert ("BUFFERED_POWER_CUT_READY" if cut else "BUFFERED_GUEST=PASS") in log.read_text()
    vm.persist(log,"buffered-"+mode)
def mix(raw,old,new,runs,logical_end):
    # Only the independently mapped planned aligned ranges can differ.
    want=bytearray(old)
    for logical,disk,length in runs:
        n=max(0,min(length,logical_end-logical))
        if not n:continue
        got=raw[disk:disk+n];a=old[disk:disk+n];b=new[disk:disk+n]
        assert all(x==y or x==z for x,y,z in zip(got,a,b))
        want[disk:disk+n]=got
    assert raw==want
def physical(runs,logical):
    for v,d,n in runs:
        if v<=logical and logical+B<=v+n:return d+logical-v
    raise AssertionError("not a complete allocated block")
def mix_blocks(raw,old,new,runs,offsets):
    want=bytearray(old)
    for logical in offsets:
        off=physical(runs,logical)
        got=raw[off:off+B];a=old[off:off+B];b=new[off:off+B]
        assert all(x==y or x==z for x,y,z in zip(got,a,b))
        want[off:off+B]=got
    assert raw==want
def flush_conf(path):
    # Arm only once actual data WRITE begins; any earlier mount-related
    # device flush cannot consume the intended explicit durability failure.
    vm.exclusive(path,data=b'[set-state]\nevent = "write_aio"\nstate = "1"\nnew_state = "2"\n[inject-error]\nevent = "flush_to_disk"\nstate = "2"\nerrno = "5"\nonce = "on"\nimmediately = "on"\n')
    return path
def main():
    if os.geteuid()==0:raise RuntimeError("no root")
    os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError("no symlink")
        p.mkdir(exist_ok=True)
    vm.simple();vm.run("make","-j2")
    original=vm.IMAGES/"good.img";before=vm.sha(original)
    with tempfile.TemporaryDirectory(prefix="buffered-suite-",dir=vm.TMP) as path:
        root=pathlib.Path(path);d,seed=jt.new_guest_dir(root,"seed",original)
        vm.exclusive(d/"other.bin",data=vm.PAYLOAD["large.bin"])
        vm.run("ntfscp","-f",seed,d/"other.bin","/other.bin")
        ar=jt.mapping(seed,"large.bin");br=jt.mapping(seed,"other.bin")
        assert ar and br and ar[0][0]==br[0][0]==0 and ar[0][2]>=4*B
        baseline=seed.read_bytes();seedsha=vm.sha(seed)
        changed=bytearray(baseline);dt.staged(changed,ar)
        for mode in ("reject","before","close","meta-refuse","read","fsync","syncfs","odsync","other",
                     "unmount","rwf-dsync","mount-sync","tail","limit","stage-read-fail","stress","flush-fail","write-fail","scatter-before","scatter-fsync","scatter-limit","scatter-error"):
            with tempfile.TemporaryDirectory(prefix=mode+"-",dir=root) as temp:
                case=pathlib.Path(temp);d,disk=jt.new_guest_dir(case,"run",seed)
                cfg=None
                if mode=="stage-read-fail":cfg=jt.conf(d/"fault.conf",(ar[0][1]+2*B)//512,"read_aio")
                elif mode=="write-fail":cfg=jt.conf(d/"fault.conf",(ar[0][1]+2*B)//512)
                elif mode=="flush-fail":cfg=flush_conf(d/"fault.conf")
                elif mode=="scatter-error":cfg=jt.conf(d/"fault.conf",physical(ar,(5*17%61)*B)//512)
                guest(mode,disk,cfg,cut=mode not in ("reject","unmount","stress"))
                raw=disk.read_bytes()
                if mode in ("reject","before","close","meta-refuse"):
                    assert raw==baseline
                elif mode in ("read","other","flush-fail","write-fail"):
                    mix(raw,baseline,changed,ar,4*B)
                elif mode=="limit":
                    expected=bytearray(baseline)
                    for i in range(32):dt.patch(expected,ar,6+i,i*B,B)
                    mix(raw,baseline,expected,ar,32*B)
                elif mode in ("odsync","rwf-dsync"):
                    expected=changed.copy();dt.patch(expected,ar,3,20000,1024);assert raw==expected
                elif mode=="tail":
                    expected=bytearray(baseline);dt.patch(expected,ar,4,len(vm.PAYLOAD["large.bin"])-13,13)
                    dt.patch(expected,ar,5,len(vm.PAYLOAD["large.bin"])-7,7);assert raw==expected
                elif mode=="stage-read-fail":
                    expected=bytearray(baseline);dt.patch(expected,ar,7,0,B);assert raw==expected
                elif mode in ("scatter-before","scatter-fsync","scatter-limit","scatter-error"):
                    expected=bytearray(baseline)
                    n=32 if mode=="scatter-limit" else 12
                    offsets=[(i*17%61)*B for i in range(n)]
                    for i,off in enumerate(offsets):dt.patch(expected,ar,20+i,off,B)
                    if mode=="scatter-before":assert raw==baseline
                    elif mode=="scatter-fsync":assert raw==expected
                    else:mix_blocks(raw,baseline,expected,ar,offsets)
                elif mode=="stress":
                    expected=bytearray(baseline);dt.stress(expected,ar,0);dt.stress(expected,br,1);assert raw==expected
                else:
                    assert raw==changed,mode
                # Independently mount stock read-only after every I/O error
                # or unsynced physical-drain cut. No journal recovery needed
                # or promised; data may be old/new mixture only at targets.
                if mode in ("read","other","limit","flush-fail","write-fail","scatter-limit","scatter-error"):
                    sha=vm.sha(disk)
                    d,verify=jt.new_guest_dir(case,"native",disk);guest("native",verify,writable=False)
                    assert vm.sha(verify)==sha
                print("Independent marker-free whole-raw oracle:",mode)
        # Reserved custom log marker must forbid bypass via raw mode.
        d,marked=jt.new_guest_dir(root,"reserved",seed);vm.exclusive(d/"zeros",data=b"\0"*jt.JLEN)
        vm.run("ntfscp","-f",marked,d/"zeros","/"+jt.JNAME)
        sha=vm.sha(marked);guest("marker",marked);assert vm.sha(marked)==sha
        assert vm.sha(seed)==seedsha
        # True sparse fixture: allocated islands >128 KiB apart can occupy
        # two scatter slots, while no hole or crossing-hole write is accepted.
        sparse=vm.IMAGES/"sparse-real.img"
        if not sparse.exists():
            with gzip.open(vm.ROOT/"tests/fixtures/sparse-real.img.gz","rb") as f:
                data=f.read(32*1024**2+1)
                assert len(data)==32*1024**2
                vm.exclusive(sparse,data=data)
        assert vm.sha(sparse)==vm.SPARSE_SHA
        sparse_baseline=sparse.read_bytes()
        sr=jt.mapping(sparse,"sparse.bin")
        for mode in ("sparse-before","sparse-fsync"):
            with tempfile.TemporaryDirectory(prefix=mode+"-",dir=root) as temp:
                case=pathlib.Path(temp);d,disk=jt.new_guest_dir(case,"run",sparse)
                guest(mode,disk,cut=True)
                expected=bytearray(sparse_baseline)
                if mode=="sparse-fsync":
                    dt.patch(expected,sr,41,13,37);dt.patch(expected,sr,42,1024*1024+7,19)
                assert disk.read_bytes()==expected
                payload=bytearray(vm.run("ntfscat",sparse,"/sparse.bin",capture_output=True).stdout)
                if mode=="sparse-fsync":
                    for phase,off,n in ((41,13,37),(42,1024*1024+7,19)):
                        payload[off:off+n]=bytes((j*19+phase*37+73)%251 for j in range(n))
                assert vm.run("ntfscat",disk,"/sparse.bin",capture_output=True).stdout==payload
                print("Independent true sparse scatter raw+native payload:",mode)
        assert vm.sha(sparse)==vm.SPARSE_SHA
    assert vm.sha(original)==before
    print("BUFFERED_SUITE=PASS: all original fixtures unchanged.")
if __name__=="__main__":main()
