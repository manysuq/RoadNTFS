#!/usr/bin/env python3
"""Actual 2..4 retained allocated cluster positive resize and raw recovery.
No host filesystem mounts/modules or real devices, private regular images.
"""
import argparse, importlib.util, pathlib, os, shutil, struct, tempfile
import run as vm

def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod

two=load('two-test');own=two.own;grow=two.grow;a=two.a;jt,rt,ct=a.jt,a.rt,a.ct
B=a.B;TARGET=a.TARGET

def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('mapped-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    if cut:assert 'JOURNAL_POWER_CUT_READY' in log.read_text()
    else:assert 'MAPPED_GUEST=PASS' in log.read_text()
    vm.persist(log,'mapped-'+variant)

def mapping_info(vol,num,n):
    rec=vol.record(num);_,attr=a.get_attr(rec,0x80)
    assert attr[8]==1 and attr[9]==0 and struct.unpack_from('<H',attr,12)[0]==0
    allocated,size,init=struct.unpack_from('<QQQ',attr,40);assert allocated==n*B and size==init and 0<size<=allocated
    runs=a.runlist(attr);disks=[]
    for logical,lcn,count in runs:
        assert logical==len(disks) and lcn is not None
        disks.extend(range(lcn,lcn+count))
    assert len(disks)==n and len(set(disks))==n
    for lcn in disks:
        assert vol.bit(lcn)
        owners=[r for r in vol.owners() if r[3]<=lcn<r[3]+r[4]]
        assert len(owners)==1 and owners[0][:3]==(num,0x80,'')
    return disks,size,runs

def original(n):
    if n==2:
        b,size=two.success_bytes('success');return b[:size]
    return bytes((i*17+9)%251+1 for i in range(n*B))

def successful(seed,img,n):
    old=a.RawVolume(seed);new=a.RawVolume(img)
    num=rt.inode(img,TARGET);assert num==rt.inode(seed,TARGET)
    disks,old_size,runs=mapping_info(old,num,n);actual,size,newruns=mapping_info(new,num,n)
    assert disks==actual and runs==newruns and old_size==len(original(n)) and size==n*B
    assert grow.bitmap_bytes(new)==grow.bitmap_bytes(old)
    expect=bytearray(n*B);floor=(n-1)*B+1;expect[:floor]=original(n)[:floor];expect[-6:]=b'PWRITE'
    for i,lcn in enumerate(disks):assert new.raw[lcn*B:(lcn+1)*B]==expect[i*B:(i+1)*B]
    assert vm.run('ntfscat',img,'/'+TARGET,capture_output=True).stdout==expect
    rec=new.record(num);at,l=rt.attr_value(rec,0x30);key=rec[at:at+l];assert struct.unpack_from('<QQ',key,40)==(n*B,n*B)
    par=struct.unpack_from('<Q',key,0)[0]&((1<<48)-1);seq=struct.unpack_from('<H',rec,16)[0]
    a.key_in_parent(new.record(par),num,seq,key)
    vm.run('ntfsfix','-n',img)
    print('Independent',n,'cluster retained exact original runlist',runs,', all initialized bytes and whole volume bitmap unchanged.')

def oracle(seed,failed,base,hdr,n,shrink,slot=None):
    state,kind,num,seq,par,pseq,entries,old,new=hdr
    assert kind==20 and len(entries)==n+3 and state in (1,2)
    raw=failed.read_bytes();slot=jt.latest(failed,base)[2] if slot is None else slot
    size,off,length=(((n-1)*B+1,0,0) if shrink else (7004,7000,4))
    assert struct.unpack_from('<QQI',raw,base+slot*B+108)==(size,off,length)
    vol=a.RawVolume(seed);disks,oldsize,runs=mapping_info(vol,num,n)
    target=vol.location(num);parent=vol.location(par);dirty=vol.location(3);rs=vol.rs
    plan=[dirty//B*B]+[x*B for x in disks]+[target//B*B,parent//B*B]
    assert [x[0] for x in entries]==plan and len(set(plan))==n+3
    for where,pic in zip(plan,old):assert vol.raw[where:where+B]==pic
    expected=bytearray(n*B)
    previous=b''.join(old[1:n+1]);expected[:min(oldsize,size)]=previous[:min(oldsize,size)]
    if not shrink:expected[off:off+length]=b'MORE'
    assert b''.join(new[1:n+1])==expected
    oldrec=rt.decoded(old[n+1],target%B,rs);rec=rt.decoded(new[n+1],target%B,rs)
    assert struct.unpack_from('<HH',rec,16)==(seq,1)
    _,old_attr=a.get_attr(oldrec,0x80);_,attr=a.get_attr(rec,0x80)
    assert a.runlist(attr)==a.runlist(old_attr)==runs
    assert struct.unpack_from('<QQQ',attr,40)==(n*B,size,size)
    assert struct.unpack_from('<H',attr,14)==struct.unpack_from('<H',old_attr,14)
    # Exact same allocation and mapping-pairs bytes, not just decoded runs.
    assert attr[:48]==old_attr[:48] and attr[64:]==old_attr[64:]
    at,l=rt.attr_value(rec,0x30);key=rec[at:at+l];assert struct.unpack_from('<QQ',key,40)==(n*B,size)
    assert struct.unpack_from('<Q',key,0)[0]==(par|(pseq<<48))
    si_at,_=rt.attr_value(rec,0x10);assert rec[si_at+8:si_at+24]==key[16:32]
    a.key_in_parent(rt.decoded(new[n+2],parent%B,rs),num,seq,key)
    for i,where in [(n+1,target),(n+2,parent)]:
        off=where%B;assert new[i][:off]==old[i][:off] and new[i][off+rs:]==old[i][off+rs:]
    expected_dirty=bytearray(old[0]);rt.dirty(expected_dirty,dirty%B,rs);assert expected_dirty==new[0]
    assert b''.join(raw[l*B:(l+count)*B] for _,l,count in vol.bits)==grow.bitmap_bytes(vol)
    print('Independent oracle',n,'retained clusters: same physical map, whole bitmap unchanged, exact initialized data/slack and metadata.')
    return plan

def corrupt_log(root,pending,jbase):
    _,img=jt.new_guest_dir(root,'valid-crc-dishonest-data',pending)
    _,state,slot=jt.latest(img,jbase);assert state==1
    raw=img.read_bytes();hdr=bytearray(raw[jbase+slot*B:jbase+(slot+1)*B]);count=struct.unpack_from('<I',hdr,68)[0];assert count==5
    i=2;at=jbase+(2+count+i)*B;data=bytearray(raw[at:at+B]);assert data[-1]==0;data[-1]=0xAA
    struct.pack_into('<I',hdr,128+i*16+12,jt.crc32c(data));struct.pack_into('<I',hdr,B-4,jt.crc32c(hdr[:-4]))
    a.write_patch(img,at,data);a.write_patch(img,jbase+slot*B,hdr)
    before=vm.sha(img);guest('recovery-refuse',img);assert vm.sha(img)==before
    print('Checksum-valid dishonest retained data slack refused byte-identically.')

def owners(root,seed):
    vol=a.RawVolume(seed);num=rt.inode(seed,TARGET);disks,_,_=mapping_info(vol,num,2);other=rt.inode(seed,'occupied.bin')
    for i,lcn in enumerate(disks):
        _,img=jt.new_guest_dir(root,'clear-bit-'+str(i),seed);at=vol.bit_location(lcn)
        a.write_patch(img,at,bytes([vol.raw[at]&~(1<<(lcn%8))]))
        before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
        _,img=jt.new_guest_dir(root,'crosslink-'+str(i),seed);r=vol.record(other);off,attr=a.get_attr(r,0x80)
        a.replace_raw_runlist(img,vol.location(other),r,off,attr,a.encode_runs([(0,lcn,1)]))
        before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
        print('Retained cluster',i,'false bit and owner alias both refused byte-identically.')
    for label,record in [('dirty',3),('target',num),('parent',rt.inode(seed,'sandbox'))]:
        img=own.bad_claim(root,'mft-claim-'+label,seed,seed,record);before=vm.sha(img)
        guest('refuse',img);assert vm.sha(img)==before
        print('Touched MFT alias',label,'refused byte-identically.')

def fault_suite(root,seed,jbase):
    n=2;baseline=jt.normalized(seed,jbase)
    # 10 payload writes, prepared11, dirty12, d0=13,d1=14,target15,parent16,commit17,dirty-clear18,clean19.
    d,failed=jt.new_guest_dir(root,'prepared-failure',seed);guest('fail',failed,ct.ordinal_conf(d/'fault.conf',11),cut=True)
    assert jt.latest(failed,jbase)[1]==0 and jt.normalized(failed,jbase)==baseline
    _,recovered=jt.new_guest_dir(root,'prepared-recover',failed);guest('recover-old',recovered)
    assert jt.latest(recovered,jbase)[1]==0 and jt.normalized(recovered,jbase)==baseline
    print('Prepared publication failure leaves original image intact.')
    for label,ordinal,state,applied,committed,shrink in [
        ('dirty',12,1,0,False,False),('first-data',13,1,1,False,False),('second-data',14,1,2,False,False),
        ('target',15,1,3,False,False),('parent',16,1,4,False,False),('commit',17,1,5,False,False),
        ('dirty-clear',18,2,5,True,False),('clean-header',19,2,5,True,False),
        ('shrink-commit',17,1,5,False,True),('shrink-dirty-clear',18,2,5,True,True)]:
        d,failed=jt.new_guest_dir(root,label+'-failure',seed)
        guest('shrink-fail' if shrink else 'fail',failed,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
        hdr=ct.header(failed,jbase);assert hdr[0]==state
        plan=oracle(seed,failed,jbase,hdr,n,shrink);old,new=hdr[-2:]
        pending=baseline.copy()
        for i in range(applied):pending[plan[i]:plan[i]+B]=new[i]
        if label=='clean-header':pending[plan[0]:plan[0]+B]=old[0]
        assert jt.normalized(failed,jbase)==pending,(label,'actual write prefix')
        expected=baseline.copy()
        if committed:
            for i in range(1,len(plan)):expected[plan[i]:plan[i]+B]=new[i]
        src=failed
        if label=='dirty':dirty_failure=failed
        if label=='commit':
            commit_failure=failed
            d,interrupted=jt.new_guest_dir(root,'rollback-parent-failure',failed)
            guest('recovery-fail',interrupted,rt.config(d/'fault.conf',plan[4]//512),cut=True)
            assert jt.latest(interrupted,jbase)[1]==1;pending[plan[3]:plan[3]+B]=old[3]
            assert jt.normalized(interrupted,jbase)==pending;src=interrupted
        _,img=jt.new_guest_dir(root,label+'-recover',src)
        guest(('recover-shrunk' if shrink else 'recover-new') if committed else 'recover-old',img)
        assert jt.latest(img,jbase)[1]==0 and jt.normalized(img,jbase)==expected
        print('Exact whole-volume', 'finalization' if committed else 'rollback','after',label,'interruption.')
    corrupt_log(root,dirty_failure,jbase)
    vol=a.RawVolume(seed);num=rt.inode(seed,TARGET);disks,_,_=mapping_info(vol,num,2);other=rt.inode(seed,'occupied.bin')
    _,bad=jt.new_guest_dir(root,'pending-second-run-crosslink',commit_failure)
    r=vol.record(other);off,attr=a.get_attr(r,0x80);a.replace_raw_runlist(bad,vol.location(other),r,off,attr,a.encode_runs([(0,disks[1],1)]))
    before=vm.sha(bad);guest('recovery-refuse',bad);assert vm.sha(bad)==before
    print('Pending second retained cluster owner alias refused byte-identically.')
    owners(root,seed)
    print('MAPPED_FAULT_SUITE=PASS all 2-cluster writes, shrink/recovery, owner and CRC-valid dishonest-log refusal.')

def larger_replay(root,seed,n,jbase):
    baseline=jt.normalized(seed,jbase);mode='three' if n==3 else 'four';count=n+3;commit=2*count+n+5
    for label,ordinal,committed in [('commit',commit,False),('dirty-clear',commit+1,True)]:
        d,failed=jt.new_guest_dir(root,mode+'-'+label+'-failure',seed);guest(mode+'-fail',failed,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
        hdr=ct.header(failed,jbase);assert hdr[0]==(2 if committed else 1)
        plan=oracle(seed,failed,jbase,hdr,n,True);old,new=hdr[-2:]
        pending=baseline.copy()
        for i in range(count):pending[plan[i]:plan[i]+B]=new[i]
        assert jt.normalized(failed,jbase)==pending
        expected=baseline.copy()
        if committed:
            for i in range(1,count):expected[plan[i]:plan[i]+B]=new[i]
        _,img=jt.new_guest_dir(root,mode+'-'+label+'-recover',failed);guest(mode+'-recover-'+('new' if committed else 'old'),img)
        assert jt.latest(img,jbase)[1]==0 and jt.normalized(img,jbase)==expected
        print('Exact',mode,'cluster whole-volume','finalization' if committed else 'rollback','with native remount.')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--reuse-synthetic',action='store_true');parser.add_argument('--smoke-only',action='store_true');parser.add_argument('--keep',action='store_true');opts=parser.parse_args()
    if os.geteuid()==0:raise RuntimeError('Never host root')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9')
    vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    root=pathlib.Path(tempfile.mkdtemp(prefix='mapped-suite-',dir=vm.TMP));print('Private 2..4 mapped suite',root,flush=True)
    passed=False
    try:
        if opts.reuse_synthetic:
            source=vm.IMAGES/'alloc-promoted.img';assert source.is_file() and not source.is_symlink()
            source_sha=vm.sha(source);_,promoted=jt.new_guest_dir(root,'promoted',source)
            jbase=jt.mapping(promoted,jt.JNAME)[0][1];assert vm.sha(source)==source_sha
        else:
            clean,jbase=a.prepare(root);_,promoted=jt.new_guest_dir(root,'promoted',clean);a.guest('success',promoted);a.native_bytes(promoted,clean)
        _,seed=jt.new_guest_dir(root,'two-cluster-seed',promoted);two.guest('success',seed);two.success(promoted,seed,'success')
        before=vm.sha(seed)
        _,img=jt.new_guest_dir(root,'two-retained',seed);guest('two',img);successful(seed,img,2)
        larger=[]
        for n in (3,4):
            _,src=jt.new_guest_dir(root,'native-prep'+str(n),seed);guest('prep'+str(n),src)
            vol=a.RawVolume(src);num=rt.inode(src,TARGET);_,size,runs=mapping_info(vol,num,n)
            assert size==n*B and vm.run('ntfscat',src,'/'+TARGET,capture_output=True).stdout==original(n)
            print('Independently native-prepared N=',n,'actual runs',runs)
            larger.append((n,src,vm.sha(src)))
            _,img=jt.new_guest_dir(root,'retained'+str(n),src);guest('three' if n==3 else 'four',img);successful(src,img,n)
        print('MAPPED_SMOKE=PASS (actual retained 2/3/4 clusters, within last allocated cluster shrink, zero gaps, concurrent appends, native unchanged bitmap/statfs).')
        if not opts.smoke_only:
            fault_suite(root,seed,jbase)
            for n,src,h in larger:larger_replay(root,src,n,jbase);assert vm.sha(src)==h
            print('MAPPED_LARGER_REPLAY=PASS (3/4 cluster shrink commit boundary).')
        assert vm.sha(seed)==before
        passed=True
    finally:
        if passed and not opts.keep:shutil.rmtree(root)
        else:print('Preserved disposable fixture',root,flush=True)
if __name__=='__main__':main()
