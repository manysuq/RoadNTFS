#!/usr/bin/env python3
"""Actual cross-parent directory moves on disposable guest images."""
import argparse,pathlib,tempfile,struct,os,importlib.util
import run as vm
def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
a=load('allocation-test');jt,rt,ct=a.jt,a.rt,a.ct
nt=load('nameedit-test');ms=load('metadata-fault-sweep');B=4096
SRC='sandbox/moving';DST='linkdst/inner/moved-folder'
def guest(variant,disk,cfg=None,cut=False,allow_complete=False):
    d=disk.parent;arc=vm.initramfs('dirmove-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None,
            completed_marker='METADATA_FAULT_SWEEP_COMPLETE' if allow_complete else None)
    output=log.read_text();actual='JOURNAL_POWER_CUT_READY' in output
    if cut and not (allow_complete and 'METADATA_FAULT_SWEEP_COMPLETE' in output):assert actual
    else:assert 'DIRMOVE_GUEST=PASS' in output
    vm.persist(log,'dirmove-'+variant);return actual
def oracle(seed,failed,base,slot=None):
    state,kind,num,seq,par,pseq,entries,old,new=ct.header(failed,base,slot)
    assert kind==45 and len(entries)==4 and state in (1,2)
    if slot is None:slot=jt.latest(failed,base)[2]
    raw=failed.read_bytes();dest,dseq,n=struct.unpack_from('<QQI',raw,base+slot*B+108);assert n==0
    assert num==rt.inode(seed,SRC) and par==rt.inode(seed,'sandbox') and dest==rt.inode(seed,'linkdst/inner')
    target,rs=rt.record_loc(seed,num);parent,_=rt.record_loc(seed,par);dparent,_=rt.record_loc(seed,dest);dirty,_=rt.record_loc(seed,3)
    plan=[x//B*B for x in (dirty,target,parent,dparent)]
    assert len(set(plan))==4 and [x[0] for x in entries]==plan
    raw=seed.read_bytes()
    for disk,b in zip(plan,old):assert raw[disk:disk+B]==b
    r0=rt.decoded(old[1],target%B,rs);r1=rt.decoded(new[1],target%B,rs)
    assert struct.unpack_from('<HH',r0,16)==struct.unpack_from('<HH',r1,16)==(seq,1)
    assert struct.unpack_from('<H',r0,22)==struct.unpack_from('<H',r1,22)==(3,)
    assert a.get_attr(r0,0x90,'$I30')[1]==a.get_attr(r1,0x90,'$I30')[1]
    for kind in (0xd0,0xe0):assert a.get_attr(r0,kind)[1]==a.get_attr(r1,kind)[1]
    at,n=rt.attr_value(r0,0x30);k0=r0[at:at+n];at,n=rt.attr_value(r1,0x30);k1=r1[at:at+n]
    assert struct.unpack_from('<Q',k0)[0]==par|(pseq<<48) and struct.unpack_from('<Q',k1)[0]==dest|(dseq<<48)
    assert k0[66:].decode('utf-16le')=='moving' and k1[66:].decode('utf-16le')=='moved-folder'
    assert k0[8:24]==k1[8:24] and k0[32:64]==k1[32:64]
    ref=num|(seq<<48)
    # Native directory FILE_NAME duplicated fields can be stale; identity
    # (name, reference, parent ref, namespace and dir flags) is exact.
    before=nt.index(rt.decoded(old[2],parent%B,rs));after=nt.index(rt.decoded(new[2],parent%B,rs))
    src=next(k for k in before if k[0]=='moving' and k[1]==ref)
    assert src[2][:8]==k0[:8] and src[2][56:]==k0[56:] and after==[k for k in before if k!=src]
    before=nt.index(rt.decoded(old[3],dparent%B,rs));after=nt.index(rt.decoded(new[3],dparent%B,rs))
    dst=('moved-folder',ref,k1)
    assert dst in after and before==[k for k in after if k!=dst]
    for i,loc in [(1,target),(2,parent),(3,dparent)]:
        off=loc%B;assert new[i][:off]==old[i][:off] and new[i][off+rs:]==old[i][off+rs:]
    exp=bytearray(old[0]);rt.dirty(exp,dirty%B,rs);assert exp==new[0]
    print('Independent exact directory child I30 unchanged, target FILE_NAME parent changed, source/dest keys and dirty verified.',flush=True)
    return state,plan,old,new
def ancestry_refusal(root,seed,base):
    # The source subtree must not become an ancestor of the destination.
    # Alter the untouched intermediate ancestor's validly sealed
    # FILE_NAME parent reference in a durable PREPARED image.
    d,img=jt.new_guest_dir(root,'ancestry-cut',seed)
    guest('fail',img,ct.ordinal_conf(d/'fault.conf',8),cut=True)
    state,plan,old,new=oracle(seed,img,base);assert state==1
    _,bad=jt.new_guest_dir(root,'ancestor-forged',img)
    ancestor=rt.inode(seed,'linkdst');target=rt.inode(seed,SRC)
    vol=a.RawVolume(seed);record=vol.record(ancestor);target_rec=vol.record(target)
    at=vol.location(ancestor);assert at//B*B not in plan
    fn,len_=rt.attr_value(record,0x30);tseq=struct.unpack_from('<H',target_rec,16)[0]
    struct.pack_into('<Q',record,fn,target|(tseq<<48))
    with vm.regular(bad).open('r+b') as f:f.seek(at);f.write(rt.seal(record));f.flush();os.fsync(f.fileno())
    before=vm.sha(bad);guest('recovery-fail',bad,cut=True);assert vm.sha(bad)==before
    print('Corrupt untouched ancestor parent reference refused before replay, SHA unchanged.',flush=True)
def ea_refusal(root,seed):
    _,bad=jt.new_guest_dir(root,'bad-ea',seed)
    vol=a.RawVolume(seed);num=rt.inode(seed,SRC);rec=vol.record(num)
    off,attr=a.get_attr(rec,0xe0);size,vo=struct.unpack_from('<IH',attr,16)
    assert size==60 and attr[vo+48:vo+54]==b'$LXMOD'
    # Change only type bits to regular-file mode; valid USA and resident
    # attribute geometry, but inconsistent with directory semantics.
    struct.pack_into('<I',rec,off+vo+55,0o100755)
    with vm.regular(bad).open('r+b') as f:f.seek(vol.location(num));f.write(rt.seal(rec));f.flush();os.fsync(f.fileno())
    before=vm.sha(bad);guest('refuse',bad);assert vm.sha(bad)==before
    print('Malformed native directory EA mode refused without modifying any volume byte.',flush=True)
def main():
    p=argparse.ArgumentParser();p.add_argument('--smoke-only',action='store_true');args=p.parse_args()
    if os.geteuid()==0:raise RuntimeError('Never host root')
    os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='dirmove-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'native-prep';d.mkdir()
        seed=d/'volume.img';vm.format_image(seed,64*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('alloc-prep-dirmove',d),[seed],log,writable=True);assert 'ALLOC_PREP=PASS' in log.read_text()
        original=vm.sha(seed);runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;base=runs[0][1]
        _,clean=jt.new_guest_dir(root,'init',seed);guest('init',clean)
        vol=a.RawVolume(clean);nodes=[rt.inode(clean,x) for x in ('sandbox','linkdst/inner',SRC,'linkdst')]
        assert len({vol.location(n)//B for n in nodes})==4,(nodes,[vol.location(n)//B for n in nodes])
        before=vm.sha(clean)
        _,smoke=jt.new_guest_dir(root,'smoke',clean);guest('smoke',smoke);assert vm.sha(clean)==before
        if not args.smoke_only:
            ms.sweep(root,clean,base,'dirmove',guest,'fail','recover-old','recover-new','recovery-fail',lambda img,slot=None:oracle(clean,img,base,slot),rollback_order=[3,1,2])
            ancestry_refusal(root,clean,base)
            ea_refusal(root,clean)
        assert vm.sha(clean)==before and vm.sha(seed)==original
        print('DIRMOVE_SUITE=PASS: all original synthetic images unchanged.')
if __name__=='__main__':main()
