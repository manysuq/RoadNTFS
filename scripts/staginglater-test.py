#!/usr/bin/env python3
"""New combined staged metadata interactions and active MFT option guard.
Actual disposable QEMU image cuts; independent raw oracles and native RO.
"""
import pathlib,tempfile,os,struct,importlib.util
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+".py");sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
plus=load("stagingplus-test");a=plus.a;jt,rt,ct=a.jt,a.rt,a.ct;B=4096
asep=load("index-allocated-separator-test");sd=load("index-sepdelete-test");nr=load("index-nr-unlink-test");dm=load("dirmove-test")
PROOF="reserve/proof.bin";OCC="occupied.bin"
def guest(mode,img,cfg=None,writable=True):
    d=img.parent;kind="staginglater-"+mode;log=d/(mode+".log");cut=not (mode.startswith("verify-") or mode.startswith("recover-"))
    vm.qemu(vm.initramfs(kind,d),[img],log,writable=writable,fault_config=cfg,cut_marker="STAGINGLATER_POWER_CUT_READY" if cut else None)
    t=log.read_text();assert ("STAGINGLATER_POWER_CUT_READY" if cut else "STAGINGLATER_GUEST=PASS") in t
    vm.persist(log,kind)
def run_case(root,seed,base,op,target,kind,oracle,wide=False,same=False,unchanged=()):
    sha=vm.sha(seed);oldstate=jt.latest(seed,base);assert oldstate[1]==0;runs=jt.mapping(seed,target);assert runs
    with tempfile.TemporaryDirectory(prefix=op+"-",dir=root) as p:
        case=pathlib.Path(p);_,img=jt.new_guest_dir(case,"run",seed);guest(op,img)
        state=jt.latest(img,base);assert state[1]==0 and state[0]==oldstate[0]+5,(op,state,oldstate)
        slot=1-state[2];hdr=ct.header(img,base,slot);assert hdr[0]==2 and hdr[1]==kind
        view=plus.patch_view(case,seed,runs,wide) if same else seed
        plan=oracle(view,img,base,hdr,slot);new=hdr[-1]
        expected=jt.normalized(seed,base);plus.patched(expected,runs,wide)
        for loc,block in zip(plan[1:],new[1:]):expected[loc:loc+B]=block
        actual=jt.normalized(img,base);assert actual==expected,op
        h=vm.sha(img);_,copy=jt.new_guest_dir(case,"native",img);guest("verify-"+op,copy,writable=False);assert vm.sha(copy)==h==vm.sha(img)
        for name in unchanged:assert vm.run("ntfscat",copy,"/"+name,capture_output=True).stdout==vm.run("ntfscat",seed,"/"+name,capture_output=True).stdout
        print(f"STAGINGLATER independent staged data then kind {kind} {op}: exact normalized whole raw + native RO",flush=True)
    assert vm.sha(seed)==sha

def failed_drain(root,seed,base,op,target,recover,wide=False):
    sha=vm.sha(seed);oldstate=jt.latest(seed,base);assert oldstate[1]==0;runs=jt.mapping(seed,target)
    offsets=(0,B) if wide else (0,)
    locations=[next(disk+at-logical for logical,disk,n in runs if logical<=at and at+B<=logical+n) for at in offsets]
    with tempfile.TemporaryDirectory(prefix=op+"-",dir=root) as p:
        case=pathlib.Path(p);d,img=jt.new_guest_dir(case,"run",seed)
        guest(op,img,cfg=jt.conf(d/"fault.conf",locations[0]//512))
        st=jt.latest(img,base);assert st[1]==1 and st[0]==oldstate[0]+1
        raw=img.read_bytes();h=raw[base+st[2]*B:base+(st[2]+1)*B]
        assert struct.unpack_from("<I",h,104)==(1,) and struct.unpack_from("<I",h,68)==(len(locations),)
        assert struct.unpack_from("<QQ",h,88)==(13,(B+6 if wide else 120)-13)
        for i,where in enumerate(locations):
            disk,crc,_=struct.unpack_from("<QII",h,128+i*16);assert disk==where
            assert jt.crc32c(raw[base+(2+i)*B:base+(3+i)*B])==crc
        old=jt.normalized(seed,base);new=old.copy();plus.patched(new,runs,wide);actual=jt.normalized(img,base);expect=old.copy()
        for loc in locations:
            for k in range(loc,loc+B):assert actual[k] in (old[k],new[k]);expect[k]=actual[k]
        assert expect==actual
        _,copy=jt.new_guest_dir(case,"recover",img);guest("recover-"+recover,copy)
        assert jt.latest(copy,base)[1]==0 and jt.normalized(copy,base)==old
        assert vm.run("ntfscat",copy,"/"+target,capture_output=True).stdout==vm.run("ntfscat",seed,"/"+target,capture_output=True).stdout
        print(f"STAGINGLATER failed drain {op}: only DATA PREPARED, exact old full raw recovery + native RO, no new metadata",flush=True)
    assert vm.sha(seed)==sha

def main():
    if os.geteuid()==0:raise RuntimeError("no root")
    os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError("no symlink")
        p.mkdir(exist_ok=True)
    vm.run("make","-j2")
    with tempfile.TemporaryDirectory(prefix="staginglater-",dir=vm.TMP) as path:
        root=pathlib.Path(path);ix=root/"separator";ix.mkdir();seed,base=plus.native_seed(ix,"index-split-prep","SPLIT_PREP=PASS");sha=vm.sha(seed)
        _,allocated=jt.new_guest_dir(ix,"allocated-base",seed);asep.guest("base",allocated)
        run_case(root,allocated,base,"alloc-sep-resize",PROOF,37,lambda s,i,b,h,k:asep.oracle(s,h,"resize"))
        run_case(root,allocated,base,"alloc-sep-rename",PROOF,38,lambda s,i,b,h,k:asep.oracle(s,h,"rename"))
        _,rootdel=jt.new_guest_dir(ix,"root-delete-base",seed);sd.guest("root-base",rootdel)
        run_case(root,rootdel,base,"root-delete",PROOF,41,lambda s,i,b,h,k:sd.oracle(s,h,"root"))
        failed_drain(root,rootdel,base,"sep-delete-fail",PROOF,"sep")
        _,allocdel=jt.new_guest_dir(ix,"allocated-delete-base",seed);sd.guest("alloc-base",allocdel)
        run_case(root,allocdel,base,"alloc-delete",PROOF,42,lambda s,i,b,h,k:sd.oracle(s,h,"alloc"))
        assert vm.sha(seed)==sha
        # Native-created indexed leaf with two ordinary allocated files.
        il=root/"indexed-unlink";il.mkdir();seed,base=plus.native_seed(il,"index-nr-prep","INDEX_NR_PREP=PASS");sha=vm.sha(seed)
        _,clean=jt.new_guest_dir(il,"journal-base",seed);nr.guest("init",clean,1)
        for n in (1,2):
            target=nr.target(n);v=a.RawVolume(clean);nr.find_leaf(v,n)
            assert vm.run("ntfscat",clean,"/"+target,capture_output=True).stdout==nr.original(n)
            run_case(root,clean,base,"nr"+str(n),target,43,lambda s,i,b,h,k:nr.oracle(s,i,b,h,n,slot=k),wide=n==2,same=True,unchanged=(nr.target(3-n),))
        failed_drain(root,clean,base,"nr-fail",nr.target(2),"nr",wide=True)
        assert vm.sha(seed)==sha
        # Native directory subtree with resident EAs and distinct parent records.
        dr=root/"directory-move";dr.mkdir();seed,base=plus.native_seed(dr,"alloc-prep-dirmove","ALLOC_PREP=PASS");sha=vm.sha(seed)
        _,clean=jt.new_guest_dir(dr,"journal-base",seed);dm.guest("init",clean)
        run_case(root,clean,base,"dir-move",OCC,45,lambda s,i,b,h,k:dm.oracle(s,i,b,k)[1])
        failed_drain(root,clean,base,"dir-move-fail",OCC,"dir")
        # An MFT initialization request is explicitly a fresh-mount-only
        # operation. Reject it on an active strict mount with unsynced data;
        # no data drain, record initialization, or other write is allowed.
        with tempfile.TemporaryDirectory(prefix="mft-conflict-",dir=root) as p:
            _,img=jt.new_guest_dir(pathlib.Path(p),"run",clean);h=vm.sha(clean);guest("mft-conflict",img)
            assert vm.sha(img)==h==vm.sha(clean)
            print("STAGINGLATER MFT initialization conflicts on active strict staged mount: entire raw image byte-identical",flush=True)
        assert vm.sha(seed)==sha
    print("STAGINGLATER_SUITE=PASS: all original fixtures unchanged.")
if __name__=="__main__":main()
