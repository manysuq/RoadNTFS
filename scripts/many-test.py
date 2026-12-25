#!/usr/bin/env python3
"""Actual 2->3->4 allocation with exact native runlist/bitmap/data oracle.
No host filesystem or device operations; private QEMU regular-image clones.
"""
import argparse, importlib.util, pathlib, os, shutil, struct, tempfile
import run as vm

def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod

mapped=load('mapped-test');two=mapped.two;own=two.own;grow=two.grow;a=two.a;jt,rt,ct=a.jt,a.rt,a.ct
B=a.B;TARGET=a.TARGET;PAYLOAD=two.PAYLOAD

def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('many-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    if cut:assert 'JOURNAL_POWER_CUT_READY' in log.read_text()
    else:assert 'MANY_GUEST=PASS' in log.read_text()
    vm.persist(log,'many-'+variant)

def canonical(disks):
    result=[]
    for i,d in enumerate(disks):
        if result and result[-1][1]+result[-1][2]==d:
            v,l,n=result[-1];result[-1]=(v,l,n+1)
        else:result.append((i,d,1))
    return result

def expected(mode):
    base=mapped.original(2);data=bytearray(4*B);data[:len(base)]=base
    if mode=='adjacent':
        data[12280:12280+len(PAYLOAD)]=PAYLOAD;size=4*B
    elif mode=='forward':
        data[8190:8190+len(PAYLOAD)]=PAYLOAD;size=8190+len(PAYLOAD)
    else:
        data[8190:8190+len(PAYLOAD)]=PAYLOAD;data[12288:12288+len(PAYLOAD)]=PAYLOAD;size=12288+len(PAYLOAD)
    return bytes(data),size

def success(seed,img,n,mode):
    old=a.RawVolume(seed);new=a.RawVolume(img)
    num=rt.inode(img,TARGET);assert num==rt.inode(seed,TARGET)
    disks,oldsize,_=mapped.mapping_info(old,num,n)
    candidate=two.choose(old,disks[-1]);old.assert_free(candidate)
    if mode=='adjacent':
        assert candidate==disks[-1]+1;extra=candidate+1;old.assert_free(extra)
        additions=[candidate,extra];final_n=4
    else:
        additions=[candidate];final_n=n+1
        if mode=='forward':assert candidate>disks[-1]+1
        else:assert candidate<disks[-1]
    actual,size,runs=mapped.mapping_info(new,num,final_n)
    assert actual==disks+additions and runs==canonical(actual)
    contents,logical=expected(mode);assert size==logical
    assert [i for i in range(old.total) if old.bit(i)!=new.bit(i)]==sorted(additions)
    for i,lcn in enumerate(actual):
        assert new.raw[lcn*B:(lcn+1)*B]==contents[i*B:(i+1)*B]
    assert vm.run('ntfscat',img,'/'+TARGET,capture_output=True).stdout==contents[:size]
    rec=new.record(num);_,attr=a.get_attr(rec,0x80);_,prev=a.get_attr(old.record(num),0x80)
    assert struct.unpack_from('<H',attr,14)==struct.unpack_from('<H',prev,14)
    at,k=rt.attr_value(rec,0x30);key=rec[at:at+k];assert struct.unpack_from('<QQ',key,40)==(final_n*B,size)
    par=struct.unpack_from('<Q',key,0)[0]&((1<<48)-1);seq=struct.unpack_from('<H',rec,16)[0]
    a.key_in_parent(new.record(par),num,seq,key);vm.run('ntfsfix','-n',img)
    print('Independent',mode,'exact mapped LCNs',actual,'runs',runs,'new allocation bits',additions,'and all physical/logical/slack data.')

def oracle(seed,failed,base,hdr,n,slot=None):
    state,kind,num,seq,par,pseq,entries,old,new=hdr
    assert kind==21 and len(entries)==n+5 and state in (1,2)
    raw=failed.read_bytes();slot=jt.latest(failed,base)[2] if slot is None else slot
    off=8190 if n==2 else 12288;size=off+len(PAYLOAD)
    assert struct.unpack_from('<QQI',raw,base+slot*B+108)==(size,off,len(PAYLOAD))
    vol=a.RawVolume(seed);disks,oldsize,runs=mapped.mapping_info(vol,num,n)
    candidate=two.choose(vol,disks[-1]);vol.assert_free(candidate)
    target=vol.location(num);parent=vol.location(par);dirty=vol.location(3);bit=vol.bit_location(candidate);rs=vol.rs
    plan=[dirty//B*B]+[x*B for x in disks+[candidate]]+[bit//B*B,target//B*B,parent//B*B]
    assert [x[0] for x in entries]==plan and len(set(plan))==n+5
    for where,pic in zip(plan,old):assert vol.raw[where:where+B]==pic
    previous=b''.join(old[1:n+1]);expected_data=bytearray((n+1)*B)
    expected_data[:oldsize]=previous[:oldsize];expected_data[off:size]=PAYLOAD
    assert b''.join(new[1:n+2])==expected_data
    expected_bitmap=bytearray(old[n+2]);assert not expected_bitmap[bit%B]&(1<<(candidate%8))
    expected_bitmap[bit%B]|=1<<(candidate%8);assert new[n+2]==expected_bitmap
    oldrec=rt.decoded(old[n+3],target%B,rs);rec=rt.decoded(new[n+3],target%B,rs)
    assert struct.unpack_from('<HH',rec,16)==(seq,1)
    _,old_attr=a.get_attr(oldrec,0x80);_,attr=a.get_attr(rec,0x80)
    assert a.runlist(old_attr)==runs and a.runlist(attr)==canonical(disks+[candidate])
    assert struct.unpack_from('<QQQ',attr,40)==((n+1)*B,size,size)
    assert struct.unpack_from('<H',attr,14)==struct.unpack_from('<H',old_attr,14)
    at,k=rt.attr_value(rec,0x30);key=rec[at:at+k];assert struct.unpack_from('<QQ',key,40)==((n+1)*B,size)
    assert struct.unpack_from('<Q',key,0)[0]==(par|(pseq<<48))
    si_at,_=rt.attr_value(rec,0x10);assert rec[si_at+8:si_at+24]==key[16:32]
    a.key_in_parent(rt.decoded(new[n+4],parent%B,rs),num,seq,key)
    for i,where in [(n+3,target),(n+4,parent)]:
        off2=where%B;assert new[i][:off2]==old[i][:off2] and new[i][off2+rs:]==old[i][off2+rs:]
    expected_dirty=bytearray(old[0]);rt.dirty(expected_dirty,dirty%B,rs);assert expected_dirty==new[0]
    print('Independent oracle',n,'to',n+1,'old exact owners and one free cluster, full data/gap/slack, one new volume bit, exact canonical runlist and FN/I30/SI/dirty.')
    return plan

def corrupt_log(root,pending,jbase,n,mode):
    _,img=jt.new_guest_dir(root,'valid-crc-'+str(n)+'-'+mode,pending)
    _,state,slot=jt.latest(img,jbase);assert state==1
    raw=img.read_bytes();h=bytearray(raw[jbase+slot*B:jbase+(slot+1)*B]);count=struct.unpack_from('<I',h,68)[0];assert count==n+5
    i=n+1 if mode=='slack' else n+3;at=jbase+(2+count+i)*B;data=bytearray(raw[at:at+B])
    if mode=='slack':assert data[-1]==0;data[-1]=0xAA
    else:
        num=struct.unpack_from('<Q',h,72)[0];off_rec=num*1024%B
        rec=rt.decoded(data,off_rec,1024);off,attr=a.get_attr(rec,0x80);ro=struct.unpack_from('<H',attr,32)[0]
        last=ro;pos=ro
        while attr[pos]:
            last=pos;header=attr[pos];pos+=1+(header&15)+(header>>4)
        width=attr[last]>>4;nb=attr[last]&15;assert width and nb
        rec[off+last+1+nb]^=1;data[off_rec:off_rec+1024]=rt.seal(rec)
    struct.pack_into('<I',h,128+i*16+12,jt.crc32c(data));struct.pack_into('<I',h,B-4,jt.crc32c(h[:-4]))
    a.write_patch(img,at,data);a.write_patch(img,jbase+slot*B,h)
    before=vm.sha(img);guest('recovery-refuse',img);assert vm.sha(img)==before
    print('Checksum-valid dishonest',n,mode,'log refused byte-identically.')

def owners(root,seed):
    vol=a.RawVolume(seed);num=rt.inode(seed,TARGET);disks,_,_=mapped.mapping_info(vol,num,2);other=rt.inode(seed,'occupied.bin')
    candidate=two.choose(vol,disks[-1]);blocker=disks[-1]+1;assert vol.bit(blocker) and candidate!=blocker
    for i,lcn in enumerate(disks+[blocker]):
        _,img=jt.new_guest_dir(root,'clear-bit-'+str(i),seed);at=vol.bit_location(lcn)
        a.write_patch(img,at,bytes([vol.raw[at]&~(1<<(lcn%8))]))
        before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
        print('False bitmap bit on cluster',lcn,'refused byte-identically.')
    for i,lcn in enumerate(disks+[candidate]):
        _,img=jt.new_guest_dir(root,'crosslink-'+str(i),seed);rec=vol.record(other);off,attr=a.get_attr(rec,0x80)
        a.replace_raw_runlist(img,vol.location(other),rec,off,attr,a.encode_runs([(0,lcn,1)]))
        before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
        print('Physical owner alias on old/new cluster',lcn,'refused byte-identically.')
    for label,record in [('dirty',3),('target',num),('parent',rt.inode(seed,'sandbox'))]:
        img=own.bad_claim(root,'mft-claim-'+label,seed,seed,record);before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
        print('Touched MFT alias',label,'refused byte-identically.')

def fault_suite(root,seed,n,jbase):
    count=n+5;bl=jt.normalized(seed,jbase);prefix='fwd' if n==2 else 'back'
    fail='fail' if n==2 else 'back-fail';recover='' if n==2 else 'back-'
    d,img=jt.new_guest_dir(root,prefix+'-prepared-failure',seed);guest(fail,img,ct.ordinal_conf(d/'fault.conf',2*count+1),cut=True)
    assert jt.latest(img,jbase)[1]==0 and jt.normalized(img,jbase)==bl
    _,ok=jt.new_guest_dir(root,prefix+'-prepared-recover',img);guest(recover+'recover-old',ok)
    assert jt.latest(ok,jbase)[1]==0 and jt.normalized(ok,jbase)==bl
    print('Prepared publication failure leaves original image intact for',prefix)
    scenarios=[('dirty',2*count+2,1,0,False)]
    for i in range(1,n+2):scenarios.append(('data-'+str(i),2*count+2+i,1,i,False))
    bitmap=2*count+n+4
    scenarios.extend([('bitmap',bitmap,1,n+2,False),('target',bitmap+1,1,n+3,False),
                      ('parent',bitmap+2,1,n+4,False),('commit',bitmap+3,1,count,False),
                      ('dirty-clear',bitmap+4,2,count,True),('clean-header',bitmap+5,2,count,True)])
    for label,ordinal,state,applied,committed in scenarios:
        d,img=jt.new_guest_dir(root,prefix+'-'+label+'-failure',seed);guest(fail,img,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
        hdr=ct.header(img,jbase);assert hdr[0]==state
        plan=oracle(seed,img,jbase,hdr,n);old,new=hdr[-2:]
        pending=bl.copy()
        for i in range(applied):pending[plan[i]:plan[i]+B]=new[i]
        if label=='clean-header':pending[plan[0]:plan[0]+B]=old[0]
        assert jt.normalized(img,jbase)==pending,(prefix,label,'actual write prefix')
        expected=bl.copy()
        if committed:
            for i in range(1,count):expected[plan[i]:plan[i]+B]=new[i]
        src=img
        if label=='dirty':dirty_failure=img
        if label=='commit':
            commit_failure=img;commit_plan=plan
            d,interrupted=jt.new_guest_dir(root,prefix+'-rollback-parent-failure',img)
            guest('recovery-fail',interrupted,rt.config(d/'fault.conf',plan[n+4]//512),cut=True)
            assert jt.latest(interrupted,jbase)[1]==1;pending[plan[n+3]:plan[n+3]+B]=old[n+3]
            assert jt.normalized(interrupted,jbase)==pending;src=interrupted
        _,ok=jt.new_guest_dir(root,prefix+'-'+label+'-recover',src)
        guest(recover+('recover-new' if committed else 'recover-old'),ok)
        assert jt.latest(ok,jbase)[1]==0 and jt.normalized(ok,jbase)==expected
        print('Exact',prefix,'whole-volume','finalization' if committed else 'rollback','after',label,'interruption.')
    corrupt_log(root,dirty_failure,jbase,n,'slack');corrupt_log(root,dirty_failure,jbase,n,'mapping')
    vol=a.RawVolume(seed);other=rt.inode(seed,'occupied.bin')
    for label,disk in [('old-last',commit_plan[n]),('new-owner',commit_plan[n+1])]:
        _,bad=jt.new_guest_dir(root,prefix+'-pending-'+label,commit_failure)
        rec=vol.record(other);off,attr=a.get_attr(rec,0x80);a.replace_raw_runlist(bad,vol.location(other),rec,off,attr,a.encode_runs([(0,disk//B,1)]))
        before=vm.sha(bad);guest('recovery-refuse',bad);assert vm.sha(bad)==before
        print('Pending',prefix,label,'owner alias refused byte-identically.')
    if n==2:owners(root,seed)
    print('MANY_FAULT_SUITE=PASS for',prefix,'all transaction writes/repeated recovery, signed mapping and data owner refusal.')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--reuse-synthetic',action='store_true');parser.add_argument('--smoke-only',action='store_true');parser.add_argument('--keep',action='store_true');opts=parser.parse_args()
    if os.geteuid()==0:raise RuntimeError('Never host root')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    root=pathlib.Path(tempfile.mkdtemp(prefix='many-suite-',dir=vm.TMP));print('Private 2->3->4 allocation suite',root,flush=True)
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
        _,img=jt.new_guest_dir(root,'adjacent-growth',seed);guest('adjacent',img);success(seed,img,2,'adjacent')
        _,forward=jt.new_guest_dir(root,'forward-seed',seed);guest('prep-forward',forward)
        vol=a.RawVolume(forward);num=rt.inode(forward,TARGET);disks,_,_=mapped.mapping_info(vol,num,2);candidate=two.choose(vol,disks[-1]);vol.assert_free(candidate);assert candidate>disks[-1]+1
        a.write_patch(forward,candidate*B,bytes((i%251)+1 for i in range(B)))
        fh=vm.sha(forward)
        _,three=jt.new_guest_dir(root,'forward-grown',forward);guest('forward',three);success(forward,three,2,'forward')
        _,back=jt.new_guest_dir(root,'backward-seed',three);guest('prep-back',back)
        vol=a.RawVolume(back);num=rt.inode(back,TARGET);disks,size,_=mapped.mapping_info(vol,num,3);candidate=two.choose(vol,disks[-1]);vol.assert_free(candidate);assert candidate<disks[-1] and size==3*B
        bh=vm.sha(back)
        _,four=jt.new_guest_dir(root,'backward-grown',back);guest('back',four);success(back,four,3,'back')
        print('MANY_SMOKE=PASS (2→3→4 adjacent, blocked-forward and backward growth, native bitmap/physical bytes).')
        if not opts.smoke_only:fault_suite(root,forward,2,jbase);fault_suite(root,back,3,jbase)
        assert vm.sha(seed)==before and vm.sha(forward)==fh and vm.sha(back)==bh
        passed=True
    finally:
        if passed and not opts.keep:shutil.rmtree(root)
        else:print('Preserved disposable fixture',root,flush=True)
if __name__=='__main__':main()
