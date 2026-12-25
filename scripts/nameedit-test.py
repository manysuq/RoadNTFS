#!/usr/bin/env python3
"""Independent resident rename and unlink raw-oracle + actual QEMU fault cuts."""
import pathlib, tempfile, struct, importlib.util
import run as vm
def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod
jt=load('journal-test');rt=load('resident-test');ct=load('create-test');ms=load('metadata-fault-sweep')
B=4096
def guest(variant,disk,cfg=None,cut=False,allow_complete=False):
    d=disk.parent;arc=vm.initramfs("nameedit-"+variant,d);log=d/(variant+".log")
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,
            cut_marker="JOURNAL_POWER_CUT_READY" if cut else None,
            completed_marker="METADATA_FAULT_SWEEP_COMPLETE" if allow_complete else None)
    output=log.read_text()
    actual_cut="JOURNAL_POWER_CUT_READY" in output
    if cut and not (allow_complete and "METADATA_FAULT_SWEEP_COMPLETE" in output):
        assert actual_cut
    else:
        if allow_complete:assert "I/O error, dev" not in output
        assert "NAMEEDIT_GUEST=PASS" in output
    vm.persist(log,"nameedit-"+variant)
    return actual_cut

def index(rec):
    at=struct.unpack_from('<H',rec,20)[0]
    while True:
        typ,l=struct.unpack_from('<II',rec,at)
        assert typ!=0xffffffff
        if typ==0x90:break
        assert l>=24;at+=l
    n,vo=struct.unpack_from('<IH',rec,at+16);h=rec[at+vo+16:at+vo+n]
    pos,used,allocated=struct.unpack_from('<III',h);assert used==allocated==len(h)
    keys=[]
    while pos<used:
        ref,l,kl,flags=struct.unpack_from('<QHHH',h,pos)
        assert l>=16 and pos+l<=used
        if flags==2:assert pos+l==used;break
        assert flags==0
        k=h[pos+16:pos+16+kl];keys.append((k[66:].decode('utf-16le'),ref,k))
        pos+=l
    assert keys==sorted(keys,key=lambda x:x[0].upper());return keys
def oracle(seed,hdr,op):
    state,kind,num,seq,par,pseq,entries,old,new=hdr
    assert kind==(5 if op=='rename' else 6)
    target,rs=rt.record_loc(seed,num);parent,_=rt.record_loc(seed,par);dirty,_=rt.record_loc(seed,3)
    if op=='rename':
        plan=[dirty//B*B,target//B*B,parent//B*B];ti,pi=1,2
    else:
        bitmap=ct.bitmap_loc(seed,num);plan=[dirty//B*B,parent//B*B,target//B*B,bitmap//B*B];ti,pi=2,1
    assert [x[0] for x in entries]==plan
    raw=seed.read_bytes()
    for disk,a in zip(plan,old):assert raw[disk:disk+B]==a
    r0=rt.decoded(old[ti],target%B,rs);r1=rt.decoded(new[ti],target%B,rs)
    at,n=rt.attr_value(r0,0x80);assert r0[at:at+n]==b'keepme'
    at,n=rt.attr_value(r1,0x80);assert r1[at:at+n]==b'keepme'
    at,n=rt.attr_value(r0,0x30);k0=r0[at:at+n];assert k0[66:].decode('utf-16le')=='victim.txt'
    kold=index(rt.decoded(old[pi],parent%B,rs));knew=index(rt.decoded(new[pi],parent%B,rs))
    ref=num|(seq<<48)
    assert ('victim.txt',ref,k0) in kold
    other=[k for k in kold if k[1]!=ref]
    if op=='rename':
        at,n=rt.attr_value(r1,0x30);k1=r1[at:at+n];assert k1[66:].decode('utf-16le')=='long-renamed-victim.txt'
        assert k1[:24]==k0[:24] and k1[32:64]==k0[32:64]
        assert struct.unpack_from('<HH',r1,16)==(seq,1)
        assert ('long-renamed-victim.txt',ref,k1) in knew
        assert [k for k in knew if k[1]!=ref]==other
    else:
        assert knew==other
        ns=(seq+1)&65535;ns=1 if ns in (0,65535) else ns
        assert struct.unpack_from('<HH',r1,16)==(ns,0) and struct.unpack_from('<H',r1,22)[0]==0
        exp=bytearray(old[3]);mask=1<<(num%8);assert exp[bitmap%B]&mask;exp[bitmap%B]&=~mask;assert new[3]==exp
    for i,loc in [(ti,target),(pi,parent)]:
        off=loc%B;assert new[i][:off]==old[i][:off] and new[i][off+rs:]==old[i][off+rs:]
    exp=bytearray(old[0]);rt.dirty(exp,dirty%B,rs);assert exp==new[0]
    print('Independent',op,'MFT, exact data/FILE_NAME, sorted I30, dirty and bitmap (unlink) verified.')
    return plan
def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.simple();vm.complex_images();vm.run('make','-j2')
    source=vm.IMAGES/'complex.img';before=vm.sha(source)
    with tempfile.TemporaryDirectory(prefix='nameedit-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d,seed=jt.new_guest_dir(root,'native-prep',source)
        log=d/'prep.log';vm.qemu(vm.initramfs('ns-prep',d),[seed],log,writable=True);assert 'NS_PREP=PASS' in log.read_text()
        runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1]
        d,clean=jt.new_guest_dir(root,'init',seed);guest('init',clean)
        for op in ("rename","unlink"):
            def inspect(img,slot=None):
                h=ct.header(img,jbase,slot)
                plan=oracle(clean,h,op)
                return h[0],plan,h[-2],h[-1]
            ms.sweep(root,clean,jbase,op,guest,op+"-fail","recover-old",op+"-new","recovery-fail",inspect)
    assert vm.sha(source)==before
    print('NAMEEDIT_SUITE=PASS: all original fixtures unchanged.')
if __name__=='__main__':main()
