#!/usr/bin/env python3
"""Direct resident promotion and large-map extension; actual native and raw proof.
Only disposable synthetic regular QEMU images, never host devices/mounts/modules.
"""
import argparse, importlib.util, pathlib, os, shutil, struct, tempfile
import run as vm

def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'));m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
bulk=load('bulk-test');many=bulk.many;mapped=bulk.mapped;two=bulk.two;own=bulk.own;a=bulk.a;jt,rt,ct=a.jt,a.rt,a.ct
B=a.B;TARGET=a.TARGET;DATA=b'DIRECT-BULK!'
def guest(mode,img,old,new,frag=False,cfg=None,cut=False):
    d=img.parent;arc=vm.initramfs(f'promote-{mode}-{old}-{new}-{int(frag)}',d);log=d/f'{mode}-{old}-{new}.log'
    vm.qemu(arc,[img],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    assert ('JOURNAL_POWER_CUT_READY' if cut else 'PROMOTE_GUEST=PASS') in log.read_text()
    if os.environ.get('RNTFS_BATCH_ALLOC_TEST')=='1' and not mode.startswith(('refuse','recovery-')):
        assert 'experimental_journal,experimental_batch_alloc' in log.read_text(), 'batch guest must log actual option'
    vm.persist(log,f'promote-{mode}-{old}-{new}-{int(frag)}')
def final_size(n):return (n-1)*B+333
def original(old,frag=False):
    if old==0:return b'base'
    if frag:
        data,sz=bulk.expected(2,old,'pwrite');return data[:sz]
    data,sz=expected(0,old,'pwrite');return data[:sz]
def expected(old,new,mode,frag=False):
    before=b'' if mode=='newfile' else original(old,frag);sz=final_size(new);b=bytearray(new*B);b[:len(before)]=before
    if mode in ('append','newfile'):b[len(before):sz]=bytes((i*17+9)%251+1 for i in range(sz-len(before)))
    elif mode!='truncate':b[sz-len(DATA):sz]=DATA
    return bytes(b),sz

def select(v,old,new):
    if old:return bulk.select(v,old,new)
    run=[]
    for i in range(16,v.total-1):
        if v.bit(i):run=[];continue
        if run and i//32768!=run[0]//32768:run=[]
        run.append(i)
        if len(run)==new:return run
    raise AssertionError('No contiguous group')
def old_mapping(v,old,frag=False):
    num=rt.inode(v.img,TARGET);rec=v.record(num);_,attr=a.get_attr(rec,0x80)
    if old:
        disks,sz,_=mapped.mapping_info(v,num,old);assert sz==len(original(old,frag));return num,disks
    sz,vo=struct.unpack_from('<IH',attr,16);assert attr[8]==0 and attr[vo:vo+sz]==b'base';return num,[]
def stale_seed(root,label,seed,old,new,frag=False):
    _,img=jt.new_guest_dir(root,label,seed);v=a.RawVolume(seed);num,disks=old_mapping(v,old,frag);cand=select(v,disks,new)
    for i,lcn in enumerate(cand):v.assert_free(lcn);a.write_patch(img,lcn*B,bytes((i*23+j)%251+1 for j in range(B)))
    print('Seeded former free physical bytes',cand);return img

def success(seed,img,old,new,mode,frag=False):
    v=a.RawVolume(seed);out=a.RawVolume(img);num,disks=old_mapping(v,old,frag);t='sandbox/direct.bin' if mode=='newfile' else TARGET
    actual_num=rt.inode(img,t)
    if mode!='newfile':assert actual_num==num
    else:assert actual_num!=num
    cand=select(v,disks,new);expected_disks=disks+cand;actual,size,runs=mapped.mapping_info(out,actual_num,new);data,sz=expected(old,new,mode,frag)
    assert actual==expected_disks and size==sz and runs==many.canonical(actual)
    assert [i for i in range(v.total) if v.bit(i)!=out.bit(i)]==cand
    for i,lcn in enumerate(actual):assert out.raw[lcn*B:(lcn+1)*B]==data[i*B:(i+1)*B]
    owners=list(out.owners())
    for lcn in cand:assert [(r[0],r[1],r[2]) for r in owners if r[3]<=lcn<r[3]+r[4]]==[(actual_num,0x80,'')]
    rec=out.record(actual_num);_,after=a.get_attr(rec,0x80)
    if mode!='newfile':_,before=a.get_attr(v.record(num),0x80);assert struct.unpack_from('<H',before,14)==struct.unpack_from('<H',after,14)
    at,kl=rt.attr_value(rec,0x30);key=rec[at:at+kl];assert struct.unpack_from('<QQ',key,40)==(new*B,sz)
    par=struct.unpack_from('<Q',key,0)[0]&((1<<48)-1);seq=struct.unpack_from('<H',rec,16)[0];a.key_in_parent(out.record(par),actual_num,seq,key)
    assert vm.run('ntfscat',img,'/'+t,capture_output=True).stdout==data[:sz]
    if mode=='newfile':assert vm.run('ntfscat',img,'/'+TARGET,capture_output=True).stdout==b'base'
    assert vm.run('ntfscat',img,'/'+a.TRUNC,capture_output=True).stdout==vm.run('ntfscat',seed,'/'+a.TRUNC,capture_output=True).stdout
    vm.run('ntfsfix','-n',img)
    print('Independent direct/extend success',old,'to',new,mode,'old physical prefix',disks,'added contiguous suffix',cand,'native bits/zero stale bytes and exact FN/I30.')

def oracle(seed,failed,jbase,hdr,old_n,new_n,frag=False):
    state,kind,num,seq,par,pseq,items,old,new=hdr;assert kind==(55 if old_n==0 else 56) and len(items)==new_n+4 and state in (1,2)
    raw=failed.read_bytes();slot=jt.latest(failed,jbase)[2];sz=final_size(new_n)
    assert struct.unpack_from('<QQI',raw,jbase+slot*B+108)==(sz,sz-len(DATA),len(DATA))
    v=a.RawVolume(seed);onum,disks=old_mapping(v,old_n,frag);assert onum==num;cand=select(v,disks,new_n);all_disks=disks+cand
    target=v.location(num);parent=v.location(par);dirty=v.location(3);bits=[v.bit_location(x) for x in cand];bitmap=bits[0]//B*B
    plan=[dirty//B*B]+[x*B for x in all_disks]+[bitmap,target//B*B,parent//B*B];bi,ti,pi=new_n+1,new_n+2,new_n+3
    assert [x[0] for x in items]==plan and len(set(plan))==new_n+4 and all(x//B*B==bitmap for x in bits)
    for d,pic in zip(plan,old):assert v.raw[d:d+B]==pic
    data,_=expected(old_n,new_n,'pwrite',frag);assert b''.join(new[1:bi])==data
    for i in range(old_n+1,new_n+1):assert any(old[i])
    bm=bytearray(old[bi]);
    for lcn,at in zip(cand,bits):assert not bm[at%B]&(1<<(lcn%8));bm[at%B]|=1<<(lcn%8)
    assert new[bi]==bm
    oldrec=rt.decoded(old[ti],target%B,v.rs);rec=rt.decoded(new[ti],target%B,v.rs);assert struct.unpack_from('<HH',rec,16)==(seq,1)
    _,oa=a.get_attr(oldrec,0x80);_,na=a.get_attr(rec,0x80);assert struct.unpack_from('<QQQ',na,40)==(new_n*B,sz,sz)
    assert a.runlist(na)==many.canonical(all_disks) and struct.unpack_from('<H',oa,14)==struct.unpack_from('<H',na,14)
    if not old_n:osz,ovo=struct.unpack_from('<IH',oa,16);assert oa[8]==0 and oa[ovo:ovo+osz]==b'base'
    at,kl=rt.attr_value(rec,0x30);key=rec[at:at+kl];assert struct.unpack_from('<QQ',key,40)==(new_n*B,sz) and struct.unpack_from('<Q',key,0)[0]==par|(pseq<<48)
    si_at,_=rt.attr_value(rec,0x10);assert rec[si_at+8:si_at+24]==key[16:32];a.key_in_parent(rt.decoded(new[pi],parent%B,v.rs),num,seq,key)
    for i,where in [(ti,target),(pi,parent)]:off=where%B;assert new[i][:off]==old[i][:off] and new[i][off+v.rs:]==old[i][off+v.rs:]
    exp=bytearray(old[0]);rt.dirty(exp,dirty%B,v.rs);assert exp==new[0]
    print('Independent direct/extend oracle exact old resident/mapped source, all initialized bytes, contiguous multi-bit native bitmap update, mapping and metadata.')
    return plan

def alias(root,label,seed,base,lcn):return bulk.alias(root,label,seed,base,lcn)
def refuse(root,seed,old,new,frag):
    v=a.RawVolume(seed);num,disks=old_mapping(v,old,frag);cand=select(v,disks,new)
    cases=[('new-first',cand[0]),('new-last',cand[-1]),('volume-bitmap',v.bit_location(cand[0])//B)]+([('old-data',disks[-1])] if old else [])
    for label,lcn in cases:
        img=alias(root,'alias-'+label,seed,seed,lcn);before=vm.sha(img);guest('refuse',img,old,new,frag);assert vm.sha(img)==before;print('Preflight',label,'owner alias refused SHA-identically.')
    if old:
        _,img=jt.new_guest_dir(root,'false-old-bit',seed);at=v.bit_location(disks[0]);a.write_patch(img,at,bytes([v.raw[at]&~(1<<(disks[0]%8))]));before=vm.sha(img);guest('refuse',img,old,new,frag);assert vm.sha(img)==before;print('False old data bit refused SHA-identically.')
    for name,record in [('dirty',3),('target',num),('parent',rt.inode(seed,'sandbox'))]:
        img=own.bad_claim(root,'mft-alias-'+name,seed,seed,record);before=vm.sha(img);guest('refuse',img,old,new,frag);assert vm.sha(img)==before;print('Touched MFT alias',name,'refused SHA-identically.')

def corrupt(root,pending,jbase,old_n,new_n,frag,i):
    _,img=jt.new_guest_dir(root,'dishonest-'+str(i),pending);raw=img.read_bytes();_,state,slot=jt.latest(img,jbase);assert state==1
    h=bytearray(raw[jbase+slot*B:jbase+(slot+1)*B]);count=struct.unpack_from('<I',h,68)[0];assert count==new_n+4
    at=jbase+(2+count+i)*B;data=bytearray(raw[at:at+B]);data[-1]^=0x40;struct.pack_into('<I',h,128+i*16+12,jt.crc32c(data));struct.pack_into('<I',h,B-4,jt.crc32c(h[:-4]))
    a.write_patch(img,at,data);a.write_patch(img,jbase+slot*B,h);before=vm.sha(img);guest('recovery-refuse',img,old_n,new_n,frag);assert vm.sha(img)==before;print('CRC-valid dishonest new block',i,'refused SHA-identically.')

def faults(root,seed,old_n,new_n,jbase,frag,full):
    count=new_n+4;bl=jt.normalized(seed,jbase);order=list(range(count));commit=3*count+2;prefix=f'promote{old_n}-{new_n}'
    if full:
        d,img=jt.new_guest_dir(root,prefix+'-prep-fail',seed);guest('fail',img,old_n,new_n,frag,ct.ordinal_conf(d/'fault.conf',2*count+1),cut=True);assert jt.latest(img,jbase)[1]==0 and jt.normalized(img,jbase)==bl
        _,ok=jt.new_guest_dir(root,prefix+'-prep-recover',img);guest('recover-old',ok,old_n,new_n,frag);assert jt.normalized(ok,jbase)==bl;print('PREPARED publication failure leaves original image intact.')
    cases=[('target-'+str(i),2*count+2+i,1,i,False) for i in order] if full else []
    cases += [('commit',commit,1,count,False),('dirty-clear',commit+1,2,count,True)]
    if full:cases += [('clean-header',commit+2,2,count,True)]
    for label,ordinal,state,applied,committed in cases:
        d,img=jt.new_guest_dir(root,prefix+'-'+label,seed);guest('fail',img,old_n,new_n,frag,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True);hdr=ct.header(img,jbase);assert hdr[0]==state
        plan=oracle(seed,img,jbase,hdr,old_n,new_n,frag);old,new=hdr[-2:];pending=bl.copy()
        for i in order[:applied]:pending[plan[i]:plan[i]+B]=new[i]
        if label=='clean-header':pending[plan[0]:plan[0]+B]=old[0]
        assert jt.normalized(img,jbase)==pending,(label,'actual write prefix');expect=bl.copy()
        if committed:
            for i in order[1:]:expect[plan[i]:plan[i]+B]=new[i]
        src=img
        if full and label=='target-0':dirty_failure=img
        if full and label=='commit':
            commit_failure=img;commit_plan=plan
            d,interrupted=jt.new_guest_dir(root,prefix+'-rollback-bitmap',img);guest('recovery-fail',interrupted,old_n,new_n,frag,rt.config(d/'fault.conf',plan[new_n+1]//512),cut=True);assert jt.latest(interrupted,jbase)[1]==1
            for i in (new_n+2,new_n+3):pending[plan[i]:plan[i]+B]=old[i]
            assert jt.normalized(interrupted,jbase)==pending;src=interrupted
            _,torn=jt.new_guest_dir(root,prefix+'-torn',img)
            for i in order:a.write_patch(torn,plan[i],b''.join((old[i] if sec%2 else new[i])[sec*512:(sec+1)*512] for sec in range(8)))
            guest('recover-old',torn,old_n,new_n,frag);assert jt.normalized(torn,jbase)==bl;print('Exact mixed-sector promotion/extension old-overlay rollback.')
        _,ok=jt.new_guest_dir(root,prefix+'-'+label+'-recover',src);guest('recover-new' if committed else 'recover-old',ok,old_n,new_n,frag)
        assert jt.latest(ok,jbase)[1]==0 and jt.normalized(ok,jbase)==expect;print('Exact',prefix,'whole-volume','finalization' if committed else 'rollback','after',label)
    if full:
        for i in (new_n,new_n+1):corrupt(root,dirty_failure,jbase,old_n,new_n,frag,i)
        # A CRC-valid legacy-kind claim cannot widen the old source
        # geometry: kind46 strictly requires a 1..4-cluster mapped FILE.
        _,bad=jt.new_guest_dir(root,'forged-legacy-kind',dirty_failure);raw=bad.read_bytes();_,state,slot=jt.latest(bad,jbase);assert state==1
        h=bytearray(raw[jbase+slot*B:jbase+(slot+1)*B]);struct.pack_into('<I',h,104,46);struct.pack_into('<I',h,B-4,jt.crc32c(h[:-4]));a.write_patch(bad,jbase+slot*B,h)
        before=vm.sha(bad);guest('recovery-refuse',bad,old_n,new_n,frag);assert vm.sha(bad)==before
        print('CRC-valid forged legacy growth kind refused SHA-identically.')
        for i in (1,new_n,new_n+1,new_n+2):
            bad=alias(root,'pending-owner-'+str(i),commit_failure,seed,commit_plan[i]//B);before=vm.sha(bad);guest('recovery-refuse',bad,old_n,new_n,frag);assert vm.sha(bad)==before;print('Pending owner alias',i,'refused SHA-identically.')
        refuse(root,seed,old_n,new_n,frag)
    print('PROMOTE_FAULT_SUITE=PASS',prefix)

def main():
    p=argparse.ArgumentParser();p.add_argument('--smoke-only',action='store_true');p.add_argument('--keep',action='store_true');opts=p.parse_args()
    if os.geteuid()==0:raise RuntimeError('No host root')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    root=pathlib.Path(tempfile.mkdtemp(prefix='promote-suite-',dir=vm.TMP));print('Private resident promotion and large extension suite',root,flush=True);passed=False
    try:
        clean,jbase=a.prepare(root);before=vm.sha(clean);staged={};grown={}
        for new,mode in [(2,'truncate'),(5,'append'),(5,'pwrite'),(8,'newfile'),(11,'pwrite'),(12,'pwrite')]:
            seed=stale_seed(root,f'promo-stale-{new}-{mode}',clean,0,new);staged[(0,new,mode,False)]=seed
            _,img=jt.new_guest_dir(root,f'promo-success-{new}-{mode}',seed);guest(mode,img,0,new);success(seed,img,0,new,mode)
            if mode=='pwrite':grown[new]=img
        # Native-independent fragmented old mapping via previously validated
        # resident one-cluster, 2-cluster and kind46 prefix grow.
        _,one=jt.new_guest_dir(root,'frag-one',clean);a.guest('success',one);a.native_bytes(one,clean)
        _,twoimg=jt.new_guest_dir(root,'frag-two',one);two.guest('success',twoimg);two.success(one,twoimg,'success')
        _,frag8=jt.new_guest_dir(root,'frag-8',twoimg);bulk.guest('pwrite',frag8,2,8);bulk.success(twoimg,frag8,2,8,'pwrite')
        for old,new,mode,frag,seed in [(5,8,'pwrite',False,grown[5]),(8,12,'append',True,frag8),(11,12,'truncate',False,grown[11]),(8,12,'pwrite',True,frag8)]:
            staged_seed=stale_seed(root,f'extend-stale-{old}-{new}-{mode}',seed,old,new,frag);staged[(old,new,mode,frag)]=staged_seed
            _,img=jt.new_guest_dir(root,f'extend-success-{old}-{new}-{mode}',staged_seed);guest(mode,img,old,new,frag);success(staged_seed,img,old,new,mode,frag)
        print('PROMOTE_SMOKE=PASS direct resident/newfile 2..12 and existing large map extensions to cap.')
        if not opts.smoke_only:
            for old,new,mode,frag,full in [(0,2,'truncate',False,False),(0,12,'pwrite',False,True),(5,8,'pwrite',False,False),(8,12,'pwrite',True,True)]:
                phase=root/f'faults-{old}-{new}';phase.mkdir();faults(phase,staged[(old,new,mode,frag)],old,new,jbase,frag,full)
                if not opts.keep:shutil.rmtree(phase)
        assert vm.sha(clean)==before;passed=True
    finally:
        if passed and not opts.keep:shutil.rmtree(root)
        else:print('Preserved disposable fixture',root,flush=True)
if __name__=='__main__':main()
