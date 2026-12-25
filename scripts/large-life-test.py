#!/usr/bin/env python3
"""Large 5..12-cluster lifecycle: native, exact raw and crash proofs.
All tests on private synthetic regular QEMU images only.
"""
import argparse, importlib.util, pathlib, os, shutil, struct, tempfile
import run as vm

def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'));m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
bulk=load('bulk-test');many=bulk.many;mapped=bulk.mapped;two=bulk.two;own=bulk.own;a=bulk.a;jt,rt,ct=a.jt,a.rt,a.ct
B=a.B;TARGET=a.TARGET

def guest(mode,img,prefix,n,keep,cfg=None,cut=False):
    d=img.parent;arc=vm.initramfs(f'large-life-{mode}-{prefix}-{n}-{keep}',d);log=d/f'{mode}-{prefix}-{n}-{keep}.log'
    vm.qemu(arc,[img],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    assert ('JOURNAL_POWER_CUT_READY' if cut else 'LARGE_GUEST=PASS') in log.read_text()
    if os.environ.get('RNTFS_BATCH_ALLOC_TEST')=='1' and not mode.startswith(('refuse','recovery-')):
        assert 'experimental_journal,experimental_batch_alloc' in log.read_text(), 'batch guest must log actual option'
    vm.persist(log,f'large-life-{mode}-{prefix}-{n}-{keep}')

def old_bytes(prefix,n):b,s=bulk.expected(prefix,n,'pwrite');return b[:s]
def size_for(n,keep,mode):
    if mode=='same':return (n-1)*B+233
    if mode=='tail':return (keep-1)*B+123
    if mode=='zero':return 0
    raise AssertionError('bad mode')
def final_data(prefix,n,keep,mode,append=None,regrow=False):
    before=old_bytes(prefix,n)
    if mode=='append':
        assert append is not None and len(append)==256
        tokens=[append[i:i+16] for i in range(0,len(append),16)];assert tokens.count(b'A'*16)==8 and tokens.count(b'B'*16)==8
        sz=len(before)+len(append);b=bytearray(n*B);b[:len(before)]=before;b[len(before):sz]=append;return bytes(b),sz,n
    if mode in ('zero-trunc','realloc'):mode='zero'
    size=size_for(n,keep,mode);k=(size+B-1)//B;b=bytearray(k*B);b[:size]=before[:size];return bytes(b),k*B if regrow and mode in ('same','tail') else size,k

def success(seed,img,prefix,n,keep,mode):
    old=a.RawVolume(seed);new=a.RawVolume(img);num=rt.inode(seed,TARGET);assert rt.inode(img,TARGET)==num
    disks,sz,_=mapped.mapping_info(old,num,n);assert sz==len(old_bytes(prefix,n))
    actual=vm.run('ntfscat',img,'/'+TARGET,capture_output=True).stdout
    app=actual[sz:] if mode=='append' else None;data,size,k=final_data(prefix,n,keep,mode,app,True);assert actual==data[:size]
    rec=new.record(num);_,attr=a.get_attr(rec,0x80);_,prev=a.get_attr(old.record(num),0x80);assert struct.unpack_from('<H',attr,14)==struct.unpack_from('<H',prev,14)
    if k:
        got,s,runs=mapped.mapping_info(new,num,k);assert got==disks[:k] and s==size and runs==many.canonical(got)
        if k==n:assert a.runlist(attr)==a.runlist(prev)
    else:assert attr[8]==0 and struct.unpack_from('<I',attr,16)[0]==0
    assert [i for i in range(old.total) if old.bit(i)!=new.bit(i)]==sorted(disks[k:]);reclaimed=None
    if mode=='realloc':reclaimed=min(old.first_free(),*disks)
    for i,lcn in enumerate(disks):
        if i<k:assert new.raw[lcn*B:(lcn+1)*B]==data[i*B:(i+1)*B]
        else:
            new.assert_free(lcn)
            if lcn==reclaimed:
                x=bytearray(B);x[700:703]=b'NEW';assert new.raw[lcn*B:(lcn+1)*B]==x
            else:assert new.raw[lcn*B:(lcn+1)*B]==old.raw[lcn*B:(lcn+1)*B]
    at,kl=rt.attr_value(rec,0x30);key=rec[at:at+kl];assert struct.unpack_from('<QQ',key,40)==(k*B,size)
    par=struct.unpack_from('<Q',key,0)[0]&((1<<48)-1);seq=struct.unpack_from('<H',rec,16)[0];a.key_in_parent(new.record(par),num,seq,key)
    vm.run('ntfsfix','-n',img);print('Independent large',mode,n,'old physical map',disks,'retained',disks[:k],'released',disks[k:],'exact native bits/data/FN/I30.')

def oracle(seed,failed,jbase,hdr,prefix,n,keep,mode):
    state,kind,num,seq,par,pseq,items,old,new=hdr;assert kind==(48 if mode=='zero' else 47) and len(items)==n+4 and state in (1,2)
    raw=failed.read_bytes();slot=jt.latest(failed,jbase)[2];sz=size_for(n,keep,mode);k=(sz+B-1)//B
    assert struct.unpack_from('<QQI',raw,jbase+slot*B+108)==(sz,0,0)
    v=a.RawVolume(seed);disks,size,_=mapped.mapping_info(v,num,n);assert size==len(old_bytes(prefix,n));target=v.location(num);parent=v.location(par);dirty=v.location(3)
    chosen=disks[k:] if k<n else disks[:1];bits=[v.bit_location(x) for x in chosen];bitmap=bits[0]//B*B
    assert all(x//B*B==bitmap for x in bits)
    plan=[dirty//B*B]+[x*B for x in disks]+[bitmap,target//B*B,parent//B*B];bi,ti,pi=n+1,n+2,n+3
    assert [x[0] for x in items]==plan and len(set(plan))==n+4
    for d,pic in zip(plan,old):assert v.raw[d:d+B]==pic
    data,size,_=final_data(prefix,n,keep,mode);assert size==sz and b''.join(new[1:k+1])==data
    for i in range(k+1,n+1):assert new[i]==old[i] and raw[plan[i]:plan[i]+B]==old[i]
    exp=bytearray(old[bi]);
    if k<n:
        for lcn,at in zip(disks[k:],bits):assert exp[at%B]&(1<<(lcn%8));exp[at%B]&=~(1<<(lcn%8))
    else:assert raw[bitmap:bitmap+B]==old[bi]
    assert new[bi]==exp
    r0=rt.decoded(old[ti],target%B,v.rs);r1=rt.decoded(new[ti],target%B,v.rs);assert struct.unpack_from('<HH',r1,16)==(seq,1)
    _,oldattr=a.get_attr(r0,0x80);_,attr=a.get_attr(r1,0x80);assert struct.unpack_from('<H',attr,14)==struct.unpack_from('<H',oldattr,14)
    if k:assert a.runlist(attr)==many.canonical(disks[:k]) and struct.unpack_from('<QQQ',attr,40)==(k*B,sz,sz)
    else:assert attr[8]==0 and struct.unpack_from('<I',attr,16)[0]==0
    at,kl=rt.attr_value(r1,0x30);key=r1[at:at+kl];assert struct.unpack_from('<QQ',key,40)==(k*B,sz) and struct.unpack_from('<Q',key,0)[0]==par|(pseq<<48)
    at,_=rt.attr_value(r1,0x10);assert r1[at+8:at+24]==key[16:32]
    a.key_in_parent(rt.decoded(new[pi],parent%B,v.rs),num,seq,key)
    for i,where in [(ti,target),(pi,parent)]:off=where%B;assert new[i][:off]==old[i][:off] and new[i][off+v.rs:]==old[i][off+v.rs:]
    exp=bytearray(old[0]);rt.dirty(exp,dirty%B,v.rs);assert exp==new[0]
    print('Independent large lifecycle oracle',mode,n,'retained',k,'exact released immutable witnesses / retained initialized data / native bitmap and metadata.')
    return plan

def alias(root,label,seed,base,lcn):
    _,img=jt.new_guest_dir(root,label,seed);v=a.RawVolume(base);num=rt.inode(base,'occupied.bin');r=v.record(num);off,attr=a.get_attr(r,0x80)
    a.replace_raw_runlist(img,v.location(num),r,off,attr,a.encode_runs([(0,lcn,1)]));return img

def corrupt(root,pending,jbase,prefix,n,keep,i,mode):
    _,img=jt.new_guest_dir(root,mode+'-dishonest-'+str(i),pending);raw=img.read_bytes();_,state,slot=jt.latest(img,jbase);assert state==1
    h=bytearray(raw[jbase+slot*B:jbase+(slot+1)*B]);count=struct.unpack_from('<I',h,68)[0];assert count==n+4
    at=jbase+(2+count+i)*B;data=bytearray(raw[at:at+B]);data[-1]^=0x40;struct.pack_into('<I',h,128+i*16+12,jt.crc32c(data));struct.pack_into('<I',h,B-4,jt.crc32c(h[:-4]))
    a.write_patch(img,at,data);a.write_patch(img,jbase+slot*B,h);before=vm.sha(img);guest('recovery-refuse',img,prefix,n,keep);assert vm.sha(img)==before
    print('CRC-valid dishonest',mode,'new block',i,'refused SHA-identically.')

def refuse(root,seed,prefix,n,keep,mode):
    v=a.RawVolume(seed);num=rt.inode(seed,TARGET);disks,_,_=mapped.mapping_info(v,num,n);k=(size_for(n,keep,mode)+B-1)//B
    selected=disks[k] if k<n else disks[0]
    for label,lcn in [('old-data',disks[-1]),('volume-bitmap',v.bit_location(selected)//B)]:
        img=alias(root,mode+'-alias-'+label,seed,seed,lcn);before=vm.sha(img);guest('refuse-'+mode,img,prefix,n,keep);assert vm.sha(img)==before;print('Preflight',mode,label,'alias refused SHA-identically.')
    _,img=jt.new_guest_dir(root,mode+'-false-old-bit',seed);at=v.bit_location(disks[-1]);a.write_patch(img,at,bytes([v.raw[at]&~(1<<(disks[-1]%8))]));before=vm.sha(img);guest('refuse-'+mode,img,prefix,n,keep);assert vm.sha(img)==before;print('False old bit',mode,'refused SHA-identically.')
    for name,record in [('dirty',3),('target',num),('parent',rt.inode(seed,'sandbox'))]:
        img=own.bad_claim(root,mode+'-mft-alias-'+name,seed,seed,record);before=vm.sha(img);guest('refuse-'+mode,img,prefix,n,keep);assert vm.sha(img)==before;print('Touched MFT alias',mode,name,'refused SHA-identically.')

def faults(root,seed,prefix,n,keep,jbase,mode,full):
    count=n+4;bl=jt.normalized(seed,jbase);k=(size_for(n,keep,mode)+B-1)//B
    order=[0]+list(range(1,k+1))+[n+2,n+3]+([n+1] if k<n else []);commit=2*count+2+len(order);labelbase=f'large-{mode}-{n}'
    if full:
        d,img=jt.new_guest_dir(root,labelbase+'-prep-fail',seed);guest('fail-'+mode,img,prefix,n,keep,ct.ordinal_conf(d/'fault.conf',2*count+1),cut=True);assert jt.latest(img,jbase)[1]==0 and jt.normalized(img,jbase)==bl
        _,ok=jt.new_guest_dir(root,labelbase+'-prep-recover',img);guest('recover-old',ok,prefix,n,keep);assert jt.normalized(ok,jbase)==bl;print(mode,'PREPARED publication failure unchanged.')
    cases=[('target-'+str(i),2*count+2+j,1,j,False) for j,i in enumerate(order)] if full else []
    cases += [('commit',commit,1,len(order),False),('dirty-clear',commit+1,2,len(order),True)]
    if full:cases += [('clean-header',commit+2,2,len(order),True)]
    for label,ordinal,state,applied,committed in cases:
        d,img=jt.new_guest_dir(root,labelbase+'-'+label,seed);guest('fail-'+mode,img,prefix,n,keep,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True);hdr=ct.header(img,jbase);assert hdr[0]==state
        plan=oracle(seed,img,jbase,hdr,prefix,n,keep,mode);old,new=hdr[-2:];pending=bl.copy()
        for i in order[:applied]:pending[plan[i]:plan[i]+B]=new[i]
        if label=='clean-header':pending[plan[0]:plan[0]+B]=old[0]
        assert jt.normalized(img,jbase)==pending,(labelbase,label,'actual write prefix');expect=bl.copy()
        if committed:
            for i in order[1:]:expect[plan[i]:plan[i]+B]=new[i]
        src=img
        if full and label=='target-0':dirty_failure=img
        if full and label=='commit':
            commit_failure=img;commit_plan=plan
            d,interrupted=jt.new_guest_dir(root,labelbase+'-rollback-target',img);guest('recovery-fail',interrupted,prefix,n,keep,rt.config(d/'fault.conf',plan[n+2]//512),cut=True);assert jt.latest(interrupted,jbase)[1]==1
            for i in list(range(1,k+1))+([n+1] if k<n else []):pending[plan[i]:plan[i]+B]=old[i]
            assert jt.normalized(interrupted,jbase)==pending;src=interrupted
            _,torn=jt.new_guest_dir(root,labelbase+'-torn',img)
            for i in order:a.write_patch(torn,plan[i],b''.join((old[i] if sec%2 else new[i])[sec*512:(sec+1)*512] for sec in range(8)))
            guest('recover-old',torn,prefix,n,keep);assert jt.normalized(torn,jbase)==bl;print('Exact mixed-sector old-overlay rollback',mode)
        _,ok=jt.new_guest_dir(root,labelbase+'-'+label+'-recover',src);guest('recover-'+mode if committed else 'recover-old',ok,prefix,n,keep)
        assert jt.latest(ok,jbase)[1]==0 and jt.normalized(ok,jbase)==expect;print('Exact',labelbase,'whole-volume','finalization' if committed else 'rollback','after',label)
    if full:
        witness=k+1 if k<n else n+1
        for i in set([witness,n+1]):corrupt(root,dirty_failure,jbase,prefix,n,keep,i,mode)
        _,bad=jt.new_guest_dir(root,mode+'-changed-witness',commit_failure);at=commit_plan[witness]+123;raw=bad.read_bytes();a.write_patch(bad,at,bytes([raw[at]^0x40]));before=vm.sha(bad);guest('recovery-refuse',bad,prefix,n,keep);assert vm.sha(bad)==before;print('Changed live witness',mode,'refused SHA-identically.')
        for i in set([witness,n+1,n+2]):
            bad=alias(root,mode+'-pending-owner-'+str(i),commit_failure,seed,commit_plan[i]//B);before=vm.sha(bad);guest('recovery-refuse',bad,prefix,n,keep);assert vm.sha(bad)==before;print('Pending owner alias',mode,i,'refused SHA-identically.')
        refuse(root,seed,prefix,n,keep,mode)
    print('LARGE_FAULT_SUITE=PASS',labelbase)

def prepare_seeds(root,reuse):
    if reuse:
        source=vm.IMAGES/'alloc-promoted.img';assert source.is_file() and not source.is_symlink();source_sha=vm.sha(source);_,seed1=jt.new_guest_dir(root,'seed1',source);jbase=jt.mapping(seed1,jt.JNAME)[0][1];assert vm.sha(source)==source_sha
    else:
        clean,jbase=a.prepare(root);_,seed1=jt.new_guest_dir(root,'seed1',clean);a.guest('success',seed1);a.native_bytes(seed1,clean)
    _,seed2=jt.new_guest_dir(root,'seed2',seed1);two.guest('success',seed2);two.success(seed1,seed2,'success')
    _,forward=jt.new_guest_dir(root,'forward-prep',seed2);many.guest('prep-forward',forward);_,seed3=jt.new_guest_dir(root,'seed3',forward);many.guest('forward',seed3);many.success(forward,seed3,2,'forward')
    _,back=jt.new_guest_dir(root,'back-prep',seed3);many.guest('prep-back',back);_,seed4=jt.new_guest_dir(root,'seed4',back);many.guest('back',seed4);many.success(back,seed4,3,'back')
    old={1:seed1,2:seed2,4:seed4};seeds={}
    for prefix,n in [(1,5),(2,8),(4,12)]:
        seed=bulk.stale_seed(root,f'bulk-stale-{prefix}-{n}',old[prefix],prefix,n);_,img=jt.new_guest_dir(root,f'large-{n}',seed);bulk.guest('pwrite',img,prefix,n);bulk.success(seed,img,prefix,n,'pwrite');seeds[n]=(prefix,img)
    return seeds,jbase

def prepare_wide(root):
    # Fresh native 256 MiB seed and real bulk mapping, then independently
    # relocate one trailing allocated cluster across the bitmap boundary.
    d=root/'wide-native';d.mkdir();seed=d/'volume.img';vm.format_image(seed,256*1024**2)
    log=d/'prep.log';vm.qemu(vm.initramfs('alloc-prep',d),[seed],log,writable=True);assert 'ALLOC_PREP=PASS' in log.read_text()
    _,clean=jt.new_guest_dir(root,'wide-clean',seed);a.guest('init',clean);_,old=jt.new_guest_dir(root,'wide-promoted',clean);a.guest('success',old)
    _,img=jt.new_guest_dir(root,'wide-large',old);bulk.guest('pwrite',img,1,12);bulk.success(old,img,1,12,'pwrite')
    v=a.RawVolume(img);num=rt.inode(img,TARGET);disks,sz,_=mapped.mapping_info(v,num,12);block=v.bit_location(disks[6])//B;last=disks[-1]
    candidate=next(i for i in range(16,v.total-1) if not v.bit(i) and v.bit_location(i)//B!=block);v.assert_free(candidate)
    a.write_patch(img,candidate*B,v.raw[last*B:(last+1)*B]);at=v.bit_location(last);bt=v.bit_location(candidate);a.write_patch(img,at,bytes([v.raw[at]&~(1<<(last%8))]));a.write_patch(img,bt,bytes([v.raw[bt]|(1<<(candidate%8))]))
    rec=v.record(num);off,attr=a.get_attr(rec,0x80);ro=struct.unpack_from('<H',attr,32)[0];encoded=a.encode_runs(many.canonical(disks[:-1]+[candidate]));nl=(ro+len(encoded)+7)//8*8
    na=bytearray(nl);na[:ro]=attr[:ro];struct.pack_into('<I',na,4,nl);na[ro:ro+len(encoded)]=encoded;used=struct.unpack_from('<I',rec,24)[0];nu=used-len(attr)+nl;assert nu<=len(rec)
    nr=bytearray(rec);nr[off:off+nl]=na;nr[off+nl:nu]=rec[off+len(attr):used];struct.pack_into('<I',nr,24,nu)
    if nu<used:nr[nu:used]=bytes(used-nu)
    a.write_patch(img,v.location(num),rt.seal(nr));w=a.RawVolume(img);m,s,_=mapped.mapping_info(w,num,12);assert m==disks[:-1]+[candidate] and s==sz
    assert w.bit_location(m[6])//B!=w.bit_location(m[-1])//B and vm.run('ntfscat',img,'/'+TARGET,capture_output=True).stdout==old_bytes(1,12);vm.run('ntfsfix','-n',img)
    print('Valid relocated large map crosses native bitmap blocks:',m)
    for mode in ['tail','zero']:
        _,bad=jt.new_guest_dir(root,'wide-refuse-'+mode,img);before=vm.sha(bad);guest('refuse-wide-'+mode,bad,1,12,6);assert vm.sha(bad)==before;print('Valid multi-bitmap',mode,'refused actual EOPNOTSUPP with name/data/full SHA unchanged.')

def main():
    p=argparse.ArgumentParser();p.add_argument('--reuse-synthetic',action='store_true');p.add_argument('--smoke-only',action='store_true');p.add_argument('--skip-wide',action='store_true');p.add_argument('--keep',action='store_true');opts=p.parse_args()
    if os.geteuid()==0:raise RuntimeError('No host root')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    root=pathlib.Path(tempfile.mkdtemp(prefix='large-life-suite-',dir=vm.TMP));print('Private large lifecycle suite',root,flush=True);passed=False
    try:
        seeds,jbase=prepare_seeds(root,opts.reuse_synthetic);hashes={n:vm.sha(s) for n,(_,s) in seeds.items()}
        for n,keep,mode in [(5,5,'same'),(8,8,'append'),(8,2,'tail'),(12,6,'tail'),(12,1,'tail'),(5,1,'zero'),(8,1,'zero-trunc'),(12,1,'realloc')]:
            prefix,seed=seeds[n];_,img=jt.new_guest_dir(root,f'success-{n}-{keep}-{mode}',seed);guest(mode,img,prefix,n,keep);success(seed,img,prefix,n,keep,mode)
        print('LARGE_SMOKE=PASS actual same-count resize and concurrent append, tail to 1/2/6, zero/O_TRUNC/reallocate.')
        if not opts.smoke_only:
            for n in (5,8,12):
                prefix,seed=seeds[n]
                for mode,keep in [('same',n),('tail',n//2),('zero',1)]:
                    # Release already verified disposable guests per mode,
                    # while preserving failed fixtures and all persisted logs.
                    phase=root/f'faults-{n}-{mode}';phase.mkdir()
                    faults(phase,seed,prefix,n,keep,jbase,mode,n==12)
                    if not opts.keep:shutil.rmtree(phase)
            if not opts.skip_wide:prepare_wide(root)
        assert all(vm.sha(s)==hashes[n] for n,(_,s) in seeds.items());passed=True
    finally:
        if passed and not opts.keep:shutil.rmtree(root)
        else:print('Preserved disposable fixture',root,flush=True)
if __name__=='__main__':main()
