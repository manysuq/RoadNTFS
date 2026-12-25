#!/usr/bin/env python3
"""Actual guest truncate-to-zero, native bitmap/physical bytes and recovery.
No host mounts/modules, only dedicated private regular synthetic images.
"""
import argparse, importlib.util, pathlib, os, shutil, struct, tempfile
import run as vm

def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod

own=load('ownership-test');grow=own.grow;a=grow.alloc;jt,rt,ct=a.jt,a.rt,a.ct
B=a.B;TARGET=a.TARGET

def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('free-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    if cut:assert 'JOURNAL_POWER_CUT_READY' in log.read_text()
    else:assert 'FREE_GUEST=PASS' in log.read_text()
    vm.persist(log,'free-'+variant)

def expected_reallocated():
    b=bytearray(B);b[10:13]=b'REC';b[704:708]=b'NEW!';return bytes(b)

def independent_success(seed,img,variant):
    old=a.RawVolume(seed);new=a.RawVolume(img)
    num=rt.inode(img,TARGET);assert num==rt.inode(seed,TARGET)
    lcn,old_size=grow.file_info(old,num);assert old_size==708
    raw=new.raw[lcn*B:(lcn+1)*B]
    rec=new.record(num);_,data=a.get_attr(rec,0x80)
    if variant=='reallocate':
        assert grow.file_info(new,num)==(lcn,708)
        assert raw==expected_reallocated()
        assert grow.bitmap_bytes(new)==grow.bitmap_bytes(old)
        logical=expected_reallocated()[:708];sizes=(B,708)
    else:
        new.assert_free(lcn)
        assert data[8]==0 and struct.unpack_from('<I',data,16)[0]==0
        assert [n for n in range(old.total) if old.bit(n)!=new.bit(n)]==[lcn]
        assert raw==(expected_reallocated() if variant=='success' else old.raw[lcn*B:(lcn+1)*B])
        logical=b'';sizes=(0,0)
    _,old_data=a.get_attr(old.record(num),0x80)
    assert struct.unpack_from('<H',data,14)==struct.unpack_from('<H',old_data,14)
    at,n=rt.attr_value(rec,0x30);key=rec[at:at+n]
    assert struct.unpack_from('<QQ',key,40)==sizes
    par=struct.unpack_from('<Q',key,0)[0]&((1<<48)-1);seq=struct.unpack_from('<H',rec,16)[0]
    a.key_in_parent(new.record(par),num,seq,key)
    assert vm.run('ntfscat',img,'/'+TARGET,capture_output=True).stdout==logical
    vm.run('ntfsfix','-n',img)
    print('Independent',variant,'proof: inode/attribute instance retained, exact content and old/new physical data, bitmap ownership and duplicate FN/I30 correct.')

def oracle(seed,failed,base,hdr,slot=None):
    state,kind,num,seq,par,pseq,entries,old,new=hdr
    assert kind==13 and len(entries)==5 and state in (1,2)
    raw=failed.read_bytes()
    if slot is None:slot=jt.latest(failed,base)[2]
    assert struct.unpack_from('<QQI',raw,base+slot*B+108)==(0,0,0)
    vol=a.RawVolume(seed);lcn,size=grow.file_info(vol,num);assert size==708
    target=vol.location(num);parent=vol.location(par);dirty=vol.location(3);bit=vol.bit_location(lcn);rs=vol.rs
    plan=[dirty//B*B,target//B*B,parent//B*B,bit//B*B,lcn*B]
    assert [x[0] for x in entries]==plan and len(set(plan))==5
    for where,pic in zip(plan,old):assert vol.raw[where:where+B]==pic
    assert new[4]==old[4]==raw[lcn*B:(lcn+1)*B]
    expected=bytearray(old[3]);assert expected[bit%B]&(1<<(lcn%8))
    expected[bit%B]&=~(1<<(lcn%8));assert new[3]==expected
    oldrec=rt.decoded(old[1],target%B,rs);rec=rt.decoded(new[1],target%B,rs)
    assert struct.unpack_from('<HH',rec,16)==(seq,1)
    _,old_a=a.get_attr(oldrec,0x80);_,new_a=a.get_attr(rec,0x80)
    assert new_a[8]==0 and new_a[9]==0 and struct.unpack_from('<H',new_a,12)[0]==0
    assert struct.unpack_from('<I',new_a,16)[0]==0
    assert struct.unpack_from('<H',new_a,14)==struct.unpack_from('<H',old_a,14)
    assert alloc_run(old_a)==[(0,lcn,1)]
    at,n=rt.attr_value(rec,0x30);key=rec[at:at+n];assert struct.unpack_from('<QQ',key,40)==(0,0)
    assert struct.unpack_from('<Q',key,0)[0]==(par|(pseq<<48))
    si_at,_=rt.attr_value(rec,0x10);assert rec[si_at+8:si_at+24]==key[16:32]
    a.key_in_parent(rt.decoded(new[2],parent%B,rs),num,seq,key)
    for i,where in [(1,target),(2,parent)]:
        off=where%B;assert new[i][:off]==old[i][:off] and new[i][off+rs:]==old[i][off+rs:]
    expected_dirty=bytearray(old[0]);rt.dirty(expected_dirty,dirty%B,rs);assert expected_dirty==new[0]
    print('Independent oracle: old one-cluster exact owner, immutable witness unchanged, empty resident attribute, one cleared allocation bit, exact FN/I30/SI/dirty and neighboring records.')
    return plan

def alloc_run(attr):
    return a.runlist(attr)

def corrupt_payload(root,pending,jbase,index,data_offset):
    _,img=jt.new_guest_dir(root,'corrupt-checksum-valid-slot-'+str(index),pending)
    _,state,slot=jt.latest(img,jbase);assert state==1
    raw=img.read_bytes();hdr=bytearray(raw[jbase+slot*B:jbase+(slot+1)*B])
    count=struct.unpack_from('<I',hdr,68)[0];assert count==5
    at=jbase+(2+count+index)*B;data=bytearray(raw[at:at+B]);data[data_offset]^=0x40
    struct.pack_into('<I',hdr,128+index*16+12,jt.crc32c(data));struct.pack_into('<I',hdr,B-4,jt.crc32c(hdr[:-4]))
    a.write_patch(img,at,data);a.write_patch(img,jbase+slot*B,hdr)
    before=vm.sha(img);guest('recovery-refuse',img);assert vm.sha(img)==before
    print('Dishonest CRC-valid NEW payload index',index,'refused byte-identically.')

def corrupt_owners(root,seed):
    vol=a.RawVolume(seed);num=rt.inode(seed,TARGET);lcn,_=grow.file_info(vol,num)
    _,img=jt.new_guest_dir(root,'clear-existing-owner-bit',seed);at=vol.bit_location(lcn)
    a.write_patch(img,at,bytes([vol.raw[at]&~(1<<(lcn%8))]))
    before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
    print('Deallocation with false clear bit refused byte-identically.')
    _,img=jt.new_guest_dir(root,'cross-linked-existing-owner',seed)
    other=rt.inode(img,'occupied.bin');r=vol.record(other);off,attr=a.get_attr(r,0x80)
    a.replace_raw_runlist(img,vol.location(other),r,off,attr,a.encode_runs([(0,lcn,1)]))
    bad=a.RawVolume(img);owners=[r for r in bad.owners() if r[3]<=lcn<r[3]+r[4]]
    assert {r[0] for r in owners}=={num,other}
    before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
    print('Cross-linked data cluster deallocation refused byte-identically.')
    for label,record in [('dirty',3),('target',num),('parent',rt.inode(seed,'sandbox'))]:
        img=own.bad_claim(root,'mft-claim-'+label,seed,seed,record)
        before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
        print('Deallocation MFT cluster alias',label,'refused byte-identically.')

def fault_suite(root,seed,jbase):
    baseline=jt.normalized(seed,jbase)
    # 10 payload write ordinals; PREPARED11; dirty12; target13; parent14;
    # bitmap15; COMMITTED16; dirty-clear17; CLEAN18. No witness write.
    d,failed=jt.new_guest_dir(root,'prepared-failure',seed)
    guest('fail',failed,ct.ordinal_conf(d/'fault.conf',11),cut=True)
    assert jt.latest(failed,jbase)[1]==0 and jt.normalized(failed,jbase)==baseline
    _,recovered=jt.new_guest_dir(root,'prepared-recover',failed);guest('recover-old',recovered)
    assert jt.latest(recovered,jbase)[1]==0 and jt.normalized(recovered,jbase)==baseline
    print('Prepared publication failure leaves original image intact.')
    for label,ordinal,state,applied,committed in [
        ('dirty',12,1,0,False),('target',13,1,1,False),('parent',14,1,2,False),
        ('bitmap',15,1,3,False),('commit',16,1,4,False),
        ('dirty-clear',17,2,4,True),('clean-header',18,2,4,True)]:
        d,failed=jt.new_guest_dir(root,label+'-failure',seed)
        guest('fail',failed,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
        hdr=ct.header(failed,jbase);assert hdr[0]==state,(label,hdr[0])
        plan=oracle(seed,failed,jbase,hdr);old,new=hdr[-2:]
        pending=baseline.copy()
        for i in range(applied):pending[plan[i]:plan[i]+B]=new[i]
        if label=='clean-header':pending[plan[0]:plan[0]+B]=old[0]
        assert jt.normalized(failed,jbase)==pending,(label,'actual write prefix')
        expected_new=baseline.copy()
        for i in range(1,4):expected_new[plan[i]:plan[i]+B]=new[i]
        src=failed
        if label=='dirty':dirty_failure=failed
        if label=='commit':
            commit_failure=failed;commit_plan=plan
            d,interrupted=jt.new_guest_dir(root,'rollback-target-failure',failed)
            guest('recovery-fail',interrupted,rt.config(d/'fault.conf',plan[1]//512),cut=True)
            assert jt.latest(interrupted,jbase)[1]==1
            pending[plan[3]:plan[3]+B]=old[3]
            assert jt.normalized(interrupted,jbase)==pending
            src=interrupted
        _,recovered=jt.new_guest_dir(root,label+'-recover',src)
        guest('recover-empty' if committed else 'recover-old',recovered)
        assert jt.latest(recovered,jbase)[1]==0
        assert jt.normalized(recovered,jbase)==(expected_new if committed else baseline),(label,'whole-volume recovery')
        print('Exact whole-volume '+('finalization' if committed else 'rollback')+' after '+label+' interruption.')
    corrupt_payload(root,dirty_failure,jbase,4,100) # data witness changed
    corrupt_payload(root,dirty_failure,jbase,3,0) # unrelated bitmap bit changed
    _,bad=jt.new_guest_dir(root,'external-witness-byte-change',commit_failure)
    at=commit_plan[4]+100;raw=bad.read_bytes()
    a.write_patch(bad,at,bytes([raw[at]^0x80]))
    before=vm.sha(bad);guest('recovery-refuse',bad);assert vm.sha(bad)==before
    print('Live immutable cluster content changed pending recovery; refused byte-identically.')
    for label,record in [('dirty',3),('target',rt.inode(seed,TARGET)),('parent',rt.inode(seed,'sandbox'))]:
        bad=own.bad_claim(root,'pending-mft-claim-'+label,seed,commit_failure,record)
        before=vm.sha(bad);guest('recovery-refuse',bad);assert vm.sha(bad)==before
        print('Pending deallocation MFT cluster alias',label,'refused byte-identically.')
    corrupt_owners(root,seed)
    print('FREE_FAULT_SUITE=PASS including immutable witness, MFT/volume owner, interrupted recovery and CRC-valid dishonest-log refusal.')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--reuse-synthetic',action='store_true');parser.add_argument('--smoke-only',action='store_true');parser.add_argument('--keep',action='store_true');opts=parser.parse_args()
    if os.geteuid()==0:raise RuntimeError('Never host root')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9')
    vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    root=pathlib.Path(tempfile.mkdtemp(prefix='free-one-suite-',dir=vm.TMP));print('Private immutable deallocation suite',root,flush=True)
    passed=False
    try:
        if opts.reuse_synthetic:
            source=vm.IMAGES/'alloc-promoted.img'
            assert source.is_file() and not source.is_symlink()
            source_sha=vm.sha(source);_,seed=jt.new_guest_dir(root,'promoted',source)
            jbase=jt.mapping(seed,jt.JNAME)[0][1]
            assert vm.sha(source)==source_sha
        else:
            clean,jbase=a.prepare(root);_,seed=jt.new_guest_dir(root,'promoted',clean)
            a.guest('success',seed);a.native_bytes(seed,clean)
        before=vm.sha(seed)
        vol=a.RawVolume(seed);lcn,_=grow.file_info(vol,rt.inode(seed,TARGET))
        for mode in ('single','reallocate','success','witness'):
            d,success=jt.new_guest_dir(root,mode,seed)
            cfg=rt.config(d/'no-witness-write.conf',lcn*B//512) if mode=='witness' else None
            guest(mode,success,cfg);independent_success(seed,success,mode)
        assert vm.sha(seed)==before
        print('FREE_SMOKE=PASS (single free, same inode reallocation, O_TRUNC, native statfs + independent bytes, forbidden live witness write).')
        if not opts.smoke_only:fault_suite(root,seed,jbase)
        assert vm.sha(seed)==before
        passed=True
    finally:
        if passed and not opts.keep:shutil.rmtree(root)
        else:print('Preserved disposable fixture',root,flush=True)
if __name__=='__main__':main()
