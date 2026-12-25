#!/usr/bin/env python3
"""Actual 2..4 truncate-to-zero and positive tail release.
Private regular synthetic images only; native stock remount + raw oracle.
"""
import argparse, importlib.util, pathlib, os, shutil, struct, tempfile
import run as vm

def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod

many=load('many-test');mapped=many.mapped;two=many.two;own=many.own;grow=many.grow;a=many.a;jt,rt,ct=a.jt,a.rt,a.ct
B=a.B;TARGET=a.TARGET

def guest(variant,disk,n,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('release-'+variant+'-'+str(n),d);log=d/(variant+'-'+str(n)+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    if cut:assert 'JOURNAL_POWER_CUT_READY' in log.read_text()
    else:assert 'RELEASE_GUEST=PASS' in log.read_text()
    vm.persist(log,'release-'+variant+'-'+str(n))

def original(n):
    if n==4:
        b,size=many.expected('back');return b[:size]
    return mapped.original(n)

def tail_size(n):
    return {2:300,3:4219,4:4417}[n]

def check_metadata(new,num,n,size):
    rec=new.record(num);_,attr=a.get_attr(rec,0x80)
    if n==0:
        assert attr[8]==0 and struct.unpack_from('<I',attr,16)[0]==0
    else:
        assert struct.unpack_from('<QQQ',attr,40)==(n*B,size,size)
    at,k=rt.attr_value(rec,0x30);key=rec[at:at+k];assert struct.unpack_from('<QQ',key,40)==(n*B,size)
    par=struct.unpack_from('<Q',key,0)[0]&((1<<48)-1);seq=struct.unpack_from('<H',rec,16)[0]
    a.key_in_parent(new.record(par),num,seq,key)

def success(seed,img,n,mode):
    old=a.RawVolume(seed);new=a.RawVolume(img)
    num=rt.inode(img,TARGET);assert num==rt.inode(seed,TARGET)
    disks,oldsize,_=mapped.mapping_info(old,num,n);assert oldsize==len(original(n))
    keep=(tail_size(n)+B-1)//B if mode=='tail' else 0
    size=keep*B;logical=bytearray(size)
    if keep:
        logical[:tail_size(n)]=original(n)[:tail_size(n)]
        actual,s,runs=mapped.mapping_info(new,num,keep)
        assert s==size and actual==disks[:keep] and runs==many.canonical(actual)
    assert [i for i in range(old.total) if old.bit(i)!=new.bit(i)]==sorted(disks[keep:])
    reclaimed=None
    if mode=='reallocate':
        reclaimed=min(old.first_free(),*disks)
        assert reclaimed in disks
    for i,lcn in enumerate(disks):
        if i<keep:
            assert new.raw[lcn*B:(lcn+1)*B]==logical[i*B:(i+1)*B]
        else:
            new.assert_free(lcn)
            if lcn==reclaimed:
                expect=bytearray(B);expect[700:703]=b'NEW'
                assert new.raw[lcn*B:(lcn+1)*B]==expect
            else:
                assert new.raw[lcn*B:(lcn+1)*B]==old.raw[lcn*B:(lcn+1)*B]
    _,prev=a.get_attr(old.record(num),0x80);_,attr=a.get_attr(new.record(num),0x80)
    assert struct.unpack_from('<H',attr,14)==struct.unpack_from('<H',prev,14)
    check_metadata(new,num,keep,size)
    assert vm.run('ntfscat',img,'/'+TARGET,capture_output=True).stdout==logical
    vm.run('ntfsfix','-n',img)
    print('Independent',mode,n,'old LCNs',disks,'retained',disks[:keep],'released',disks[keep:],'exact native bitmap, old physical witnesses and initialized retained bytes.')

def oracle(seed,failed,base,hdr,n,mode,slot=None):
    state,kind,num,seq,par,pseq,entries,old,new=hdr
    assert kind==(29 if mode=='zero' else 30) and len(entries)==n+4 and state in (1,2)
    raw=failed.read_bytes();slot=jt.latest(failed,base)[2] if slot is None else slot
    size=0 if mode=='zero' else tail_size(n);keep=(size+B-1)//B
    assert struct.unpack_from('<QQI',raw,base+slot*B+108)==(size,0,0)
    vol=a.RawVolume(seed);disks,oldsize,runs=mapped.mapping_info(vol,num,n)
    target=vol.location(num);parent=vol.location(par);dirty=vol.location(3);rs=vol.rs
    bit_locations=[vol.bit_location(lcn) for lcn in disks[keep:]]
    bitmap=bit_locations[0]//B*B;assert all(at//B*B==bitmap for at in bit_locations)
    if mode=='zero':
        plan=[dirty//B*B,target//B*B,parent//B*B,bitmap]+[x*B for x in disks];ti,pi,bi=1,2,3
        assert new[4:]==old[4:]
        for i in range(4,len(plan)):assert raw[plan[i]:plan[i]+B]==old[i]
    else:
        plan=[dirty//B*B]+[x*B for x in disks]+[bitmap,target//B*B,parent//B*B];bi,ti,pi=n+1,n+2,n+3
        before=b''.join(old[1:keep+1]);retained=bytearray(before);retained[size:]=bytes(len(retained)-size)
        assert b''.join(new[1:keep+1])==retained
        assert new[keep+1:n+1]==old[keep+1:n+1]
        for i in range(keep+1,n+1):assert raw[plan[i]:plan[i]+B]==old[i]
    assert [x[0] for x in entries]==plan and len(set(plan))==n+4
    for where,pic in zip(plan,old):assert vol.raw[where:where+B]==pic
    expected_bitmap=bytearray(old[bi])
    for lcn,at in zip(disks[keep:],bit_locations):
        assert expected_bitmap[at%B]&(1<<(lcn%8))
        expected_bitmap[at%B]&=~(1<<(lcn%8))
    assert new[bi]==expected_bitmap
    oldrec=rt.decoded(old[ti],target%B,rs);rec=rt.decoded(new[ti],target%B,rs)
    assert struct.unpack_from('<HH',rec,16)==(seq,1)
    _,old_attr=a.get_attr(oldrec,0x80);_,attr=a.get_attr(rec,0x80)
    assert struct.unpack_from('<H',attr,14)==struct.unpack_from('<H',old_attr,14)
    if mode=='zero':
        assert attr[8]==0 and struct.unpack_from('<I',attr,16)[0]==0
    else:
        assert a.runlist(attr)==many.canonical(disks[:keep])
        assert struct.unpack_from('<QQQ',attr,40)==(keep*B,size,size)
    at,k=rt.attr_value(rec,0x30);key=rec[at:at+k];assert struct.unpack_from('<QQ',key,40)==(keep*B,size)
    assert struct.unpack_from('<Q',key,0)[0]==(par|(pseq<<48))
    si_at,_=rt.attr_value(rec,0x10);assert rec[si_at+8:si_at+24]==key[16:32]
    a.key_in_parent(rt.decoded(new[pi],parent%B,rs),num,seq,key)
    for i,where in [(ti,target),(pi,parent)]:
        off=where%B;assert new[i][:off]==old[i][:off] and new[i][off+rs:]==old[i][off+rs:]
    expected_dirty=bytearray(old[0]);rt.dirty(expected_dirty,dirty%B,rs);assert expected_dirty==new[0]
    print('Independent oracle',mode,n,'released',disks[keep:],'exact immutable old witnesses, retained data and one bitmap-block change, FN/I30/dirty exact.')
    return plan

def corrupt(root,pending,jbase,n,mode,kind):
    _,img=jt.new_guest_dir(root,mode+str(n)+'-corrupt-'+kind,pending)
    _,state,slot=jt.latest(img,jbase);assert state==1
    raw=img.read_bytes();h=bytearray(raw[jbase+slot*B:jbase+(slot+1)*B]);count=struct.unpack_from('<I',h,68)[0]
    keep=(tail_size(n)+B-1)//B if mode=='tail' else 0
    i=(4 if mode=='zero' else keep+1) if kind=='witness' else (3 if mode=='zero' else n+1)
    at=jbase+(2+count+i)*B;data=bytearray(raw[at:at+B]);data[0]^=0x40
    struct.pack_into('<I',h,128+i*16+12,jt.crc32c(data));struct.pack_into('<I',h,B-4,jt.crc32c(h[:-4]))
    a.write_patch(img,at,data);a.write_patch(img,jbase+slot*B,h)
    before=vm.sha(img);guest('recovery-refuse',img,n);assert vm.sha(img)==before
    print('CRC-valid dishonest',mode,n,kind,'log refused byte-identically.')

def owners(root,seed,n,mode):
    vol=a.RawVolume(seed);num=rt.inode(seed,TARGET);disks,_,_=mapped.mapping_info(vol,num,n);other=rt.inode(seed,'occupied.bin')
    lcn=disks[-1]
    _,bad=jt.new_guest_dir(root,mode+'-bad-clear',seed);at=vol.bit_location(lcn)
    a.write_patch(bad,at,bytes([vol.raw[at]&~(1<<(lcn%8))]));before=vm.sha(bad);guest('refuse-'+mode,bad,n);assert vm.sha(bad)==before
    _,bad=jt.new_guest_dir(root,mode+'-bad-owner',seed);r=vol.record(other);off,attr=a.get_attr(r,0x80)
    a.replace_raw_runlist(bad,vol.location(other),r,off,attr,a.encode_runs([(0,lcn,1)]))
    before=vm.sha(bad);guest('refuse-'+mode,bad,n);assert vm.sha(bad)==before
    print(mode,'old trailing cluster corrupt bitmap bit and owner alias both refused byte-identically.')
    for label,record in [('dirty',3),('target',num),('parent',rt.inode(seed,'sandbox'))]:
        bad=own.bad_claim(root,mode+'-mft-claim-'+label,seed,seed,record);before=vm.sha(bad)
        guest('refuse-'+mode,bad,n);assert vm.sha(bad)==before
        print(mode,'MFT alias',label,'refused byte-identically.')

def fault_suite(root,seed,n,jbase,mode,full):
    count=n+4;bl=jt.normalized(seed,jbase);prefix=mode+str(n)
    keep=(tail_size(n)+B-1)//B if mode=='tail' else 0
    order=[0,1,2,3] if mode=='zero' else [0]+list(range(1,keep+1))+[n+2,n+3,n+1]
    commit=2*count+2+len(order)
    if full:
        d,img=jt.new_guest_dir(root,prefix+'-prepared-failure',seed);guest(mode+'-fail',img,n,ct.ordinal_conf(d/'fault.conf',2*count+1),cut=True)
        assert jt.latest(img,jbase)[1]==0 and jt.normalized(img,jbase)==bl
        _,ok=jt.new_guest_dir(root,prefix+'-prepared-recover',img);guest('recover-old',ok,n)
        assert jt.latest(ok,jbase)[1]==0 and jt.normalized(ok,jbase)==bl
        print('Prepared publication failure leaves original image intact for',prefix)
    cases=[('target-'+str(i),2*count+2+k,1,k,False) for k,i in enumerate(order)] if full else []
    cases += [('commit',commit,1,len(order),False),('dirty-clear',commit+1,2,len(order),True)]
    if full:cases += [('clean-header',commit+2,2,len(order),True)]
    for label,ordinal,state,applied,committed in cases:
        d,img=jt.new_guest_dir(root,prefix+'-'+label+'-failure',seed);guest(mode+'-fail',img,n,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
        hdr=ct.header(img,jbase);assert hdr[0]==state
        plan=oracle(seed,img,jbase,hdr,n,mode);old,new=hdr[-2:]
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
            bitmap=3 if mode=='zero' else n+1;target=1 if mode=='zero' else n+2
            d,interrupted=jt.new_guest_dir(root,prefix+'-rollback-target-failure',img)
            guest('recovery-fail',interrupted,n,rt.config(d/'fault.conf',plan[target]//512),cut=True)
            assert jt.latest(interrupted,jbase)[1]==1
            pending[plan[bitmap]:plan[bitmap]+B]=old[bitmap]
            if mode=='tail':
                for i in range(1,keep+1):pending[plan[i]:plan[i]+B]=old[i]
            assert jt.normalized(interrupted,jbase)==pending;src=interrupted
        _,ok=jt.new_guest_dir(root,prefix+'-'+label+'-recover',src)
        guest('recover-'+mode if committed else 'recover-old',ok,n)
        assert jt.latest(ok,jbase)[1]==0 and jt.normalized(ok,jbase)==expected
        print('Exact',prefix,'whole-volume','finalization' if committed else 'rollback','after',label,'interruption.')
    if full:
        corrupt(root,dirty_failure,jbase,n,mode,'witness');corrupt(root,dirty_failure,jbase,n,mode,'bitmap')
        _,bad=jt.new_guest_dir(root,prefix+'-actual-witness-change',commit_failure)
        at=commit_plan[4 if mode=='zero' else keep+1]+123;raw=bad.read_bytes();a.write_patch(bad,at,bytes([raw[at]^0x80]))
        before=vm.sha(bad);guest('recovery-refuse',bad,n);assert vm.sha(bad)==before
        print('Changed actual',prefix,'released data witness refused byte-identically.')
        vol=a.RawVolume(seed);other=rt.inode(seed,'occupied.bin')
        _,bad=jt.new_guest_dir(root,prefix+'-pending-owner-alias',commit_failure);r=vol.record(other);off,attr=a.get_attr(r,0x80)
        witness=commit_plan[4 if mode=='zero' else keep+1]
        a.replace_raw_runlist(bad,vol.location(other),r,off,attr,a.encode_runs([(0,witness//B,1)]))
        before=vm.sha(bad);guest('recovery-refuse',bad,n);assert vm.sha(bad)==before
        print('Pending',prefix,'released-cluster owner alias refused byte-identically.')
        owners(root,seed,n,mode)
    print('RELEASE_FAULT_SUITE=PASS',prefix,'all selected actual stages and native recovery.')

def prepare_large(root):
    d=root/'large-native-prep';d.mkdir()
    native=d/'volume.img';vm.format_image(native,256*1024**2)
    log=d/'prep.log';vm.qemu(vm.initramfs('alloc-prep',d),[native],log,writable=True);assert 'ALLOC_PREP=PASS' in log.read_text()
    _,clean=jt.new_guest_dir(root,'large-clean',native);a.guest('init',clean)
    _,promoted=jt.new_guest_dir(root,'large-promoted',clean);a.guest('success',promoted)
    _,two_seed=jt.new_guest_dir(root,'large-two',promoted);two.guest('success',two_seed)
    _,three=jt.new_guest_dir(root,'large-three',two_seed);mapped.guest('prep3',three)
    vol=a.RawVolume(three);num=rt.inode(three,TARGET);disks,size,_=mapped.mapping_info(vol,num,3)
    assert size==3*B
    # Valid synthetic relocation: copy the third cluster to a proven
    # unowned free cluster whose bit is in a DIFFERENT bitmap block.
    # Update exactly two native bits and checked DATA mapping pairs;
    # neither Windows nor any real disk involved.
    old=disks[-1];block=vol.bit_location(disks[1])//B
    candidate=next(i for i in range(32768,vol.total-1) if not vol.bit(i) and vol.bit_location(i)//B!=block)
    vol.assert_free(candidate)
    a.write_patch(three,candidate*B,vol.raw[old*B:(old+1)*B])
    old_at=vol.bit_location(old);new_at=vol.bit_location(candidate);assert old_at!=new_at
    a.write_patch(three,old_at,bytes([vol.raw[old_at]&~(1<<(old%8))]))
    a.write_patch(three,new_at,bytes([vol.raw[new_at]|(1<<(candidate%8))]))
    rec=vol.record(num);off,attr=a.get_attr(rec,0x80)
    a.replace_raw_runlist(three,vol.location(num),rec,off,attr,a.encode_runs(many.canonical(disks[:-1]+[candidate])))
    actual=a.RawVolume(three);m,sz,_=mapped.mapping_info(actual,num,3);assert m==disks[:-1]+[candidate] and sz==size
    assert vm.run('ntfscat',three,'/'+TARGET,capture_output=True).stdout==original(3)
    vm.run('ntfsfix','-n',three)
    for mode in ('zero','tail'):
        _,img=jt.new_guest_dir(root,'wide-'+mode,three);before=vm.sha(img)
        guest('refuse-wide-'+mode,img,3);assert vm.sha(img)==before
        print('Valid multi-bitmap geometry',mode,'refused EOPNOTSUPP, complete image unchanged (no retained fallback).')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--reuse-synthetic',action='store_true');parser.add_argument('--smoke-only',action='store_true');parser.add_argument('--keep',action='store_true');parser.add_argument('--skip-wide',action='store_true');opts=parser.parse_args()
    if os.geteuid()==0:raise RuntimeError('Never host root')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    root=pathlib.Path(tempfile.mkdtemp(prefix='release-suite-',dir=vm.TMP));print('Private multi-release suite',root,flush=True)
    passed=False
    try:
        if opts.reuse_synthetic:
            source=vm.IMAGES/'alloc-promoted.img';assert source.is_file() and not source.is_symlink()
            source_sha=vm.sha(source);_,promoted=jt.new_guest_dir(root,'promoted',source)
            jbase=jt.mapping(promoted,jt.JNAME)[0][1];assert vm.sha(source)==source_sha
        else:
            clean,jbase=a.prepare(root);_,promoted=jt.new_guest_dir(root,'promoted',clean);a.guest('success',promoted);a.native_bytes(promoted,clean)
        _,seed2=jt.new_guest_dir(root,'seed2',promoted);two.guest('success',seed2);two.success(promoted,seed2,'success')
        _,seed3=jt.new_guest_dir(root,'seed3',seed2);mapped.guest('prep3',seed3)
        _,forward=jt.new_guest_dir(root,'forward-prep',seed2);many.guest('prep-forward',forward)
        _,grown=jt.new_guest_dir(root,'forward-grown',forward);many.guest('forward',grown);many.success(forward,grown,2,'forward')
        _,back=jt.new_guest_dir(root,'backward-prep',grown);many.guest('prep-back',back)
        _,seed4=jt.new_guest_dir(root,'seed4',back);many.guest('back',seed4);many.success(back,seed4,3,'back')
        seeds={2:seed2,3:seed3,4:seed4};hashes={n:vm.sha(p) for n,p in seeds.items()}
        for n,seed in seeds.items():
            for mode in ('zero','tail'):
                _,img=jt.new_guest_dir(root,mode+str(n)+'-success',seed)
                guest('zero-trunc' if mode=='zero' and n==3 else mode,img,n);success(seed,img,n,mode)
        _,img=jt.new_guest_dir(root,'reallocate',seed4);guest('reallocate',img,4);success(seed4,img,4,'reallocate')
        print('RELEASE_SMOKE=PASS all 2/3/4 zero/tail, native statfs, same inode and reallocation.')
        if not opts.smoke_only:
            for n,seed in seeds.items():
                for mode in ('zero','tail'):fault_suite(root,seed,n,jbase,mode,n==4)
            if not opts.skip_wide:prepare_large(root)
        assert all(vm.sha(p)==hashes[n] for n,p in seeds.items())
        passed=True
    finally:
        if passed and not opts.keep:shutil.rmtree(root)
        else:print('Preserved disposable fixture',root,flush=True)
if __name__=='__main__':main()
