#!/usr/bin/env python3
"""Actual staged data before newly combined mapping, namespace and I30 kinds.
Synthetic image clones only; raw oracles independent of Rust and native RO.
"""
import argparse,pathlib,tempfile,os,struct,importlib.util
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+".py");sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
plus=load("stagingnew-test");a=plus.a;jt,rt,ct=plus.jt,plus.rt,plus.ct;B=4096
two=load("two-test");mapped=load("mapped-test");many=load("many-test");rel=load("release-test");un=load("unlink-many-test")
times=load("times-write-test");links=load("hardlink-write-test")
ic=load("index-create-test");ir=load("index-resize-test");idir=load("index-dir-test");crossleaf=load("index-crossleaf-test");sep=load("index-separator-test");ip=load("index-promote-test");split=load("index-split-test");deep=load("index-deepgrow-test")
T=a.TARGET;OCC="occupied.bin";IDX="reserve/crosslink-src";PROOF="reserve/proof.bin"
def guest(mode,img,cfg=None,writable=True):
    d=img.parent;kind="stagingplus-"+mode;log=d/(mode+".log");cut=not (mode.startswith("verify-") or mode in ("times-prep","recover-unlink"))
    vm.qemu(vm.initramfs(kind,d),[img],log,writable=writable,fault_config=cfg,cut_marker="STAGINGPLUS_POWER_CUT_READY" if cut else None)
    t=log.read_text();assert ("STAGINGPLUS_POWER_CUT_READY" if cut else "STAGINGPLUS_GUEST=PASS") in t
    vm.persist(log,kind)
def patches(wide):
    return [(off,bytes((i*19+phase*37+73)%251 for i in range(n))) for phase,off,n in ((0,13,37),(1,B+2,4) if wide else (1,101,19))]
def patched(raw,runs,wide):
    for off,b in patches(wide):jt.payload_at(raw,runs,off,b)
def patch_view(root,seed,runs,wide):
    _,view=jt.new_guest_dir(root,"prior-data-oracle",seed)
    for off,b in patches(wide):
        logical,disk,n=next(r for r in runs if r[0]<=off and off+len(b)<=r[0]+r[2]);a.write_patch(view,disk+off-logical,b)
    return view
def check_native(case,img,op):
    sha=vm.sha(img);_,copy=jt.new_guest_dir(case,"native",img);guest("verify-"+op,copy,writable=False);assert vm.sha(copy)==sha==vm.sha(img)
def run_case(root,seed,base,op,target,kind,oracle,wide=False,same=False):
    sha=vm.sha(seed);oldstate=jt.latest(seed,base);assert oldstate[1]==0;runs=jt.mapping(seed,target);assert runs
    with tempfile.TemporaryDirectory(prefix=op+"-",dir=root) as p:
        case=pathlib.Path(p);_,img=jt.new_guest_dir(case,"run",seed);guest(op,img)
        state=jt.latest(img,base);assert state[1]==0 and state[0]==oldstate[0]+5,(op,state,oldstate)
        slot=1-state[2];hdr=ct.header(img,base,slot);assert hdr[0]==2 and hdr[1]==kind
        view=patch_view(case,seed,runs,wide) if same else seed
        plan=oracle(view,img,base,hdr,slot);new=hdr[-1]
        expected=jt.normalized(seed,base);patched(expected,runs,wide)
        for loc,picture in zip(plan[1:],new[1:]):expected[loc:loc+B]=picture
        assert jt.normalized(img,base)==expected,op
        check_native(case,img,op)
        print(f"STAGINGPLUS independent staged data then kind {kind} {op}: exact normalized whole raw + native RO",flush=True)
    assert vm.sha(seed)==sha
def unlink_failure(root,seed,base):
    sha=vm.sha(seed);oldstate=jt.latest(seed,base);assert oldstate[1]==0;runs=jt.mapping(seed,T)
    locations=[next(disk+at-logical for logical,disk,n in runs if logical<=at and at+B<=logical+n) for at in (0,B)]
    with tempfile.TemporaryDirectory(prefix="unlink-drain-fault-",dir=root) as p:
        case=pathlib.Path(p);d,img=jt.new_guest_dir(case,"run",seed)
        guest("unlink-fail",img,cfg=jt.conf(d/"fault.conf",locations[0]//512))
        st=jt.latest(img,base);assert st[1]==1 and st[0]==oldstate[0]+1
        raw=img.read_bytes();h=raw[base+st[2]*B:base+(st[2]+1)*B]
        assert struct.unpack_from("<I",h,104)==(1,) and struct.unpack_from("<I",h,68)==(2,)
        assert struct.unpack_from("<QQ",h,88)==(13,B+6-13)
        for i,where in enumerate(locations):
            disk,crc,_=struct.unpack_from("<QII",h,128+i*16);assert disk==where
            assert jt.crc32c(raw[base+(2+i)*B:base+(3+i)*B])==crc
        old=jt.normalized(seed,base);new=old.copy();patched(new,runs,True);actual=jt.normalized(img,base);expect=old.copy()
        for loc in locations:
            for k in range(loc,loc+B):assert actual[k] in (old[k],new[k]);expect[k]=actual[k]
        assert expect==actual
        _,recover=jt.new_guest_dir(case,"recover",img);guest("recover-unlink",recover)
        assert jt.latest(recover,base)[1]==0 and jt.normalized(recover,base)==old
        assert vm.run("ntfscat",recover,"/"+T,capture_output=True).stdout==vm.run("ntfscat",seed,"/"+T,capture_output=True).stdout
        print("STAGINGPLUS closed nonresident unlink blocked by actual staged-target EIO: only data PREPARED, exact old bitmap/name/MFT/data restored and native RO",flush=True)
    assert vm.sha(seed)==sha

def structural(root,seed,base,op,kind,count,expected_func):
    sha=vm.sha(seed);oldstate=jt.latest(seed,base);assert oldstate[1]==0;runs=jt.mapping(seed,PROOF);assert len(runs)==1 and runs[0][2]==B
    p,seq,plan,old,new=expected_func(seed);assert len(plan)==count
    # One staged full physical data block uses 4 actual write requests:
    # payload, PREPARED, target, CLEAN. Structural metadata transactions
    # have 3*count+4 actual writes, per the original fault suite. Inject at
    # the first subsequent transaction write. Any later unprepared journal
    # payload scratch is irrelevant; only the CRC-valid previous COMMITTED
    # header and independent normalized raw oracle are trusted here.
    ordinal=4+(3*count+4)+1
    with tempfile.TemporaryDirectory(prefix=op+"-",dir=root) as path:
        case=pathlib.Path(path);d,img=jt.new_guest_dir(case,"run",seed)
        guest(op,img,cfg=ct.ordinal_conf(d/"fault.conf",ordinal))
        state=jt.latest(img,base);assert state[1]==0 and state[0]==oldstate[0]+5,(op,state,oldstate,ordinal)
        raw=img.read_bytes();slot=1-state[2];h=raw[base+slot*B:base+(slot+1)*B]
        assert h[:8]==b"RNTFSU01" and jt.crc32c(h[:-4])==struct.unpack_from("<I",h,B-4)[0]
        v,st,gen=struct.unpack_from("<IIQ",h,8);assert v==3 and st==2 and gen==state[0]-1
        assert struct.unpack_from("<I",h,104)==(kind,)
        assert struct.unpack_from("<I",h,68)==(count,)
        assert struct.unpack_from("<Q",h,72)==(p,) and struct.unpack_from("<H",h,80)==(seq,)
        assert struct.unpack_from("<QQ",h,88)==(p,seq)
        for i,where in enumerate(plan):
            disk,old_crc,new_crc=struct.unpack_from("<QII",h,128+i*16)
            assert disk==where and old_crc==jt.crc32c(old[i]) and new_crc==jt.crc32c(new[i])
        expected=jt.normalized(seed,base);patched(expected,runs,False)
        for loc,picture in zip(plan[1:],new[1:]):expected[loc:loc+B]=picture
        assert jt.normalized(img,base)==expected,op
        check_native(case,img,op)
        print(f"STAGINGPLUS structural kind {kind} {op}: exact data+first committed structure; next actual write EIO ordinal {ordinal}; no published name; native RO",flush=True)
    assert vm.sha(seed)==sha
def native_seed(root,kind,marker):
    d=root/"native-prep";d.mkdir();seed=d/"volume.img";vm.format_image(seed,64*1024**2)
    log=d/"prep.log";vm.qemu(vm.initramfs(kind,d),[seed],log,writable=True);assert marker in log.read_text()
    r=jt.mapping(seed,jt.JNAME);assert len(r)==1 and r[0][0]==0 and r[0][2]==jt.JLEN
    return seed,r[0][1]
def main():
    arg=argparse.ArgumentParser();arg.add_argument("--group",choices=("all","allocation","index","structural"),default="all");group=arg.parse_args().group
    if os.geteuid()==0:raise RuntimeError("no root")
    os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError("no symlink")
        p.mkdir(exist_ok=True)
    vm.run("make","-j2")
    with tempfile.TemporaryDirectory(prefix="stagingplus-",dir=vm.TMP) as path:
        root=pathlib.Path(path)
        if group in ("all","allocation"):
            alloc=root/"allocation";alloc.mkdir();clean,base=a.prepare(alloc);clean_sha=vm.sha(clean)
            _,promoted=jt.new_guest_dir(alloc,"promoted",clean);a.guest("success",promoted);a.native_bytes(promoted,clean)
            v=a.RawVolume(promoted);first,_=plus.g.file_info(v,rt.inode(promoted,T));candidate=two.choose(v,first);v.assert_free(candidate)
            a.write_patch(promoted,candidate*B,bytes((i%251)+1 for i in range(B)))
            run_case(root,promoted,base,"two",T,19,lambda s,i,b,h,k:two.oracle(s,i,b,h,slot=k),same=True)
            _,seed2=jt.new_guest_dir(alloc,"two-clusters",promoted);two.guest("success",seed2);two.success(promoted,seed2,"success")
            run_case(root,seed2,base,"mapped",T,20,lambda s,i,b,h,k:mapped.oracle(s,i,b,h,2,False,slot=k),wide=True,same=True)
            _,forward=jt.new_guest_dir(alloc,"forward-seed",seed2);many.guest("prep-forward",forward)
            v=a.RawVolume(forward);disks,_,_=mapped.mapping_info(v,rt.inode(forward,T),2);candidate=two.choose(v,disks[-1]);v.assert_free(candidate)
            a.write_patch(forward,candidate*B,bytes((i%251)+1 for i in range(B)))
            run_case(root,forward,base,"many",T,21,lambda s,i,b,h,k:many.oracle(s,i,b,h,2,slot=k),wide=True,same=True)
            _,seed3=jt.new_guest_dir(alloc,"three-clusters",forward);many.guest("forward",seed3);many.success(forward,seed3,2,"forward")
            with tempfile.TemporaryDirectory(prefix="noop-wide-",dir=root) as p:
                _,img=jt.new_guest_dir(pathlib.Path(p),"run",seed3);sha=vm.sha(seed3);guest("noop-wide",img)
                assert vm.sha(img)==sha==vm.sha(seed3)
                print("STAGINGPLUS multi-cluster no-op truncate/times and early nonresident link/size/unlink refusals: whole image byte-identical",flush=True)
            run_case(root,seed3,base,"free-many",T,29,lambda s,i,b,h,k:rel.oracle(s,i,b,h,3,"zero",slot=k),wide=True,same=True)
            run_case(root,seed3,base,"tail",T,30,lambda s,i,b,h,k:rel.oracle(s,i,b,h,3,"tail",slot=k),wide=True,same=True)
            run_case(root,seed3,base,"unlink",T,35,lambda s,i,b,h,k:un.oracle(s,i,b,h,3,slot=k),wide=True,same=True)
            unlink_failure(root,seed3,base)
            _,timed=jt.new_guest_dir(alloc,"times-baseline",promoted);guest("times-prep",timed)
            run_case(root,timed,base,"times",T,26,lambda s,i,b,h,k:times.oracle(s,i,b,k)[1],same=True)
            # Same-parent resident hardlinks and distinct allocated pending data.
            links.CROSS=False
            run_case(root,clean,base,"link-add",OCC,33,lambda s,i,b,h,k:links.oracle(s,i,b,False,k)[1])
            _,linked=jt.new_guest_dir(alloc,"linked",clean);links.guest("add-init",linked)
            run_case(root,linked,base,"link-remove",OCC,34,lambda s,i,b,h,k:links.oracle(s,i,b,True,k)[1])
            assert vm.sha(clean)==clean_sha
            # Cross-parent variant, independently prepared distinct parent blocks.
            cr=root/"crosslink";cr.mkdir();links.CROSS=True;cs,cb=links.prepare_cross(cr)
            run_case(root,cs,cb,"cross-add",OCC,39,lambda s,i,b,h,k:links.oracle(s,i,b,False,k)[1])
            _,cl=jt.new_guest_dir(cr,"linked",cs);links.guest("add-init",cl)
            run_case(root,cl,cb,"cross-remove",OCC,40,lambda s,i,b,h,k:links.oracle(s,i,b,True,k)[1]);links.CROSS=False
        if group in ("all","index"):
            # Existing native nonresident INDX leaf: directory mutations and cross-leaf rename.
            ix=root/"indexed";ix.mkdir();seed,jbase=native_seed(ix,"index-create-prep","INDEX_PREP=PASS")
            _,empty=jt.new_guest_dir(ix,"dir-base",seed);idir.guest("base",empty)
            run_case(root,empty,jbase,"index-mkdir",IDX,22,lambda s,i,b,h,k:idir.oracle(s,h,"mkdir"))
            _,present=jt.new_guest_dir(ix,"dir-present",empty);idir.guest("mkdir-only",present)
            run_case(root,present,jbase,"index-dir-rename",IDX,24,lambda s,i,b,h,k:idir.oracle(s,h,"rename"))
            run_case(root,present,jbase,"index-rmdir",IDX,23,lambda s,i,b,h,k:idir.oracle(s,h,"rmdir"))
            _,created=jt.new_guest_dir(ix,"file-create",empty);ic.guest("success",created)
            _,ready=jt.new_guest_dir(ix,"file-resize",created);ir.guest("init",ready)
            run_case(root,ready,jbase,"index-crossleaf",IDX,25,lambda s,i,b,h,k:crossleaf.oracle(s,h))
        if group in ("all","structural"):
            # Resident root promotion and allocated leaf split/deeper structures.
            pr=root/"promotion";pr.mkdir();seed,jbase=native_seed(pr,"index-promote-prep","PROMOTE_PREP=PASS")
            _,pbase=jt.new_guest_dir(pr,"base",seed);ip.guest("base",pbase)
            structural(root,pbase,jbase,"promote",17,4,ip.expected)
            sr=root/"split";sr.mkdir();seed,jbase=native_seed(sr,"index-split-prep","SPLIT_PREP=PASS")
            _,sbase=jt.new_guest_dir(sr,"split-base",seed);split.guest("base",sbase)
            structural(root,sbase,jbase,"split",18,5,split.expected)
            _,sebase=jt.new_guest_dir(sr,"separator-base",seed);sep.guest("base",sebase)
            run_case(root,sebase,jbase,"separator-resize",PROOF,27,lambda s,i,b,h,k:sep.oracle(s,h,"resize"))
            run_case(root,sebase,jbase,"separator-rename",PROOF,28,lambda s,i,b,h,k:sep.oracle(s,h,"rename"))
            for op,kind,count in (("root",31,4),("deep",32,6)):
                _,baseimg=jt.new_guest_dir(sr,op+"-base",seed);deep.guest(op+"-base",baseimg)
                structural(root,baseimg,jbase,"root-promote" if op=="root" else "deep-split",kind,count,lambda s:deep.expected(s,op))
    print("STAGINGPLUS_SUITE=PASS: all original fixtures unchanged." if group=="all" else f"STAGINGPLUS_GROUP=PASS {group}: all original fixtures unchanged.")
if __name__=="__main__":main()
