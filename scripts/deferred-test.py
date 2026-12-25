#!/usr/bin/env python3
"""Actual private QEMU deferred journal durability/cut/error checks."""
import pathlib,tempfile,os,struct,importlib.util
import run as vm
def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+".py"))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod
jt=load("journal-test")
B=4096
def guest(mode,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs("deferred-"+mode,d);log=d/(mode+".log")
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker="DEFERRED_POWER_CUT_READY" if cut else None)
    assert ("DEFERRED_POWER_CUT_READY" if cut else "DEFERRED_GUEST=PASS") in log.read_text()
    vm.persist(log,"deferred-"+mode)
def patch(raw,runs,phase,off,size):
    jt.payload_at(raw,runs,off,bytes((j*19+phase*37+73)%251 for j in range(size)))
def staged(raw,runs):
    patch(raw,runs,0,17,8192);patch(raw,runs,1,B+123,5000);patch(raw,runs,2,3*B,B)
def stress(raw,runs,file):
    for i in range(file,4,2):
        for k in range(16):
            off=16*B+(i//2)*65536+k*B+123
            jt.payload_at(raw,runs,off,bytes((i*17+k*11+j*5)%251 for j in range(257)))
def main():
    if os.geteuid()==0:raise RuntimeError("no root")
    os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError("no symlink")
        p.mkdir(exist_ok=True)
    vm.simple();vm.run("make","-j2")
    original=vm.IMAGES/"good.img";before=vm.sha(original)
    with tempfile.TemporaryDirectory(prefix="deferred-suite-",dir=vm.TMP) as path:
        root=pathlib.Path(path);d,seed=jt.new_guest_dir(root,"uninitialized",original)
        vm.exclusive(d/"zeros.bin",data=b"\0"*jt.JLEN)
        vm.exclusive(d/"other.bin",data=vm.PAYLOAD["large.bin"])
        vm.run("ntfscp","-f",seed,d/"other.bin","/other.bin")
        vm.run("ntfscp","-f",seed,d/"zeros.bin","/"+jt.JNAME)
        jr=jt.mapping(seed,jt.JNAME);assert len(jr)==1 and jr[0][0]==0 and jr[0][2]==jt.JLEN
        jbase=jr[0][1]
        ar=jt.mapping(seed,"large.bin");br=jt.mapping(seed,"other.bin")
        assert ar and br and ar[0][0]==br[0][0]==0 and ar[0][2]>=4*B
        baseline=jt.normalized(seed,jbase)
        d,clean=jt.new_guest_dir(root,"init",seed);guest("init",clean)
        state=jt.latest(clean,jbase);assert state[1]==0
        assert jt.normalized(clean,jbase)==baseline
        clean_sha=vm.sha(clean)
        changed=baseline.copy();staged(changed,ar)
        for mode in ("reject","before","close","read","fsync","syncfs","odsync","rwf-dsync","mount-sync","other","unmount","tail","limit","stage-read-fail","stress"):
            with tempfile.TemporaryDirectory(prefix=mode+"-",dir=root) as temp:
                case=pathlib.Path(temp);d,disk=jt.new_guest_dir(case,"run",clean)
                cfg=jt.conf(d/"fault.conf",(ar[0][1]+2*B)//512,"read_aio") if mode=="stage-read-fail" else None
                guest(mode,disk,cfg,cut=mode not in ("reject","unmount","stress"))
                st=jt.latest(disk,jbase);assert st[1]==0
                expected=changed
                if mode in ("reject","before","close"):
                    assert st==state and vm.sha(disk)==clean_sha
                    expected=baseline
                elif mode in ("odsync","rwf-dsync"):
                    expected=changed.copy();patch(expected,ar,3,20000,1024)
                    assert st[0] in (state[0]+2,state[0]+4)
                elif mode=="mount-sync":
                    assert st[0]==state[0]+6
                elif mode=="tail":
                    expected=baseline.copy();patch(expected,ar,4,len(vm.PAYLOAD["large.bin"])-13,13)
                    patch(expected,ar,5,len(vm.PAYLOAD["large.bin"])-7,7);assert st[0]==state[0]+2
                elif mode=="limit":
                    expected=baseline.copy()
                    for i in range(32):patch(expected,ar,6+i,i*B,B)
                    assert st[0]==state[0]+2
                elif mode=="stage-read-fail":
                    expected=baseline.copy();patch(expected,ar,7,0,B)
                    assert st[0]==state[0]+2
                elif mode=="stress":
                    expected=baseline.copy();stress(expected,ar,0);stress(expected,br,1)
                else:
                    # Three buffered overlapping/nearby requests are one
                    # durable transaction. Another inode causes a flush
                    # before staging its own still-undurable bytes.
                    assert st[0]==state[0]+2,(mode,st,state)
                assert jt.normalized(disk,jbase)==expected,mode
                print("Independent exact raw durability and generation oracle:",mode,st)
        for label,sector,pending in (
                ("payload",(jbase+2*B)//512,False),
                ("prepare",(jbase+(1-state[2])*B)//512,False),
                ("target",(ar[0][1]+2*B)//512,True),
                ("clean",(jbase+state[2]*B)//512,True)):
            with tempfile.TemporaryDirectory(prefix="fault-"+label+"-",dir=root) as temp:
                case=pathlib.Path(temp);d,failed=jt.new_guest_dir(case,"run",clean)
                cfg=jt.conf(d/"fault.conf",sector)
                guest("fault",failed,cfg,cut=True)
                st=jt.latest(failed,jbase)
                assert st[1]==int(pending) and st[0]==state[0]+int(pending)
                actual=jt.normalized(failed,jbase)
                expected=baseline.copy()
                if label=="target":
                    for off in range(ar[0][1],ar[0][1]+4*B):
                        assert actual[off] in (baseline[off],changed[off])
                        expected[off]=actual[off]
                elif label=="clean":expected=changed
                assert actual==expected
                d,recovered=jt.new_guest_dir(case,"recover",failed);guest("recover",recovered)
                assert jt.latest(recovered,jbase)[1]==0 and jt.normalized(recovered,jbase)==baseline
                print("Deferred fsync/syncfs failure latched, exact raw rollback:",label)
        assert vm.sha(clean)==clean_sha
    assert vm.sha(original)==before
    print("DEFERRED_SUITE=PASS: all original fixtures unchanged.")
if __name__=="__main__":main()
