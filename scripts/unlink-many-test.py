#!/usr/bin/env python3
"""Atomic closed last-link deletion, 1..3 plain nonresident clusters.
Synthetic image clones only. Native stock inverse and independent raw oracle.
"""
import argparse, importlib.util, pathlib, os, shutil, struct, tempfile
import run as vm

def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod
release=load('release-test');many=release.many;mapped=many.mapped;two=many.two;own=many.own;a=many.a;jt,rt,ct=a.jt,a.rt,a.ct
B=a.B;TARGET=a.TARGET

def guest(variant,disk,n,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('unlink-many-'+variant+'-'+str(n),d);log=d/(variant+'-'+str(n)+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    if cut:assert 'JOURNAL_POWER_CUT_READY' in log.read_text()
    else:assert 'UNLINK_MANY_GUEST=PASS' in log.read_text()
    vm.persist(log,'unlink-many-'+variant+'-'+str(n))

def original(n):
    if n==1:return a.actual_bytes(True)
    if n==2:return mapped.original(2)
    content,sz=many.expected('forward');return content[:sz]

def keys(rec):
    _,a0=a.get_attr(rec,0x90,'$I30');sz,vo=struct.unpack_from('<IH',a0,16);h=a0[vo+16:vo+sz]
    pos,used,allocated=struct.unpack_from('<III',h);assert used<=allocated
    out=[]
    while pos<used:
        ref,l,kl,flags=struct.unpack_from('<QHHH',h,pos);assert l>=16 and pos+l<=used
        if flags==2:assert pos+l==used;return out
        assert flags==0;out.append((ref,bytes(h[pos+16:pos+16+kl])));pos+=l
    raise AssertionError('missing I30 terminator')

def next_seq(seq):
    s=(seq+1)&0xffff;return 1 if s in (0,0xffff) else s

def verify_records(before,after,num,par):
    seq=struct.unpack_from('<H',before,16)[0]
    assert struct.unpack_from('<HH',after,16)==(next_seq(seq),0)
    assert struct.unpack_from('<H',after,22)[0]==0
    assert list(a.attrs(before))==list(a.attrs(after)), 'inactive attribute bytes altered'
    at,sz=rt.attr_value(before,0x30);return num|(seq<<48),bytes(before[at:at+sz])

def result(seed,img,n,reuse=False):
    old=a.RawVolume(seed);new=a.RawVolume(img);num=rt.inode(seed,TARGET);par=rt.inode(seed,'sandbox')
    disks,sz,_=mapped.mapping_info(old,num,n);assert sz==len(original(n))
    assert vm.run('ntfscat',seed,'/'+TARGET,capture_output=True).stdout==original(n)
    missing=__import__('subprocess').run(['ntfscat',str(img),'/'+TARGET],capture_output=True);assert missing.returncode!=0
    key=verify_records(old.record(num),new.record(num),num,par);before=keys(old.record(par));assert before.count(key)==1
    after=keys(new.record(par));expected=[k for k in before if k!=key]
    mftbit=a.stream_location(old.mftbits,num//8);assert old.raw[mftbit]&(1<<(num%8)) and not new.raw[mftbit]&(1<<(num%8))
    owners=list(new.owners());changed=[i for i in range(old.total) if old.bit(i)!=new.bit(i)]
    if reuse:
        nn=rt.inode(img,'sandbox/reused.txt');assert nn!=num
        newdisks,size,_=mapped.mapping_info(new,nn,1);assert size==703;reclaimed=newdisks[0]
        assert reclaimed in disks
        assert len(after)==len(expected)+1 and all(k in after for k in expected)
        assert vm.run('ntfscat',img,'/sandbox/reused.txt',capture_output=True).stdout==bytes(700)+b'NEW'
        assert changed==sorted(x for x in disks if x!=reclaimed)
    else:
        reclaimed=None;assert after==expected;assert changed==sorted(disks)
    for lcn in disks:
        if lcn==reclaimed:
            expect=bytearray(B);expect[700:703]=b'NEW';assert new.raw[lcn*B:(lcn+1)*B]==expect
            assert [(r[0],r[1],r[2]) for r in owners if r[3]<=lcn<r[3]+r[4]]==[(nn,0x80,'')]
        else:
            new.assert_free(lcn);assert new.raw[lcn*B:(lcn+1)*B]==old.raw[lcn*B:(lcn+1)*B]
    assert vm.run('ntfscat',img,'/'+a.TRUNC,capture_output=True).stdout==vm.run('ntfscat',seed,'/'+a.TRUNC,capture_output=True).stdout
    vm.run('ntfsfix','-n',img)
    print('Independent success',n,'old',disks,'exact MFT retirement, name removal, bitmap and immutable data, reused',reclaimed)

def oracle(seed,failed,base,hdr,n,slot=None):
    state,kind,num,seq,par,pseq,entries,old,new=hdr;assert kind==35 and len(entries)==n+5 and state in (1,2)
    raw=failed.read_bytes();slot=jt.latest(failed,base)[2] if slot is None else slot;assert struct.unpack_from('<QQI',raw,base+slot*B+108)==(0,0,0)
    vol=a.RawVolume(seed);disks,sz,_=mapped.mapping_info(vol,num,n);assert sz==len(original(n))
    target=vol.location(num);parent=vol.location(par);dirty=vol.location(3);rs=vol.rs
    mb=a.stream_location(vol.mftbits,num//8);bv=[vol.bit_location(x) for x in disks];vb=bv[0]//B*B
    assert all(x//B*B==vb for x in bv)
    plan=[dirty//B*B,parent//B*B,target//B*B,mb//B*B,vb]+[x*B for x in disks]
    assert [x[0] for x in entries]==plan and len(set(plan))==n+5
    for disk,picture in zip(plan,old):assert vol.raw[disk:disk+B]==picture
    assert new[5:]==old[5:]
    for i in range(5,len(plan)):assert raw[plan[i]:plan[i]+B]==old[i]
    oldrec=rt.decoded(old[2],target%B,rs);rec=rt.decoded(new[2],target%B,rs)
    key=verify_records(oldrec,rec,num,par);assert key[0]==num|(seq<<48)
    assert struct.unpack_from('<Q',key[1],0)[0]==par|(pseq<<48)
    op=rt.decoded(old[1],parent%B,rs);np=rt.decoded(new[1],parent%B,rs)
    prior=keys(op);assert prior.count(key)==1 and keys(np)==[k for k in prior if k!=key]
    expect=bytearray(old[3]);assert expect[mb%B]&(1<<(num%8));expect[mb%B]&=~(1<<(num%8));assert new[3]==expect
    expect=bytearray(old[4]);
    for lcn,at in zip(disks,bv):assert expect[at%B]&(1<<(lcn%8));expect[at%B]&=~(1<<(lcn%8))
    assert new[4]==expect
    for i,where in [(1,parent),(2,target)]:
        off=where%B;assert new[i][:off]==old[i][:off] and new[i][off+rs:]==old[i][off+rs:]
    expect=bytearray(old[0]);rt.dirty(expect,dirty%B,rs);assert expect==new[0]
    print('Independent oracle unlink',n,'all exact old witnesses, name removal, FILE retirement, native MFT and volume bits, dirty only.')
    return plan

def alias(root,name,seed,base,lcn):
    _,img=jt.new_guest_dir(root,name,seed);v=a.RawVolume(base);other=rt.inode(base,'occupied.bin');r=v.record(other);off,attr=a.get_attr(r,0x80)
    a.replace_raw_runlist(img,v.location(other),r,off,attr,a.encode_runs([(0,lcn,1)]));return img

def refuse(root,seed,n):
    v=a.RawVolume(seed);num=rt.inode(seed,TARGET);disks,_,_=mapped.mapping_info(v,num,n)
    mb=a.stream_location(v.mftbits,num//8);vb=v.bit_location(disks[-1])
    for name,lcn in [('old-data',disks[-1]),('mft-bitmap',mb//B),('volume-bitmap',vb//B)]:
        img=alias(root,'alias-'+name,seed,seed,lcn);before=vm.sha(img);guest('refuse',img,n);assert vm.sha(img)==before
        print('Preflight',name,'physical owner alias refused byte-identically.')
    for name,at,bit in [('mft-bit',mb,num),('volume-bit',vb,disks[-1])]:
        _,img=jt.new_guest_dir(root,'false-'+name,seed);a.write_patch(img,at,bytes([v.raw[at]&~(1<<(bit%8))]));before=vm.sha(img);guest('refuse',img,n);assert vm.sha(img)==before
        print('Preflight false used',name,'refused byte-identically.')
    for name,record in [('dirty',3),('target',num),('parent',rt.inode(seed,'sandbox'))]:
        img=own.bad_claim(root,'mft-alias-'+name,seed,seed,record);before=vm.sha(img);guest('refuse',img,n);assert vm.sha(img)==before
        print('Preflight touched MFT alias',name,'refused byte-identically.')

def dishonest(root,pending,jbase,n,i):
    _,img=jt.new_guest_dir(root,'dishonest-'+str(i),pending);raw=img.read_bytes();_,state,slot=jt.latest(img,jbase);assert state==1
    h=bytearray(raw[jbase+slot*B:jbase+(slot+1)*B]);count=struct.unpack_from('<I',h,68)[0];assert count==n+5
    at=jbase+(2+count+i)*B;data=bytearray(raw[at:at+B]);data[-1]^=0x40
    struct.pack_into('<I',h,128+i*16+12,jt.crc32c(data));struct.pack_into('<I',h,B-4,jt.crc32c(h[:-4]))
    a.write_patch(img,at,data);a.write_patch(img,jbase+slot*B,h);before=vm.sha(img);guest('recovery-refuse',img,n);assert vm.sha(img)==before
    print('CRC-valid dishonest new block',i,'refused byte-identically.')

def faults(root,seed,n,jbase,full):
    count=n+5;bl=jt.normalized(seed,jbase);order=list(range(5));commit=2*count+7;prefix='unlink'+str(n)
    if full:
        d,img=jt.new_guest_dir(root,prefix+'-prep-fail',seed);guest('fail',img,n,ct.ordinal_conf(d/'fault.conf',2*count+1),cut=True)
        assert jt.latest(img,jbase)[1]==0 and jt.normalized(img,jbase)==bl
        _,ok=jt.new_guest_dir(root,prefix+'-prep-recover',img);guest('recover-old',ok,n);assert jt.normalized(ok,jbase)==bl
        print('Prepared publication failure leaves original name and data intact.')
    cases=[('target-'+str(i),2*count+2+i,1,i,False) for i in order] if full else []
    cases += [('commit',commit,1,5,False),('dirty-clear',commit+1,2,5,True)]
    if full:cases += [('clean-header',commit+2,2,5,True)]
    for label,ordinal,state,applied,committed in cases:
        d,img=jt.new_guest_dir(root,prefix+'-'+label,seed);guest('fail',img,n,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
        hdr=ct.header(img,jbase);assert hdr[0]==state;plan=oracle(seed,img,jbase,hdr,n);old,new=hdr[-2:]
        pending=bl.copy()
        for i in order[:applied]:pending[plan[i]:plan[i]+B]=new[i]
        if label=='clean-header':pending[plan[0]:plan[0]+B]=old[0]
        assert jt.normalized(img,jbase)==pending,(prefix,label,'actual write prefix')
        expected=bl.copy()
        if committed:
            for i in order[1:]:expected[plan[i]:plan[i]+B]=new[i]
        src=img
        if full and label=='target-0':dirty_failure=img
        if full and label=='commit':
            commit_failure=img;commit_plan=plan
            d,interrupted=jt.new_guest_dir(root,prefix+'-rollback-target',img)
            guest('recovery-fail',interrupted,n,rt.config(d/'fault.conf',plan[2]//512),cut=True);assert jt.latest(interrupted,jbase)[1]==1
            for i in (4,3):pending[plan[i]:plan[i]+B]=old[i]
            assert jt.normalized(interrupted,jbase)==pending;src=interrupted
        _,ok=jt.new_guest_dir(root,prefix+'-'+label+'-recover',src);guest('recover-new' if committed else 'recover-old',ok,n)
        assert jt.latest(ok,jbase)[1]==0 and jt.normalized(ok,jbase)==expected
        print('Exact',prefix,'whole-volume','finalization' if committed else 'rollback','after',label)
    if full:
        for i in (3,4,5):dishonest(root,dirty_failure,jbase,n,i)
        _,bad=jt.new_guest_dir(root,'changed-live-witness',commit_failure);at=commit_plan[5]+123;raw=bad.read_bytes();a.write_patch(bad,at,bytes([raw[at]^0x40]));before=vm.sha(bad)
        guest('recovery-refuse',bad,n);assert vm.sha(bad)==before;print('Changed live witness refused byte-identically.')
        for i in (3,4,5):
            bad=alias(root,'pending-owner-alias-'+str(i),commit_failure,seed,commit_plan[i]//B);before=vm.sha(bad);guest('recovery-refuse',bad,n);assert vm.sha(bad)==before
            print('Pending owner alias',i,'refused byte-identically.')
        refuse(root,seed,n)
    print('UNLINK_FAULT_SUITE=PASS',prefix)

def main():
    p=argparse.ArgumentParser();p.add_argument('--reuse-synthetic',action='store_true');p.add_argument('--smoke-only',action='store_true');p.add_argument('--skip-wide',action='store_true');p.add_argument('--keep',action='store_true');opts=p.parse_args()
    if os.geteuid()==0:raise RuntimeError('No host root')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    root=pathlib.Path(tempfile.mkdtemp(prefix='unlink-many-',dir=vm.TMP));print('Private suite',root,flush=True);passed=False
    try:
        if opts.reuse_synthetic:
            source=vm.IMAGES/'alloc-promoted.img';assert source.is_file() and not source.is_symlink();source_sha=vm.sha(source)
            _,seed1=jt.new_guest_dir(root,'seed1',source);jbase=jt.mapping(seed1,jt.JNAME)[0][1];assert vm.sha(source)==source_sha
        else:
            clean,jbase=a.prepare(root);_,seed1=jt.new_guest_dir(root,'seed1',clean);a.guest('success',seed1);a.native_bytes(seed1,clean)
        _,seed2=jt.new_guest_dir(root,'seed2',seed1);two.guest('success',seed2);two.success(seed1,seed2,'success')
        _,forward=jt.new_guest_dir(root,'forward-prep',seed2);many.guest('prep-forward',forward)
        _,seed3=jt.new_guest_dir(root,'seed3',forward);many.guest('forward',seed3);many.success(forward,seed3,2,'forward')
        seeds={1:seed1,2:seed2,3:seed3};hashes={n:vm.sha(s) for n,s in seeds.items()}
        for n,seed in seeds.items():
            _,img=jt.new_guest_dir(root,'success-'+str(n),seed);guest('success',img,n);result(seed,img,n)
        _,img=jt.new_guest_dir(root,'reuse',seed3);guest('reuse',img,3);result(seed3,img,3,True)
        print('UNLINK_SMOKE=PASS actual closed unlink1/2/3, open EBUSY, same-mount data reuse, native remount.')
        if not opts.smoke_only:
            for n,seed in seeds.items():faults(root,seed,n,jbase,n==3)
            if not opts.skip_wide:
                release.prepare_large(root)
                seed=root/'large-three'/'volume.img';_,img=jt.new_guest_dir(root,'unlink-wide',seed);before=vm.sha(img);guest('refuse-wide',img,3);assert vm.sha(img)==before
                print('Valid multibitmap deletion refused EOPNOTSUPP, complete image and named data unchanged.')
        assert all(vm.sha(s)==hashes[n] for n,s in seeds.items());passed=True
    finally:
        if passed and not opts.keep:shutil.rmtree(root)
        else:print('Preserved disposable fixture',root,flush=True)
if __name__=='__main__':main()
