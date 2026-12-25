#!/usr/bin/env python3
"""Actual marker-free data-only buffered mode crash/durability/error proof."""
import pathlib,tempfile,os,importlib.util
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
                     "unmount","rwf-dsync","mount-sync","tail","limit","stage-read-fail","stress","flush-fail","write-fail"):
            with tempfile.TemporaryDirectory(prefix=mode+"-",dir=root) as temp:
                case=pathlib.Path(temp);d,disk=jt.new_guest_dir(case,"run",seed)
                cfg=None
                if mode=="stage-read-fail":cfg=jt.conf(d/"fault.conf",(ar[0][1]+2*B)//512,"read_aio")
                elif mode=="write-fail":cfg=jt.conf(d/"fault.conf",(ar[0][1]+2*B)//512)
                elif mode=="flush-fail":cfg=flush_conf(d/"fault.conf")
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
                elif mode=="stress":
                    expected=bytearray(baseline);dt.stress(expected,ar,0);dt.stress(expected,br,1);assert raw==expected
                else:
                    assert raw==changed,mode
                # Independently mount stock read-only after every I/O error
                # or unsynced physical-drain cut. No journal recovery needed
                # or promised; data may be old/new mixture only at targets.
                if mode in ("read","other","limit","flush-fail","write-fail"):
                    sha=vm.sha(disk)
                    d,verify=jt.new_guest_dir(case,"native",disk);guest("native",verify,writable=False)
                    assert vm.sha(verify)==sha
                print("Independent marker-free whole-raw oracle:",mode)
        # Reserved custom log marker must forbid bypass via raw mode.
        d,marked=jt.new_guest_dir(root,"reserved",seed);vm.exclusive(d/"zeros",data=b"\0"*jt.JLEN)
        vm.run("ntfscp","-f",marked,d/"zeros","/"+jt.JNAME)
        sha=vm.sha(marked);guest("marker",marked);assert vm.sha(marked)==sha
        assert vm.sha(seed)==seedsha
    assert vm.sha(original)==before
    print("BUFFERED_SUITE=PASS: all original fixtures unchanged.")
if __name__=="__main__":main()
