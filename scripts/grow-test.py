#!/usr/bin/env python3
"""Actual guest one-cluster grow/shrink/append, independent raw recovery oracle.
Only private regular image clones; never run as root on the host.
"""
import argparse, os, pathlib, shutil, struct, tempfile, importlib.util
import run as vm

sp=importlib.util.spec_from_file_location('allocate',pathlib.Path(__file__).with_name('allocation-test.py'))
alloc=importlib.util.module_from_spec(sp);sp.loader.exec_module(alloc)
jt,rt,ct=alloc.jt,alloc.rt,alloc.ct
B=alloc.B;TARGET=alloc.TARGET

def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('grow-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    if cut:assert 'JOURNAL_POWER_CUT_READY' in log.read_text()
    else:assert 'GROW_GUEST=PASS' in log.read_text()
    vm.persist(log,'grow-'+variant)

def file_info(vol,num):
    rec=vol.record(num);_,a=alloc.get_attr(rec,0x80)
    assert a[8]==1 and a[9]==0 and struct.unpack_from('<H',a,12)[0]==0
    assert struct.unpack_from('<QQ',a,16)==(0,0)
    runs=alloc.runlist(a);assert len(runs)==1 and runs[0][0]==0 and runs[0][2]==1
    lcn=runs[0][1]
    allocated,size,init=struct.unpack_from('<QQQ',a,40)
    assert allocated==B and size==init and 0<size<=B
    assert vol.bit(lcn)
    owners=[r for r in vol.owners() if r[3]<=lcn<r[3]+r[4]]
    assert owners==[(num,0x80,'',lcn,1)],owners
    return lcn,size

def bitmap_bytes(vol):
    return b''.join(vol.raw[l*B:(l+n)*B] for _,l,n in vol.bits)

def smoke(seed,img):
    original=alloc.RawVolume(seed);actual=alloc.RawVolume(img)
    num=rt.inode(img,TARGET);assert num==rt.inode(seed,TARGET)
    lcn,old_size=file_info(original,num);new_lcn,size=file_info(actual,num)
    assert lcn==new_lcn and old_size==708 and size==B
    contents=vm.run('ntfscat',img,'/'+TARGET,capture_output=True).stdout
    order=contents[900:908];assert order in (b'AAAABBBB',b'BBBBAAAA')
    expected=bytearray(B);expected[:8]=b'basePOST';expected[900:908]=order
    expected[1000:1004]=b'MORE';expected[4092:4096]=b'END!'
    assert contents==expected and actual.raw[lcn*B:(lcn+1)*B]==expected
    assert bitmap_bytes(actual)==bitmap_bytes(original)
    vm.run('ntfsfix','-n',img)
    print('Independent smoke: physical cluster and entire bitmap unchanged, exact bytes, cleared truncated tail, unique append ranges.')

def oracle(seed,failed,base,hdr,shrink=False,slot=None):
    state,kind,num,seq,par,pseq,entries,old,new=hdr
    assert kind==12 and len(entries)==4 and state in (1,2)
    raw=failed.read_bytes()
    if slot is None:slot=jt.latest(failed,base)[2]
    size,off,length=(300,0,0) if shrink else (904,900,4)
    assert struct.unpack_from('<QQI',raw,base+slot*B+108)==(size,off,length)
    vol=alloc.RawVolume(seed);target=vol.location(num);parent=vol.location(par);dirty=vol.location(3);rs=vol.rs
    lcn,old_size=file_info(vol,num);assert old_size==708
    plan=[dirty//B*B,lcn*B,target//B*B,parent//B*B]
    assert [x[0] for x in entries]==plan and len(set(plan))==4
    for where,pic in zip(plan,old):assert vol.raw[where:where+B]==pic
    expected=bytearray(old[1]);expected[old_size:]=bytes(B-old_size)
    if shrink:expected[size:]=bytes(B-size)
    else:expected[off:off+length]=b'MORE'
    assert new[1]==expected
    prev=rt.decoded(old[2],target%B,rs);nr=rt.decoded(new[2],target%B,rs)
    assert struct.unpack_from('<HH',nr,16)==(seq,1)
    _,old_a=alloc.get_attr(prev,0x80);_,a=alloc.get_attr(nr,0x80)
    assert struct.unpack_from('<QQQ',a,40)==(B,size,size)
    assert alloc.runlist(a)==alloc.runlist(old_a)==[(0,lcn,1)]
    at,n=rt.attr_value(nr,0x30);key=nr[at:at+n]
    assert struct.unpack_from('<QQ',key,40)==(B,size)
    assert struct.unpack_from('<Q',key,0)[0]==(par|(pseq<<48))
    si_at,_=rt.attr_value(nr,0x10);assert nr[si_at+8:si_at+24]==key[16:32]
    alloc.key_in_parent(rt.decoded(new[3],parent%B,rs),num,seq,key)
    for i,where in [(2,target),(3,parent)]:
        off=where%B;assert new[i][:off]==old[i][:off] and new[i][off+rs:]==old[i][off+rs:]
    expected_dirty=bytearray(old[0]);rt.dirty(expected_dirty,dirty%B,rs)
    assert expected_dirty==new[0]
    assert b"".join(raw[l*B:(l+n)*B] for _,l,n in vol.bits)==bitmap_bytes(vol)
    print('Independent oracle: exact one existing owner, unchanged mapping/volume bitmap, initialized/zero tail, duplicate FN/I30 + SI and dirty.')
    return plan

def corrupt_new_log(root,dirty_failure,jbase):
    _,img=jt.new_guest_dir(root,'corrupt-checksum-valid-slack',dirty_failure)
    _,state,slot=jt.latest(img,jbase);assert state==1
    raw=img.read_bytes();hdr=bytearray(raw[jbase+slot*B:jbase+(slot+1)*B])
    count=struct.unpack_from('<I',hdr,68)[0];assert count==4
    at=jbase+(2+count+1)*B;data=bytearray(raw[at:at+B]);assert data[-1]==0;data[-1]=0xAA
    struct.pack_into('<I',hdr,128+1*16+12,jt.crc32c(data));struct.pack_into('<I',hdr,B-4,jt.crc32c(hdr[:-4]))
    alloc.write_patch(img,at,data);alloc.write_patch(img,jbase+slot*B,hdr)
    before=vm.sha(img);guest('recovery-refuse',img);assert vm.sha(img)==before
    print('Checksum-consistent dishonest NEW data/slack refused before any recovery write.')

def corrupt_owners(root,seed):
    vol=alloc.RawVolume(seed);num=rt.inode(seed,TARGET);lcn,_=file_info(vol,num)
    _,img=jt.new_guest_dir(root,'clear-existing-owner-bit',seed)
    at=vol.bit_location(lcn);alloc.write_patch(img,at,bytes([vol.raw[at]&~(1<<(lcn%8))]))
    before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
    print('Existing mapping with clear volume bitmap bit refused byte-identically.')
    _,img=jt.new_guest_dir(root,'cross-linked-existing-owner',seed)
    other=rt.inode(img,'occupied.bin');r=vol.record(other);off,a=alloc.get_attr(r,0x80)
    alloc.replace_raw_runlist(img,vol.location(other),r,off,a,alloc.encode_runs([(0,lcn,1)]))
    bad=alloc.RawVolume(img);owners=[r for r in bad.owners() if r[3]<=lcn<r[3]+r[4]]
    assert {r[0] for r in owners}=={num,other}
    before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
    print('Existing cross-linked data cluster refused byte-identically.')

def fault_suite(root,seed,jbase):
    baseline=jt.normalized(seed,jbase)
    scenarios=[('dirty',10,1,0,False),('data',11,1,1,False),
               ('target',12,1,2,False),('parent',13,1,3,False),
               ('commit',14,1,4,False),('dirty-clear',15,2,4,True),
               ('clean-header',16,2,4,True)]
    d,failed=jt.new_guest_dir(root,'prepared-failure',seed)
    guest('fail',failed,ct.ordinal_conf(d/'fault.conf',9),cut=True)
    assert jt.latest(failed,jbase)[1]==0 and jt.normalized(failed,jbase)==baseline
    _,recovered=jt.new_guest_dir(root,'prepared-recover',failed);guest('recover-old',recovered)
    assert jt.latest(recovered,jbase)[1]==0 and jt.normalized(recovered,jbase)==baseline
    print('Prepared publication failure leaves original image intact.')
    for label,ordinal,state,applied,committed in scenarios+[('shrink-commit',14,1,4,False),('shrink-dirty-clear',15,2,4,True)]:
        shrink=label.startswith('shrink-')
        d,failed=jt.new_guest_dir(root,label+'-failure',seed)
        guest('shrink-fail' if shrink else 'fail',failed,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
        hdr=ct.header(failed,jbase);assert hdr[0]==state,(label,hdr[0])
        plan=oracle(seed,failed,jbase,hdr,shrink);old,new=hdr[-2:]
        pending=baseline.copy()
        for i in range(applied):pending[plan[i]:plan[i]+B]=new[i]
        if label=='clean-header':pending[plan[0]:plan[0]+B]=old[0]
        assert jt.normalized(failed,jbase)==pending,(label,'actual write prefix')
        expected_new=baseline.copy()
        for i in range(1,4):expected_new[plan[i]:plan[i]+B]=new[i]
        src=failed
        if label=='dirty':dirty_failure=failed
        if label=='commit':
            d,interrupted=jt.new_guest_dir(root,'rollback-parent-failure',failed)
            guest('recovery-fail',interrupted,rt.config(d/'fault.conf',plan[3]//512),cut=True)
            assert jt.latest(interrupted,jbase)[1]==1
            pending[plan[2]:plan[2]+B]=old[2]
            assert jt.normalized(interrupted,jbase)==pending
            src=interrupted
        _,recovered=jt.new_guest_dir(root,label+'-recover',src)
        mode=('recover-shrunk' if shrink else 'recover-new') if committed else 'recover-old'
        guest(mode,recovered)
        assert jt.latest(recovered,jbase)[1]==0
        assert jt.normalized(recovered,jbase)==(expected_new if committed else baseline),(label,'whole-volume recovery')
        print('Exact whole-volume '+('finalization' if committed else 'rollback')+' after '+label+' interruption.')
    corrupt_new_log(root,dirty_failure,jbase);corrupt_owners(root,seed)
    print('GROW_FAULT_SUITE=PASS including shrink replay, owner and CRC-valid dishonest-log refusal.')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--reuse-synthetic',action='store_true');parser.add_argument('--smoke-only',action='store_true');parser.add_argument('--keep',action='store_true');a=parser.parse_args()
    if os.geteuid()==0:raise RuntimeError('Never run as root on host')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9')
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    root=pathlib.Path(tempfile.mkdtemp(prefix='grow-suite-',dir=vm.TMP));print('Private grow suite',root,flush=True)
    passed=False
    try:
        if a.reuse_synthetic:
            source=vm.IMAGES/'alloc-promoted.img'
            assert source.is_file() and not source.is_symlink()
            source_sha=vm.sha(source)
            _,seed=jt.new_guest_dir(root,'promoted',source)
            jbase=jt.mapping(seed,jt.JNAME)[0][1]
            assert vm.sha(source)==source_sha
        else:
            clean,jbase=alloc.prepare(root)
            _,seed=jt.new_guest_dir(root,'promoted',clean)
            alloc.guest('success',seed);alloc.native_bytes(seed,clean)
        before=vm.sha(seed)
        _,success=jt.new_guest_dir(root,'success',seed);guest('success',success);smoke(seed,success)
        assert vm.sha(seed)==before
        print('GROW_SMOKE=PASS with actual O_APPEND and native remount.')
        if not a.smoke_only:fault_suite(root,seed,jbase)
        assert vm.sha(seed)==before
        passed=True
    finally:
        if passed and not a.keep:shutil.rmtree(root)
        else:print('Preserved disposable fixture',root,flush=True)
if __name__=='__main__':main()
