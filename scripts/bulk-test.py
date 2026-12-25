#!/usr/bin/env python3
"""Actual bounded batched 1..4 -> 5..12 cluster growth, exact raw and native checks.
Private synthetic regular images only, no host devices/mounts/modules.
"""
import argparse, importlib.util, pathlib, os, shutil, struct, tempfile
import run as vm

def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'));m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
many=load('many-test');mapped=many.mapped;two=many.two;own=many.own;a=many.a;jt,rt,ct=a.jt,a.rt,a.ct
B=a.B;TARGET=a.TARGET;PAYLOAD=b'BULK-EXTEND-NEW!'
def guest(mode,img,old,new,cfg=None,cut=False):
    d=img.parent;arc=vm.initramfs(f'bulk-{mode}-{old}-{new}',d);log=d/f'{mode}-{old}-{new}.log'
    vm.qemu(arc,[img],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    assert ('JOURNAL_POWER_CUT_READY' if cut else 'BULK_GUEST=PASS') in log.read_text()
    if os.environ.get('RNTFS_BATCH_ALLOC_TEST')=='1' and not mode.startswith(('refuse','recovery-')):
        assert 'experimental_journal,experimental_batch_alloc' in log.read_text(), 'batch guest must log actual option'
    vm.persist(log,f'bulk-{mode}-{old}-{new}')
def original(n):
    if n==1:return a.actual_bytes(True)
    if n==2:return mapped.original(2)
    b,size=many.expected('forward' if n==3 else 'back');return b[:size]
def final_size(n):return (n-1)*B+333
def expected(old,new,mode):
    before=original(old);size=final_size(new);b=bytearray(new*B);b[:len(before)]=before
    if mode=='append':b[len(before):size]=bytes((i*13+7)%251+1 for i in range(size-len(before)))
    elif mode!='truncate':b[size-len(PAYLOAD):size]=PAYLOAD
    if mode=='overwrite':b[B-3:B+7]=b'OVERWRITE!'
    return bytes(b),size

def select(v,old,new):
    k=new-len(old);nxt=old[-1]+1;end=v.total-1
    if nxt>=16 and nxt+k<=end and nxt//32768==(nxt+k-1)//32768 and all(not v.bit(i) for i in range(nxt,nxt+k)):
        return list(range(nxt,nxt+k))
    run=[]
    for i in range(16,end):
        if v.bit(i):run=[];continue
        if run and i//32768!=run[0]//32768:run=[]
        run.append(i)
        if len(run)==k:return run
    raise AssertionError('No contiguous group')

def stale_seed(root,label,seed,old,new):
    _,img=jt.new_guest_dir(root,label,seed);v=a.RawVolume(seed);num=rt.inode(seed,TARGET);disks,_,_=mapped.mapping_info(v,num,old);cand=select(v,disks,new)
    for i,lcn in enumerate(cand):
        v.assert_free(lcn);a.write_patch(img,lcn*B,bytes((i*19+j)%251+1 for j in range(B)))
    print('Seeded nonzero old physical free cluster witnesses',cand);return img

def success(seed,img,old,new,mode):
    vol=a.RawVolume(seed);out=a.RawVolume(img);num=rt.inode(seed,TARGET);assert rt.inode(img,TARGET)==num
    disks,sz,_=mapped.mapping_info(vol,num,old);assert sz==len(original(old));cand=select(vol,disks,new);expected_disks=disks+cand
    actual,size,runs=mapped.mapping_info(out,num,new);data,sz=expected(old,new,mode);assert actual==expected_disks and size==sz and runs==many.canonical(actual)
    assert [i for i in range(vol.total) if vol.bit(i)!=out.bit(i)]==cand
    for i,lcn in enumerate(actual):assert out.raw[lcn*B:(lcn+1)*B]==data[i*B:(i+1)*B]
    owners=list(out.owners())
    for lcn in cand:assert [(r[0],r[1],r[2]) for r in owners if r[3]<=lcn<r[3]+r[4]]==[(num,0x80,'')]
    _,before=a.get_attr(vol.record(num),0x80);_,after=a.get_attr(out.record(num),0x80);assert struct.unpack_from('<H',before,14)==struct.unpack_from('<H',after,14)
    at,kl=rt.attr_value(out.record(num),0x30);key=out.record(num)[at:at+kl];assert struct.unpack_from('<QQ',key,40)==(new*B,sz)
    par=struct.unpack_from('<Q',key,0)[0]&((1<<48)-1);seq=struct.unpack_from('<H',out.record(num),16)[0];a.key_in_parent(out.record(par),num,seq,key)
    assert vm.run('ntfscat',img,'/'+TARGET,capture_output=True).stdout==data[:sz];vm.run('ntfsfix','-n',img)
    print('Independent bulk success',old,'to',new,mode,'old physical prefix',disks,'added contiguous suffix',cand,'native bits/zero stale bytes and exact FN/I30.')

def oracle(seed,failed,jbase,hdr,old_n,new_n):
    state,kind,num,seq,par,pseq,items,old,new=hdr;assert kind==46 and len(items)==new_n+4 and state in (1,2)
    raw=failed.read_bytes();slot=jt.latest(failed,jbase)[2];sz=final_size(new_n)
    assert struct.unpack_from('<QQI',raw,jbase+slot*B+108)==(sz,sz-len(PAYLOAD),len(PAYLOAD))
    v=a.RawVolume(seed);disks,size,_=mapped.mapping_info(v,num,old_n);assert size==len(original(old_n));cand=select(v,disks,new_n);all_disks=disks+cand
    target=v.location(num);parent=v.location(par);dirty=v.location(3);bits=[v.bit_location(x) for x in cand];bitmap=bits[0]//B*B
    plan=[dirty//B*B]+[x*B for x in all_disks]+[bitmap,target//B*B,parent//B*B];bi,ti,pi=new_n+1,new_n+2,new_n+3
    assert [x[0] for x in items]==plan and len(set(plan))==new_n+4 and all(x//B*B==bitmap for x in bits)
    for d,pic in zip(plan,old):assert v.raw[d:d+B]==pic
    data,_=expected(old_n,new_n,'pwrite');assert b''.join(new[1:bi])==data
    for i in range(old_n+1,new_n+1):assert any(old[i]),'preseeded stale free data must be nonzero'
    bm=bytearray(old[bi]);
    for lcn,at in zip(cand,bits):assert not bm[at%B]&(1<<(lcn%8));bm[at%B]|=1<<(lcn%8)
    assert new[bi]==bm
    oldrec=rt.decoded(old[ti],target%B,v.rs);rec=rt.decoded(new[ti],target%B,v.rs)
    assert struct.unpack_from('<HH',rec,16)==(seq,1)
    _,oa=a.get_attr(oldrec,0x80);_,na=a.get_attr(rec,0x80);assert struct.unpack_from('<QQQ',na,40)==(new_n*B,sz,sz)
    assert a.runlist(na)==many.canonical(all_disks) and struct.unpack_from('<H',oa,14)==struct.unpack_from('<H',na,14)
    at,kl=rt.attr_value(rec,0x30);key=rec[at:at+kl];assert struct.unpack_from('<QQ',key,40)==(new_n*B,sz) and struct.unpack_from('<Q',key,0)[0]==par|(pseq<<48)
    si_at,_=rt.attr_value(rec,0x10);assert rec[si_at+8:si_at+24]==key[16:32]
    a.key_in_parent(rt.decoded(new[pi],parent%B,v.rs),num,seq,key)
    for i,where in [(ti,target),(pi,parent)]:off=where%B;assert new[i][:off]==old[i][:off] and new[i][off+v.rs:]==old[i][off+v.rs:]
    exp=bytearray(old[0]);rt.dirty(exp,dirty%B,v.rs);assert exp==new[0]
    print('Independent bulk oracle exact old allocation owners, full initialized bytes, contiguous multi-bit native bitmap update, signed mapping and metadata.')
    return plan

def alias(root,label,seed,base,lcn):
    _,img=jt.new_guest_dir(root,label,seed);v=a.RawVolume(base);num=rt.inode(base,'occupied.bin');r=v.record(num);off,attr=a.get_attr(r,0x80)
    a.replace_raw_runlist(img,v.location(num),r,off,attr,a.encode_runs([(0,lcn,1)]));return img

def refuse(root,seed,old,new):
    v=a.RawVolume(seed);num=rt.inode(seed,TARGET);disks,_,_=mapped.mapping_info(v,num,old);cand=select(v,disks,new)
    for label,lcn in [('old-data',disks[-1]),('new-first',cand[0]),('new-last',cand[-1]),('volume-bitmap',v.bit_location(cand[0])//B)]:
        img=alias(root,'alias-'+label,seed,seed,lcn);before=vm.sha(img);guest('refuse',img,old,new);assert vm.sha(img)==before
        print('Preflight',label,'owner alias refused SHA-identically.')
    _,img=jt.new_guest_dir(root,'false-old-bit',seed);at=v.bit_location(disks[0]);a.write_patch(img,at,bytes([v.raw[at]&~(1<<(disks[0]%8))]));before=vm.sha(img);guest('refuse',img,old,new);assert vm.sha(img)==before;print('False old data bit refused SHA-identically.')
    for name,record in [('dirty',3),('target',num),('parent',rt.inode(seed,'sandbox'))]:
        img=own.bad_claim(root,'mft-alias-'+name,seed,seed,record);before=vm.sha(img);guest('refuse',img,old,new);assert vm.sha(img)==before;print('Touched MFT alias',name,'refused SHA-identically.')

def corrupt(root,pending,jbase,old_n,new_n,i):
    _,img=jt.new_guest_dir(root,'dishonest-'+str(i),pending);raw=img.read_bytes();_,state,slot=jt.latest(img,jbase);assert state==1
    h=bytearray(raw[jbase+slot*B:jbase+(slot+1)*B]);count=struct.unpack_from('<I',h,68)[0];assert count==new_n+4
    at=jbase+(2+count+i)*B;data=bytearray(raw[at:at+B]);data[-1]^=0x40;struct.pack_into('<I',h,128+i*16+12,jt.crc32c(data));struct.pack_into('<I',h,B-4,jt.crc32c(h[:-4]))
    a.write_patch(img,at,data);a.write_patch(img,jbase+slot*B,h);before=vm.sha(img);guest('recovery-refuse',img,old_n,new_n);assert vm.sha(img)==before
    print('CRC-valid dishonest new block',i,'refused SHA-identically.')

def faults(root,seed,old_n,new_n,jbase,full):
    count=new_n+4;bl=jt.normalized(seed,jbase);order=list(range(count));commit=3*count+2;prefix=f'bulk{old_n}-{new_n}'
    if full:
        d,img=jt.new_guest_dir(root,prefix+'-prep-fail',seed);guest('fail',img,old_n,new_n,ct.ordinal_conf(d/'fault.conf',2*count+1),cut=True);assert jt.latest(img,jbase)[1]==0 and jt.normalized(img,jbase)==bl
        _,ok=jt.new_guest_dir(root,prefix+'-prep-recover',img);guest('recover-old',ok,old_n,new_n);assert jt.normalized(ok,jbase)==bl;print('PREPARED publication failure leaves original image intact.')
    # Full twelve-cluster case exercises every target write; other sizes
    # exercise both commit boundaries. All data writes are serial at this stage.
    cases=[('target-'+str(i),2*count+2+i,1,i,False) for i in order] if full else []
    cases += [('commit',commit,1,count,False),('dirty-clear',commit+1,2,count,True)]
    if full:cases += [('clean-header',commit+2,2,count,True)]
    for label,ordinal,state,applied,committed in cases:
        d,img=jt.new_guest_dir(root,prefix+'-'+label,seed);guest('fail',img,old_n,new_n,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True);hdr=ct.header(img,jbase);assert hdr[0]==state
        plan=oracle(seed,img,jbase,hdr,old_n,new_n);old,new=hdr[-2:];pending=bl.copy()
        for i in order[:applied]:pending[plan[i]:plan[i]+B]=new[i]
        if label=='clean-header':pending[plan[0]:plan[0]+B]=old[0]
        assert jt.normalized(img,jbase)==pending,(label,'actual write prefix');expect=bl.copy()
        if committed:
            for i in order[1:]:expect[plan[i]:plan[i]+B]=new[i]
        src=img
        if full and label=='target-0':dirty_failure=img
        if full and label=='commit':
            commit_failure=img;commit_plan=plan
            d,interrupted=jt.new_guest_dir(root,prefix+'-rollback-bitmap',img);guest('recovery-fail',interrupted,old_n,new_n,rt.config(d/'fault.conf',plan[new_n+1]//512),cut=True);assert jt.latest(interrupted,jbase)[1]==1
            for i in (new_n+2,new_n+3):pending[plan[i]:plan[i]+B]=old[i]
            assert jt.normalized(interrupted,jbase)==pending;src=interrupted
            _,torn=jt.new_guest_dir(root,prefix+'-torn',img)
            for i in order:a.write_patch(torn,plan[i],b''.join((old[i] if sec%2 else new[i])[sec*512:(sec+1)*512] for sec in range(8)))
            guest('recover-old',torn,old_n,new_n);assert jt.normalized(torn,jbase)==bl;print('Exact mixed-sector twelve-cluster old-overlay rollback.')
        _,ok=jt.new_guest_dir(root,prefix+'-'+label+'-recover',src);guest('recover-new' if committed else 'recover-old',ok,old_n,new_n)
        assert jt.latest(ok,jbase)[1]==0 and jt.normalized(ok,jbase)==expect;print('Exact',prefix,'whole-volume','finalization' if committed else 'rollback','after',label)
    if full:
        for i in (new_n,new_n+1):corrupt(root,dirty_failure,jbase,old_n,new_n,i)
        for i in (1,new_n,new_n+1,new_n+2):
            bad=alias(root,'pending-owner-'+str(i),commit_failure,seed,commit_plan[i]//B);before=vm.sha(bad);guest('recovery-refuse',bad,old_n,new_n);assert vm.sha(bad)==before;print('Pending owner alias',i,'refused SHA-identically.')
        refuse(root,seed,old_n,new_n)
    print('BULK_FAULT_SUITE=PASS',prefix)

def main():
    p=argparse.ArgumentParser();p.add_argument('--reuse-synthetic',action='store_true');p.add_argument('--smoke-only',action='store_true');p.add_argument('--keep',action='store_true');opts=p.parse_args()
    if os.geteuid()==0:raise RuntimeError('No host root')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    root=pathlib.Path(tempfile.mkdtemp(prefix='bulk-suite-',dir=vm.TMP));print('Private bulk suite',root,flush=True);passed=False
    try:
        if opts.reuse_synthetic:
            source=vm.IMAGES/'alloc-promoted.img';assert source.is_file() and not source.is_symlink();source_sha=vm.sha(source);_,seed1=jt.new_guest_dir(root,'seed1',source);jbase=jt.mapping(seed1,jt.JNAME)[0][1];assert vm.sha(source)==source_sha
        else:
            clean,jbase=a.prepare(root);_,seed1=jt.new_guest_dir(root,'seed1',clean);a.guest('success',seed1);a.native_bytes(seed1,clean)
        _,seed2=jt.new_guest_dir(root,'seed2',seed1);two.guest('success',seed2);two.success(seed1,seed2,'success')
        _,forward=jt.new_guest_dir(root,'forward-prep',seed2);many.guest('prep-forward',forward);_,seed3=jt.new_guest_dir(root,'seed3',forward);many.guest('forward',seed3);many.success(forward,seed3,2,'forward')
        _,back=jt.new_guest_dir(root,'back-prep',seed3);many.guest('prep-back',back);_,seed4=jt.new_guest_dir(root,'seed4',back);many.guest('back',seed4);many.success(back,seed4,3,'back')
        seeds={1:seed1,2:seed2,3:seed3,4:seed4};hashes={n:vm.sha(s) for n,s in seeds.items()}
        variants=[(1,5,'pwrite'),(2,8,'truncate'),(3,8,'append'),(4,12,'pwrite'),(1,12,'overwrite')];staged={}
        for old,new,mode in variants:
            seed=stale_seed(root,f'stale-{old}-{new}-{mode}',seeds[old],old,new);staged[(old,new,mode)]=seed
            _,img=jt.new_guest_dir(root,f'success-{old}-{new}-{mode}',seed);guest(mode,img,old,new);success(seed,img,old,new,mode)
        print('BULK_SMOKE=PASS actual bulk pwrite/truncate/append and ordinary post-growth overwrite.')
        if not opts.smoke_only:
            for old,new,mode in [(1,5,'pwrite'),(2,8,'truncate'),(3,8,'append'),(4,12,'pwrite')]:
                faults(root,staged[(old,new,mode)],old,new,jbase,old==4)
        assert all(vm.sha(s)==hashes[n] for n,s in seeds.items());passed=True
    finally:
        if passed and not opts.keep:shutil.rmtree(root)
        else:print('Preserved disposable fixture',root,flush=True)
if __name__=='__main__':main()
