#!/usr/bin/env python3
"""Actual bounded nested mkdir/rmdir and independent raw NTFS metadata oracle."""
import pathlib,tempfile,struct,importlib.util
import run as vm
def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod
jt=load('journal-test');rt=load('resident-test');ct=load('create-test');nt=load('nameedit-test')
B=4096
def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('diredit-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    assert ('JOURNAL_POWER_CUT_READY' if cut else 'DIREDIT_GUEST=PASS') in log.read_text()
    vm.persist(log,'diredit-'+variant)
def oracle(seed,hdr,op):
    state,kind,num,seq,par,pseq,entries,old,new=hdr
    mk=op=='mkdir';assert kind==(8 if mk else 9)
    target,rs=rt.record_loc(seed,num);parent,_=rt.record_loc(seed,par);dirty,_=rt.record_loc(seed,3);bitmap=ct.bitmap_loc(seed,num)
    if mk:plan=[dirty//B*B,target//B*B,bitmap//B*B,parent//B*B];ti,pi,bi=1,3,2
    else:plan=[dirty//B*B,parent//B*B,target//B*B,bitmap//B*B];ti,pi,bi=2,1,3
    assert [x[0] for x in entries]==plan
    raw=seed.read_bytes()
    for disk,a in zip(plan,old):assert raw[disk:disk+B]==a
    # New or previously live dir must be exactly plain SI/FN/resident empty I30.
    rec=rt.decoded((new if mk else old)[ti],target%B,rs)
    assert struct.unpack_from('<HH',rec,16)==(seq,1) and struct.unpack_from('<H',rec,22)[0]==3
    at,n=rt.attr_value(rec,0x30);key=rec[at:at+n];name='new-dir' if mk else 'victim-dir'
    assert key[66:].decode('utf-16le')==name and struct.unpack_from('<I',key,56)[0]==0x10000020
    assert nt.index(rec)==[]
    pos=struct.unpack_from('<H',rec,20)[0];kinds=[]
    while True:
        typ,l=struct.unpack_from('<II',rec,pos)
        if typ==0xffffffff:break
        assert l>=24;kinds.append(typ);pos+=l
    assert kinds==[0x10,0x30,0x90]
    oldkeys=nt.index(rt.decoded(old[pi],parent%B,rs));newkeys=nt.index(rt.decoded(new[pi],parent%B,rs))
    item=(name,num|(seq<<48),key)
    if mk:assert item not in oldkeys and item in newkeys and [x for x in newkeys if x!=item]==oldkeys
    else:
        assert item in oldkeys and item not in newkeys and [x for x in oldkeys if x!=item]==newkeys
        r=rt.decoded(new[ti],target%B,rs);ns=(seq+1)&65535;ns=1 if ns in (0,65535) else ns
        assert struct.unpack_from('<HH',r,16)==(ns,0) and struct.unpack_from('<H',r,22)[0]==0
    exp=bytearray(old[bi]);mask=1<<(num%8)
    if mk:assert not exp[bitmap%B]&mask;exp[bitmap%B]|=mask
    else:assert exp[bitmap%B]&mask;exp[bitmap%B]&=~mask
    assert new[bi]==exp
    for i,loc in [(ti,target),(pi,parent)]:
        off=loc%B;assert new[i][:off]==old[i][:off] and new[i][off+rs:]==old[i][off+rs:]
    exp=bytearray(old[0]);rt.dirty(exp,dirty%B,rs);assert exp==new[0]
    print('Independent',op,'MFT, empty resident I30 directory, sorted parent index, bitmap and dirty verified.')
    return plan
def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.simple();vm.complex_images();vm.run('make','-j2')
    source=vm.IMAGES/'complex.img';before=vm.sha(source)
    with tempfile.TemporaryDirectory(prefix='diredit-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d,seed=jt.new_guest_dir(root,'native-prep',source)
        log=d/'prep.log';vm.qemu(vm.initramfs('ns-prep',d),[seed],log,writable=True);assert 'NS_PREP=PASS' in log.read_text()
        runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1]
        d,clean=jt.new_guest_dir(root,'init',seed);guest('init',clean)
        baseline=jt.normalized(clean,jbase);assert jt.latest(clean,jbase)[1]==0
        for op in ('mkdir','rmdir'):
            for label,ordinal,state,applied in [('second-target',12,1,2),('third-target',13,1,3),('commit',14,1,4),('dirty-clear',15,2,4),('clean',16,2,4)]:
                d,failed=jt.new_guest_dir(root,op+'-'+label,clean)
                guest(op+'-fail',failed,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
                hdr=ct.header(failed,jbase);assert hdr[0]==state
                plan=oracle(clean,hdr,op);old,new=hdr[-2:];pending=baseline.copy()
                for i in range(applied):pending[plan[i]:plan[i]+B]=new[i]
                if label=='clean':pending[plan[0]:plan[0]+B]=old[0]
                assert jt.normalized(failed,jbase)==pending
                expected_new=baseline.copy()
                for i in range(1,len(plan)):expected_new[plan[i]:plan[i]+B]=new[i]
                src=failed
                if label=='commit':
                    d,interrupted=jt.new_guest_dir(root,op+'-rollback',failed)
                    guest('recovery-fail',interrupted,rt.config(d/'fault.conf',plan[2]//512),cut=True)
                    pending[plan[1]:plan[1]+B]=old[1];assert jt.normalized(interrupted,jbase)==pending;src=interrupted
                d,recovered=jt.new_guest_dir(root,op+'-'+label+'-recover',src)
                guest(op+'-new' if state==2 else 'recover-old',recovered)
                assert jt.latest(recovered,jbase)[1]==0
                assert jt.normalized(recovered,jbase)==(expected_new if state==2 else baseline)
                print('Exact whole-volume',op,'rollback/finalization after',label)
    assert vm.sha(source)==before
    print('DIREDIT_SUITE=PASS: all original fixtures unchanged.')
if __name__=='__main__':main()
