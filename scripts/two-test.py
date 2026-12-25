#!/usr/bin/env python3
"""1->2 allocation: independent raw actual QEMU mapping + recovery oracle.
Only private regular image clones, no host device/module/mount use.
"""
import argparse, importlib.util, pathlib, os, shutil, struct, tempfile
import run as vm

def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod

own=load('ownership-test');grow=own.grow;a=grow.alloc;jt,rt,ct=a.jt,a.rt,a.ct
B=a.B;TARGET=a.TARGET;SECOND=a.TRUNC;THIRD='sandbox/third.txt';PAYLOAD=b'CROSS-BOUNDARY!';OFFSET=4090;SIZE=OFFSET+len(PAYLOAD)

def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('two-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    if cut:assert 'JOURNAL_POWER_CUT_READY' in log.read_text()
    else:assert 'TWO_GUEST=PASS' in log.read_text()
    vm.persist(log,'two-'+variant)

def choose(vol,first):
    adjacent=first+1
    return adjacent if adjacent<vol.total-1 and not vol.bit(adjacent) else vol.first_free()

def expected_map(first,second):
    return [(0,first,2)] if second==first+1 else [(0,first,1),(1,second,1)]

def exact_old(seed,target=TARGET):
    if target==TARGET:return a.actual_bytes(True)
    b=bytearray(B);b[:4]=b'KEEP';b[4090:4094]=b'LAST';return bytes(b)

def success_bytes(mode):
    old=exact_old(None,SECOND if mode=='back' else TARGET)
    b=bytearray(2*B);b[:len(old)]=old
    if mode=='adjacent':
        size=8192;b[8188:8192]=b'END!'
    elif mode=='back':
        size=B+len(PAYLOAD);b[B:size]=PAYLOAD
    else:
        size=SIZE;b[OFFSET:SIZE]=PAYLOAD
    b[4093:4100]=b'SPAN123'
    return bytes(b),size

def success(seed,img,variant):
    old=a.RawVolume(seed);new=a.RawVolume(img)
    name=SECOND if variant=='back' else TARGET
    num=rt.inode(img,name);assert num==rt.inode(seed,name)
    first,old_size=grow.file_info(old,num);candidate=choose(old,first);old.assert_free(candidate)
    if variant=='adjacent':assert candidate==first+1
    elif variant=='back':assert candidate<first
    else:assert candidate>first+1
    rec=new.record(num);_,attr=a.get_attr(rec,0x80)
    expected,size=success_bytes(variant)
    assert struct.unpack_from('<QQQ',attr,40)==(2*B,size,size)
    assert a.runlist(attr)==expected_map(first,candidate)
    _,old_attr=a.get_attr(old.record(num),0x80)
    assert struct.unpack_from('<H',attr,14)==struct.unpack_from('<H',old_attr,14)
    for logical,lcn in enumerate((first,candidate)):
        assert new.bit(lcn)
        owners=[r for r in new.owners() if r[3]<=lcn<r[3]+r[4]]
        assert len(owners)==1 and owners[0][:3]==(num,0x80,'')
        assert new.raw[lcn*B:(lcn+1)*B]==expected[logical*B:(logical+1)*B]
    assert [n for n in range(old.total) if old.bit(n)!=new.bit(n)]==[candidate]
    at,n=rt.attr_value(rec,0x30);key=rec[at:at+n];assert struct.unpack_from('<QQ',key,40)==(2*B,size)
    par=struct.unpack_from('<Q',key,0)[0]&((1<<48)-1);seq=struct.unpack_from('<H',rec,16)[0]
    a.key_in_parent(new.record(par),num,seq,key)
    assert vm.run('ntfscat',img,'/'+name,capture_output=True).stdout==expected[:size]
    vm.run('ntfsfix','-n',img)
    print('Independent',variant,'exact two-cluster allocation: LCNs',first,candidate,'mapping',a.runlist(attr),'single new bitmap bit, every physical/logical/slack byte, FN/I30 correct.')

def oracle(seed,failed,base,hdr,mode="forward",slot=None):
    state,kind,num,seq,par,pseq,entries,old,new=hdr
    assert kind==19 and len(entries)==6 and state in (1,2)
    raw=failed.read_bytes();slot=jt.latest(failed,base)[2] if slot is None else slot
    args=(B+len(PAYLOAD),B,len(PAYLOAD)) if mode=='back' else (8192,0,0) if mode=='adj' else (SIZE,OFFSET,len(PAYLOAD))
    size,off,length=args
    assert struct.unpack_from('<QQI',raw,base+slot*B+108)==args
    vol=a.RawVolume(seed);first,olds=grow.file_info(vol,num);assert olds==(B if mode=='back' else 708)
    candidate=choose(vol,first);vol.assert_free(candidate)
    if mode=='back':assert candidate<first
    elif mode=='adj':assert candidate==first+1
    else:assert candidate>first+1
    target=vol.location(num);parent=vol.location(par);dirty=vol.location(3);bit=vol.bit_location(candidate);rs=vol.rs
    plan=[dirty//B*B,first*B,candidate*B,bit//B*B,target//B*B,parent//B*B]
    assert [x[0] for x in entries]==plan and len(set(plan))==6
    for where,pic in zip(plan,old):assert vol.raw[where:where+B]==pic
    expected=bytearray(2*B);expected[:olds]=old[1][:olds]
    if length:expected[off:off+length]=PAYLOAD
    assert new[1]+new[2]==expected
    if mode=='forward':assert old[2]==bytes((i%251)+1 for i in range(B))
    expected_bitmap=bytearray(old[3]);assert expected_bitmap[bit%B]&(1<<(candidate%8))==0
    expected_bitmap[bit%B]|=1<<(candidate%8);assert new[3]==expected_bitmap
    oldrec=rt.decoded(old[4],target%B,rs);rec=rt.decoded(new[4],target%B,rs)
    assert struct.unpack_from('<HH',rec,16)==(seq,1)
    _,old_attr=a.get_attr(oldrec,0x80);_,attr=a.get_attr(rec,0x80)
    assert a.runlist(old_attr)==[(0,first,1)] and a.runlist(attr)==expected_map(first,candidate)
    assert struct.unpack_from('<QQQ',attr,40)==(2*B,size,size)
    assert struct.unpack_from('<H',attr,14)==struct.unpack_from('<H',old_attr,14)
    at,n=rt.attr_value(rec,0x30);key=rec[at:at+n]
    assert struct.unpack_from('<QQ',key,40)==(2*B,size)
    assert struct.unpack_from('<Q',key,0)[0]==(par|(pseq<<48))
    si_at,_=rt.attr_value(rec,0x10);assert rec[si_at+8:si_at+24]==key[16:32]
    a.key_in_parent(rt.decoded(new[5],parent%B,rs),num,seq,key)
    for i,where in [(4,target),(5,parent)]:
        off=where%B;assert new[i][:off]==old[i][:off] and new[i][off+rs:]==old[i][off+rs:]
    expected_dirty=bytearray(old[0]);rt.dirty(expected_dirty,dirty%B,rs);assert expected_dirty==new[0]
    print('Independent oracle',mode,': old exact single owner + new free cluster, both complete initialized data/slack, one bitmap bit, exact mapping and duplicate FN/I30/SI/dirty.')
    return plan

def corrupt_log(root,pending,jbase,kind):
    _,img=jt.new_guest_dir(root,'crc-valid-'+kind,pending)
    _,state,slot=jt.latest(img,jbase);assert state==1
    raw=img.read_bytes();hdr=bytearray(raw[jbase+slot*B:jbase+(slot+1)*B]);count=struct.unpack_from('<I',hdr,68)[0];assert count==6
    if kind=='slack':
        index=2;at=jbase+(2+count+index)*B;data=bytearray(raw[at:at+B]);assert data[-1]==0;data[-1]=0xAA
    else:
        index=4;at=jbase+(2+count+index)*B;data=bytearray(raw[at:at+B])
        num=struct.unpack_from('<Q',hdr,72)[0];target_disk=struct.unpack_from('<Q',hdr,128+index*16)[0]
        record_offset=num*1024%4096
        rec=rt.decoded(data,record_offset,1024);off,attr=a.get_attr(rec,0x80)
        ro=struct.unpack_from('<H',attr,32)[0];first=attr[ro];pair2=ro+1+(first&15)+(first>>4)
        second=attr[pair2];assert (second>>4)>=1 and (second&15)==1
        rec[off+pair2+2]^=1
        data[record_offset:record_offset+1024]=rt.seal(rec)
    struct.pack_into('<I',hdr,128+index*16+12,jt.crc32c(data));struct.pack_into('<I',hdr,B-4,jt.crc32c(hdr[:-4]))
    a.write_patch(img,at,data);a.write_patch(img,jbase+slot*B,hdr)
    before=vm.sha(img);guest('recovery-refuse',img);assert vm.sha(img)==before
    print('Checksum-valid dishonest',kind,'log refused byte-identically.')

def owners(root,seed):
    vol=a.RawVolume(seed);num=rt.inode(seed,TARGET);first,_=grow.file_info(vol,num)
    for label,lcn in [('old',first),('occupied-adjacent',first+1)]:
        assert vol.bit(lcn)
        _,img=jt.new_guest_dir(root,'clear-'+label+'-bit',seed)
        at=vol.bit_location(lcn);a.write_patch(img,at,bytes([vol.raw[at]&~(1<<(lcn%8))]))
        before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
        print('False clear bit on',label,'cluster refused byte-identically.')
    candidate=choose(vol,first);vol.assert_free(candidate)
    _,img=jt.new_guest_dir(root,'clear-candidate-mapped',seed)
    other=rt.inode(seed,'occupied.bin');r=vol.record(other);off,attr=a.get_attr(r,0x80)
    a.replace_raw_runlist(img,vol.location(other),r,off,attr,a.encode_runs([(0,candidate,1)]))
    before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
    print('Selected clear free candidate with active physical owner refused byte-identically.')
    _,img=jt.new_guest_dir(root,'old-crosslink',seed)
    r=vol.record(other);off,attr=a.get_attr(r,0x80);a.replace_raw_runlist(img,vol.location(other),r,off,attr,a.encode_runs([(0,first,1)]))
    before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
    print('Cross-linked existing first data cluster refused byte-identically.')
    for label,record in [('dirty',3),('target',num),('parent',rt.inode(seed,'sandbox'))]:
        img=own.bad_claim(root,'mft-claim-'+label,seed,seed,record);before=vm.sha(img)
        guest('refuse',img);assert vm.sha(img)==before
        print('Touched MFT alias',label,'refused byte-identically.')

def fault_suite(root,seed,jbase):
    baseline=jt.normalized(seed,jbase)
    # 12 old/new payload writes, prepared13, dirty14, olddata15,
    # newdata16, bitmap17, target18, parent19, commit20, dirty-clear21,CLEAN22.
    d,failed=jt.new_guest_dir(root,'prepared-failure',seed)
    guest('fail',failed,ct.ordinal_conf(d/'fault.conf',13),cut=True)
    assert jt.latest(failed,jbase)[1]==0 and jt.normalized(failed,jbase)==baseline
    _,recovered=jt.new_guest_dir(root,'prepared-recover',failed);guest('recover-old',recovered)
    assert jt.latest(recovered,jbase)[1]==0 and jt.normalized(recovered,jbase)==baseline
    print('Prepared publication failure leaves original image intact.')
    for label,ordinal,state,applied,committed in [
        ('dirty',14,1,0,False),('old-data',15,1,1,False),('new-data',16,1,2,False),
        ('bitmap',17,1,3,False),('target',18,1,4,False),('parent',19,1,5,False),
        ('commit',20,1,6,False),('dirty-clear',21,2,6,True),('clean-header',22,2,6,True)]:
        d,failed=jt.new_guest_dir(root,label+'-failure',seed)
        guest('fail',failed,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
        hdr=ct.header(failed,jbase);assert hdr[0]==state,(label,hdr[0])
        plan=oracle(seed,failed,jbase,hdr);old,new=hdr[-2:]
        pending=baseline.copy()
        for i in range(applied):pending[plan[i]:plan[i]+B]=new[i]
        if label=='clean-header':pending[plan[0]:plan[0]+B]=old[0]
        assert jt.normalized(failed,jbase)==pending,(label,'actual write prefix')
        expected_new=baseline.copy()
        for i in range(1,6):expected_new[plan[i]:plan[i]+B]=new[i]
        src=failed
        if label=='dirty':dirty_failure=failed
        if label=='commit':
            commit_failure=failed;commit_plan=plan
            d,interrupted=jt.new_guest_dir(root,'rollback-parent-failure',failed)
            guest('recovery-fail',interrupted,rt.config(d/'fault.conf',plan[5]//512),cut=True)
            assert jt.latest(interrupted,jbase)[1]==1
            pending[plan[4]:plan[4]+B]=old[4]
            assert jt.normalized(interrupted,jbase)==pending
            src=interrupted
        _,recovered=jt.new_guest_dir(root,label+'-recover',src)
        guest('recover-new' if committed else 'recover-old',recovered)
        assert jt.latest(recovered,jbase)[1]==0
        assert jt.normalized(recovered,jbase)==(expected_new if committed else baseline),(label,'whole-volume recovery')
        print('Exact whole-volume '+('finalization' if committed else 'rollback')+' after '+label+' interruption.')
    corrupt_log(root,dirty_failure,jbase,'slack')
    corrupt_log(root,dirty_failure,jbase,'signed-map')
    vol=a.RawVolume(seed)
    other=rt.inode(seed,'occupied.bin');target=rt.inode(seed,TARGET)
    for label,disk in [('old-owner',commit_plan[1]),('new-owner',commit_plan[2])]:
        _,bad=jt.new_guest_dir(root,'pending-'+label,commit_failure)
        r=vol.record(other);off,attr=a.get_attr(r,0x80)
        a.replace_raw_runlist(bad,vol.location(other),r,off,attr,a.encode_runs([(0,disk//B,1)]))
        before=vm.sha(bad);guest('recovery-refuse',bad);assert vm.sha(bad)==before
        print('Pending old-overlay changed',label,'refused byte-identically.')
    owners(root,seed)
    print('TWO_FAULT_SUITE=PASS including noncontiguous allocation recovery and owner/log corruptions.')

def boundary_replay(root,seed,jbase,mode):
    baseline=jt.normalized(seed,jbase)
    for label,ordinal,committed in [('commit',20,False),('dirty-clear',21,True)]:
        d,failed=jt.new_guest_dir(root,mode+'-'+label+'-failure',seed)
        guest(mode+'-fail',failed,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
        hdr=ct.header(failed,jbase);assert hdr[0]==(2 if committed else 1)
        plan=oracle(seed,failed,jbase,hdr,mode);old,new=hdr[-2:]
        pending=baseline.copy()
        for i in range(6):pending[plan[i]:plan[i]+B]=new[i]
        assert jt.normalized(failed,jbase)==pending
        expected=baseline.copy()
        if committed:
            for i in range(1,6):expected[plan[i]:plan[i]+B]=new[i]
        _,img=jt.new_guest_dir(root,mode+'-'+label+'-recover',failed)
        guest(mode+'-recover-'+('new' if committed else 'old'),img)
        assert jt.latest(img,jbase)[1]==0 and jt.normalized(img,jbase)==expected
        print('Exact',mode,'whole-volume', 'finalization' if committed else 'rollback', 'with stock native remount.')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--reuse-synthetic',action='store_true');parser.add_argument('--smoke-only',action='store_true');parser.add_argument('--keep',action='store_true');parser.add_argument('--boundary-only',action='store_true');opts=parser.parse_args()
    if os.geteuid()==0:raise RuntimeError('Never host root')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9')
    vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    root=pathlib.Path(tempfile.mkdtemp(prefix='two-suite-',dir=vm.TMP));print('Private 1->2 allocation suite',root,flush=True)
    passed=False
    try:
        if opts.reuse_synthetic:
            source=vm.IMAGES/'alloc-promoted.img';assert source.is_file() and not source.is_symlink()
            source_sha=vm.sha(source);_,seed=jt.new_guest_dir(root,'promoted',source)
            jbase=jt.mapping(seed,jt.JNAME)[0][1];assert vm.sha(source)==source_sha
        else:
            clean,jbase=a.prepare(root);_,seed=jt.new_guest_dir(root,'promoted',clean)
            a.guest('success',seed);a.native_bytes(seed,clean)
        vol=a.RawVolume(seed);num=rt.inode(seed,TARGET);first,_=grow.file_info(vol,num)
        new_lcn=choose(vol,first);vol.assert_free(new_lcn);assert new_lcn>first+1
        a.write_patch(seed,new_lcn*B,bytes((i%251)+1 for i in range(B)))
        before=vm.sha(seed)
        if not opts.boundary_only:
            _,img=jt.new_guest_dir(root,'forward-success',seed);guest('success',img);success(seed,img,'success')
        _,adj=jt.new_guest_dir(root,'adjacent-seed',seed);guest('prep-adjacent',adj)
        adjv=a.RawVolume(adj);adjv.assert_free(first+1)
        if not opts.boundary_only:
            _,img=jt.new_guest_dir(root,'adjacent-success',adj);guest('adjacent',img);success(adj,img,'adjacent')
        _,back=jt.new_guest_dir(root,'backward-seed',seed);guest('prep-back',back)
        bv=a.RawVolume(back);f,_=grow.file_info(bv,rt.inode(back,SECOND));assert choose(bv,f)<f
        if not opts.boundary_only:
            _,img=jt.new_guest_dir(root,'backward-success',back);guest('back',img);success(back,img,'back')
            assert vm.sha(seed)==before
            print('TWO_SMOKE=PASS (forward noncontiguous pwrite, adjacent ftruncate, backward O_APPEND, exact native free counts and layouts).')
        if not opts.smoke_only:
            if not opts.boundary_only:fault_suite(root,seed,jbase)
            boundary_replay(root,adj,jbase,'adj');boundary_replay(root,back,jbase,'back')
            print('TWO_BOUNDARY_REPLAY=PASS (ftruncate adjacent and O_APPEND negative delta before/after commit).')
        assert vm.sha(seed)==before
        passed=True
    finally:
        if passed and not opts.keep:shutil.rmtree(root)
        else:print('Preserved disposable fixture',root,flush=True)
if __name__=='__main__':main()
