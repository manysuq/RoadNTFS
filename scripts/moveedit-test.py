#!/usr/bin/env python3
"""Bounded real cross-parent regular-file move + exact durable metadata oracle."""
import pathlib,tempfile,struct,importlib.util
import run as vm
def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod
jt=load('journal-test');rt=load('resident-test');ct=load('create-test');nt=load('nameedit-test');ms=load('metadata-fault-sweep')
B=4096
def guest(variant,disk,cfg=None,cut=False,allow_complete=False):
    d=disk.parent;arc=vm.initramfs('moveedit-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None,
            completed_marker='METADATA_FAULT_SWEEP_COMPLETE' if allow_complete else None)
    output=log.read_text();actual_cut='JOURNAL_POWER_CUT_READY' in output
    if cut and not (allow_complete and 'METADATA_FAULT_SWEEP_COMPLETE' in output):assert actual_cut
    else:
        if allow_complete:assert 'I/O error, dev' not in output
        assert 'MOVEEDIT_GUEST=PASS' in output
    vm.persist(log,'moveedit-'+variant);return actual_cut
def oracle(seed,failed,base,slot=None):
    hdr=ct.header(failed,base,slot);state,kind,num,seq,par,pseq,entries,old,new=hdr
    assert kind==11 and len(entries)==4 and state in (1,2)
    if slot is None:slot=jt.latest(failed,base)[2]
    raw=failed.read_bytes();dest,dseq,n=struct.unpack_from('<QQI',raw,base+slot*B+108);assert n==0
    target,rs=rt.record_loc(seed,num);parent,_=rt.record_loc(seed,par);dparent,_=rt.record_loc(seed,dest);dirty,_=rt.record_loc(seed,3)
    plan=[x//B*B for x in (dirty,target,parent,dparent)];assert len(set(plan))==4
    assert [x[0] for x in entries]==plan
    raw=seed.read_bytes()
    for disk,a in zip(plan,old):assert raw[disk:disk+B]==a
    r0=rt.decoded(old[1],target%B,rs);r1=rt.decoded(new[1],target%B,rs)
    for rec in (r0,r1):
        at,n=rt.attr_value(rec,0x80);assert rec[at:at+n]==b'keepme';assert struct.unpack_from('<HH',rec,16)==(seq,1)
    at,n=rt.attr_value(r0,0x30);k0=r0[at:at+n];at,n=rt.attr_value(r1,0x30);k1=r1[at:at+n]
    assert struct.unpack_from('<Q',k0)[0]==par|(pseq<<48) and struct.unpack_from('<Q',k1)[0]==dest|(dseq<<48)
    assert k0[66:].decode('utf-16le')=='victim.txt' and k1[66:].decode('utf-16le')=='long-moved-victim.txt'
    assert k0[8:24]==k1[8:24] and k0[32:64]==k1[32:64]
    ref=num|(seq<<48);src_item=('victim.txt',ref,k0);dst_item=('long-moved-victim.txt',ref,k1)
    keys0=nt.index(rt.decoded(old[2],parent%B,rs));keys1=nt.index(rt.decoded(new[2],parent%B,rs));assert src_item in keys0 and keys1==[k for k in keys0 if k!=src_item]
    keys0=nt.index(rt.decoded(old[3],dparent%B,rs));keys1=nt.index(rt.decoded(new[3],dparent%B,rs));assert dst_item in keys1 and keys0==[k for k in keys1 if k!=dst_item]
    for i,loc in [(1,target),(2,parent),(3,dparent)]:
        off=loc%B;assert new[i][:off]==old[i][:off] and new[i][off+rs:]==old[i][off+rs:]
    exp=bytearray(old[0]);rt.dirty(exp,dirty%B,rs);assert exp==new[0]
    print('Independent move target data/FILE_NAME/parent reference, exact sorted old/new parent I30 and dirty verified.')
    return state,plan,old,new
def native_rename_oracle(seed,clean):
    import re
    info=vm.run('ntfsinfo','-F','/sandbox',seed,capture_output=True,text=True).stdout
    par=int(re.search(r'Dumping Inode (\d+)',info).group(1))
    def record(img,num):
        raw=img.read_bytes();p,rs=rt.record_loc(img,num);return rt.decoded(raw[p//B*B:p//B*B+B],p%B,rs)
    before=nt.index(record(seed,par));after=nt.index(record(clean,par))
    source=next(x for x in before if x[0]=='native.bin');dest=next(x for x in after if x[0]=='native-renamed.bin')
    assert source[1]==dest[1];num=source[1]&((1<<48)-1)
    old,new=record(seed,num),record(clean,num)
    def raw_attr(rec,typ):
        pos=struct.unpack_from('<H',rec,20)[0]
        while True:
            kind,l=struct.unpack_from('<II',rec,pos);assert kind!=0xffffffff and l>=24
            if kind==typ:return rec[pos:pos+l]
            pos+=l
    assert raw_attr(old,0x50)==raw_attr(new,0x50) and raw_attr(old,0x80)==raw_attr(new,0x80)
    at,n=rt.attr_value(new,0x30);key=new[at:at+n]
    assert key==dest[2] and struct.unpack_from('<QQ',key,40)==(8192,8192)
    print('Independent legacy native SI48 + resident security descriptor and nonresident DATA bytes preserved; stale FN sizes refreshed.')
def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.simple();vm.complex_images();vm.run('make','-j2');source=vm.IMAGES/'complex.img';before=vm.sha(source)
    with tempfile.TemporaryDirectory(prefix='moveedit-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d,seed=jt.new_guest_dir(root,'native-prep',source)
        log=d/'prep.log';vm.qemu(vm.initramfs('ns-prep',d),[seed],log,writable=True);assert 'NS_PREP=PASS' in log.read_text()
        payload=d/'payload.bin';vm.exclusive(payload,data=bytes((i*37)%251 for i in range(8192)))
        # The journal anchor occupies record224 in this native seed; consume
        # neighboring free slots so the ordinary file's MFT block is distinct.
        tiny=d/'pad';vm.exclusive(tiny,data=b'x')
        for i in range(3):vm.run('ntfscp','-f',seed,tiny,f'/reserve/pad-{i}.txt')
        vm.run('ntfscp','-f',seed,payload,'/sandbox/native.bin')
        runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1]
        d,clean=jt.new_guest_dir(root,'init',seed);guest('init',clean)
        native_rename_oracle(seed,clean)
        ms.sweep(root,clean,jbase,'move',guest,'fail','recover-old','recover-new','recovery-fail',lambda img,slot=None:oracle(clean,img,jbase,slot))
    assert vm.sha(source)==before;print('MOVEEDIT_SUITE=PASS: all original fixtures unchanged.')
if __name__=='__main__':main()
