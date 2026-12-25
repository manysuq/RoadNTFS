#!/usr/bin/env python3
"""Atomic closed nonresident unlink in existing allocated $I30 leaf, 1..2 clusters.
Synthetic image clones only; native and independently parsed raw checks.
"""
import argparse, importlib.util, pathlib, os, shutil, struct, tempfile
import run as vm

def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
un=load('unlink-many-test');ic=load('index-create-test');a=un.a;jt,rt,ct=a.jt,a.rt,a.ct;mapped=un.mapped
B=a.B;DIR='wideindex';OTHER='reserve/crosslink-src'
def name(n):return f'entry-{n+4:03d}'
def target(n):return DIR+'/'+name(n)
def original(n):return bytes((i*17+n*23)%251+1 for i in range(4096 if n==1 else 4105))
def guest(mode,img,n,cfg=None,cut=False):
    d=img.parent;arc=vm.initramfs(f'index-nr-{mode}-{n}',d);log=d/f'{mode}-{n}.log'
    vm.qemu(arc,[img],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    assert ('JOURNAL_POWER_CUT_READY' if cut else 'INDEX_NR_GUEST=PASS') in log.read_text()
    vm.persist(log,f'index-nr-{mode}-{n}')

def find_leaf(vol,n):
    par=rt.inode(vol.img,DIR);rec=vol.record(par);_,root=a.get_attr(rec,0x90,'$I30');_,alloc=a.get_attr(rec,0xa0,'$I30');_,bitmap=a.get_attr(rec,0xb0,'$I30')
    def val(a0):s,o=struct.unpack_from('<IH',a0,16);return a0[o:o+s]
    bits=val(bitmap);runs=a.runlist(alloc);node=val(root);head=16;visited=[];want=name(n).upper()
    while True:
        _,_,_,internal,entries=ic.node_entries(node,head)
        if not internal:
            entries0=[e for e in entries if e[4] is not None];assert len(entries0)>1
            found=[e for e in entries0 if e[4].upper()==want];assert len(found)==1 and visited
            return par,visited[-1],disk,found[0]
        choose=None
        for at,l,ref,key,nm,child in entries:
            assert nm is None or nm.upper()!=want,'target an internal separator, not ordinary leaf'
            if nm is None or nm.upper()>want:choose=child;break
        assert choose is not None and choose not in visited and bits[choose//8]&(1<<(choose%8))
        visited.append(choose);disk=a.stream_location(runs,choose*B);node=ic.decode(vol.raw[disk:disk+B],b'INDX');head=24
        assert struct.unpack_from('<Q',node,16)[0]==choose

def new_leaf(old,vcn,entry):
    node=ic.decode(old,b'INDX');assert struct.unpack_from('<Q',node,16)[0]==vcn
    _,used,allocated,internal,entries=ic.node_entries(node,24);assert not internal
    assert entry in entries;at,l,*_=entry;nu=used-l
    node[24+at:24+nu]=node[24+at+l:24+used];node[24+nu:24+used]=bytes(l);struct.pack_into('<I',node,28,nu)
    return rt.seal(node)

def oracle(seed,failed,base,hdr,n,expected_kind=43,slot=None):
    state,kind,num,seq,par,pseq,items,old,new=hdr;assert kind==expected_kind and len(items)==n+5 and state in (1,2)
    raw=failed.read_bytes();slot=jt.latest(failed,base)[2] if slot is None else slot;assert struct.unpack_from('<QQI',raw,base+slot*B+108)==(0,0,0)
    vol=a.RawVolume(seed);parent,vcn,leaf,entry=find_leaf(vol,n);assert parent==par and num==rt.inode(seed,target(n))
    disks,sz,_=mapped.mapping_info(vol,num,n);assert sz==len(original(n))
    tm=vol.location(num);dm=vol.location(3);mb=a.stream_location(vol.mftbits,num//8);vb=[vol.bit_location(x) for x in disks];vblock=vb[0]//B*B
    plan=[dm//B*B,leaf,tm//B*B,mb//B*B,vblock]+[x*B for x in disks]
    assert all(x//B*B==vblock for x in vb) and len(set(plan))==n+5 and [x[0] for x in items]==plan
    for disk,picture in zip(plan,old):assert vol.raw[disk:disk+B]==picture
    assert old[5:]==new[5:]
    for i in range(5,len(plan)):assert raw[plan[i]:plan[i]+B]==old[i]
    r0=rt.decoded(old[2],tm%B,vol.rs);r1=rt.decoded(new[2],tm%B,vol.rs);key=un.verify_records(r0,r1,num,par)
    assert key==(entry[2],entry[3]) and key[0]==num|(seq<<48)
    assert struct.unpack_from('<Q',key[1],0)[0]==par|(pseq<<48);assert new[1]==new_leaf(old[1],vcn,entry)
    off=tm%B;assert new[2][:off]==old[2][:off] and new[2][off+vol.rs:]==old[2][off+vol.rs:]
    exp=bytearray(old[3]);assert exp[mb%B]&(1<<(num%8));exp[mb%B]&=~(1<<(num%8));assert new[3]==exp
    exp=bytearray(old[4]);
    for at,lcn in zip(vb,disks):assert exp[at%B]&(1<<(lcn%8));exp[at%B]&=~(1<<(lcn%8))
    assert new[4]==exp
    exp=bytearray(old[0]);rt.dirty(exp,dm%B,vol.rs);assert new[0]==exp
    print('Independent indexed unlink exact INDX key removal, FILE retirement, both allocation bitmaps, preserved data witnesses and dirty block.')
    return plan

def success(seed,img,n,other=None):
    old=a.RawVolume(seed);new=a.RawVolume(img);num=rt.inode(seed,target(n));par,vcn,disk,entry=find_leaf(old,n)
    assert old.record(par)==new.record(par) and new.raw[disk:disk+B]==new_leaf(old.raw[disk:disk+B],vcn,entry)
    key=un.verify_records(old.record(num),new.record(num),num,par);assert key==(entry[2],entry[3])
    disks,sz,_=mapped.mapping_info(old,num,n);assert sz==len(original(n));assert vm.run('ntfscat',seed,'/'+target(n),capture_output=True).stdout==original(n)
    assert __import__('subprocess').run(['ntfscat',str(img),'/'+target(n)],capture_output=True).returncode!=0
    sibling=3-n if other is None else other
    assert vm.run('ntfscat',img,'/'+target(sibling),capture_output=True).stdout==original(sibling)
    mb=a.stream_location(old.mftbits,num//8);assert old.raw[mb]&(1<<(num%8)) and not new.raw[mb]&(1<<(num%8))
    assert [i for i in range(old.total) if old.bit(i)!=new.bit(i)]==sorted(disks)
    for lcn in disks:new.assert_free(lcn);assert new.raw[lcn*B:(lcn+1)*B]==old.raw[lcn*B:(lcn+1)*B]
    vm.run('ntfsfix','-n',img);print('Independent success',n,'old',disks,'exact INDX leaf',vcn,'MFT retirement and both bitmaps, data unchanged.')

def alias(root,label,seed,base,lcn):
    _,img=jt.new_guest_dir(root,label,seed);v=a.RawVolume(base);num=rt.inode(base,OTHER);rec=v.record(num);off,attr=a.get_attr(rec,0x80)
    a.replace_raw_runlist(img,v.location(num),rec,off,attr,a.encode_runs([(0,lcn,1)]));return img

def refuse(root,seed,n):
    v=a.RawVolume(seed);num=rt.inode(seed,target(n));par,vcn,leaf,entry=find_leaf(v,n);disks,_,_=mapped.mapping_info(v,num,n)
    mb=a.stream_location(v.mftbits,num//8);vb=v.bit_location(disks[0]);
    for label,lcn in [('index',leaf//B),('data',disks[-1]),('mftbitmap',mb//B),('volbitmap',vb//B),('dirty',v.location(3)//B),('target',v.location(num)//B)]:
        img=alias(root,'alias-'+label,seed,seed,lcn);before=vm.sha(img);guest('refuse',img,n);assert vm.sha(img)==before
        print('Preflight',label,'alias refused SHA-identically.')
    for label,at,bit in [('mft',mb,num),('volume',vb,disks[0])]:
        _,img=jt.new_guest_dir(root,'false-'+label,seed);a.write_patch(img,at,bytes([v.raw[at]&~(1<<(bit%8))]));before=vm.sha(img);guest('refuse',img,n);assert vm.sha(img)==before
        print('Preflight false allocation',label,'refused SHA-identically.')
    # Native EA values are not generally interpreted or mutated. Only the
    # exact ordinary POSIX tuple is recognized for closed deletion.
    rec=v.record(num)
    for label,typ,delta in [('EA-need',0xd0,2),('EA-unknown-name',0xe0,8),('EA-wrong-mode',0xe0,56)]:
        _,img=jt.new_guest_dir(root,label,seed);r=bytearray(rec);off,attr=a.get_attr(r,typ);vo=struct.unpack_from('<H',attr,20)[0]
        at=off+vo+delta;r[at]^=0x40 if label=='EA-wrong-mode' else 1
        a.write_patch(img,v.location(num),rt.seal(r));before=vm.sha(img);guest('refuse',img,n);assert vm.sha(img)==before
        print('Preflight malformed resident native',label,'refused SHA-identically.')


def corrupt(root,pending,jbase,n,i):
    _,img=jt.new_guest_dir(root,'dishonest-'+str(i),pending);raw=img.read_bytes();_,state,slot=jt.latest(img,jbase);assert state==1
    h=bytearray(raw[jbase+slot*B:jbase+(slot+1)*B]);count=struct.unpack_from('<I',h,68)[0];assert count==n+5
    at=jbase+(2+count+i)*B;data=bytearray(raw[at:at+B]);data[-1]^=0x40;struct.pack_into('<I',h,128+i*16+12,jt.crc32c(data));struct.pack_into('<I',h,B-4,jt.crc32c(h[:-4]))
    a.write_patch(img,at,data);a.write_patch(img,jbase+slot*B,h);before=vm.sha(img);guest('recovery-refuse',img,n);assert vm.sha(img)==before
    print('CRC-valid dishonest new block',i,'refused SHA-identically.')

def faults(root,seed,n,jbase,full):
    count=n+5;bl=jt.normalized(seed,jbase);order=list(range(5));commit=2*count+7;prefix=f'indexed-unlink{n}'
    if full:
        d,img=jt.new_guest_dir(root,prefix+'-prep-fail',seed);guest('fail',img,n,ct.ordinal_conf(d/'fault.conf',2*count+1),cut=True);assert jt.latest(img,jbase)[1]==0 and jt.normalized(img,jbase)==bl
        _,ok=jt.new_guest_dir(root,prefix+'-prep-recover',img);guest('recover-old',ok,n);assert jt.normalized(ok,jbase)==bl
        print('Exact unchanged image and name on PREPARED publication failure.')
    cases=[('target-'+str(i),2*count+2+i,1,i,False) for i in order] if full else []
    cases += [('commit',commit,1,5,False),('dirty-clear',commit+1,2,5,True)]
    if full:cases += [('clean-header',commit+2,2,5,True)]
    for label,ordinal,state,applied,committed in cases:
        d,img=jt.new_guest_dir(root,prefix+'-'+label,seed);guest('fail',img,n,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
        hdr=ct.header(img,jbase);assert hdr[0]==state;plan=oracle(seed,img,jbase,hdr,n);old,new=hdr[-2:];pending=bl.copy()
        for i in order[:applied]:pending[plan[i]:plan[i]+B]=new[i]
        if label=='clean-header':pending[plan[0]:plan[0]+B]=old[0]
        assert jt.normalized(img,jbase)==pending,(label,'actual write prefix');expected=bl.copy()
        if committed:
            for i in order[1:]:expected[plan[i]:plan[i]+B]=new[i]
        src=img
        if full and label=='target-0':dirty_failure=img
        if full and label=='commit':
            commit_failure=img;commit_plan=plan
            d,interrupted=jt.new_guest_dir(root,prefix+'-undo-target',img);guest('recovery-fail',interrupted,n,rt.config(d/'fault.conf',plan[2]//512),cut=True);assert jt.latest(interrupted,jbase)[1]==1
            for i in (4,3):pending[plan[i]:plan[i]+B]=old[i]
            assert jt.normalized(interrupted,jbase)==pending;src=interrupted
        _,ok=jt.new_guest_dir(root,prefix+'-'+label+'-recover',src);guest('recover-new' if committed else 'recover-old',ok,n)
        assert jt.latest(ok,jbase)[1]==0 and jt.normalized(ok,jbase)==expected;print('Exact whole-volume',prefix,'finalization' if committed else 'rollback','after',label)
    if full:
        for i in (1,3,4,5):corrupt(root,dirty_failure,jbase,n,i)
        _,bad=jt.new_guest_dir(root,'changed-live-witness',commit_failure);at=commit_plan[5]+123;raw=bad.read_bytes();a.write_patch(bad,at,bytes([raw[at]^0x40]));before=vm.sha(bad);guest('recovery-refuse',bad,n);assert vm.sha(bad)==before
        print('Changed immutable live data witness refused SHA-identically.')
        for i in (1,3,4,5):
            bad=alias(root,'pending-owner-alias-'+str(i),commit_failure,seed,commit_plan[i]//B);before=vm.sha(bad);guest('recovery-refuse',bad,n);assert vm.sha(bad)==before;print('Pending physical owner alias',i,'refused SHA-identically.')
        refuse(root,seed,n)
    print('INDEX_NR_FAULT_SUITE=PASS',prefix)

def boundaries(root,seed,jbase):
    n=2;count=n+5;bl=jt.normalized(seed,jbase)
    d,pending=jt.new_guest_dir(root,'mixed-sector-commit',seed);guest('fail',pending,n,ct.ordinal_conf(d/'fault.conf',2*count+7),cut=True)
    hdr=ct.header(pending,jbase);assert hdr[0]==1;plan=oracle(seed,pending,jbase,hdr,n);old,new=hdr[-2:]
    _,torn=jt.new_guest_dir(root,'mixed-sector-undo',pending)
    for i in range(5):
        data=b''.join((old[i] if sec%2 else new[i])[sec*512:(sec+1)*512] for sec in range(8))
        a.write_patch(torn,plan[i],data)
    guest('recover-old',torn,n);assert jt.latest(torn,jbase)[1]==0 and jt.normalized(torn,jbase)==bl
    print('Exact indexed deletion recovery from mixed old/new sectors in all five mutable blocks (INDX, FILE, both bitmaps and dirty).')
    v=a.RawVolume(seed);par=rt.inode(seed,DIR);rec=v.record(par);_,rootval=a.get_attr(rec,0x90,'$I30');sz,off=struct.unpack_from('<IH',rootval,16)
    _,_,_,internal,entries=ic.node_entries(rootval[off:off+sz],16);assert internal and any(e[4]=='entry-018' for e in entries)
    assert vm.run('ntfscat',seed,'/wideindex/entry-018',capture_output=True).stdout==bytes((i*17+3*23)%251+1 for i in range(4096))
    _,img=jt.new_guest_dir(root,'valid-separator-refusal',seed);before=vm.sha(img);guest('refuse-separator',img,1);assert vm.sha(img)==before
    print('Valid mapped internal separator unlink refused, all name/data/image bytes unchanged.')

def prepare_wide(root,seed):
    n=2;v=a.RawVolume(seed);num=rt.inode(seed,target(n));disks,sz,_=mapped.mapping_info(v,num,n);assert sz==len(original(n))
    old=disks[-1];block=v.bit_location(disks[0])//B
    # Copy the second initialized cluster to a proven unowned/free physical
    # location whose native allocation bit occupies a different bitmap block.
    candidate=next(i for i in range(16,v.total-1) if not v.bit(i) and v.bit_location(i)//B!=block)
    v.assert_free(candidate);old_at=v.bit_location(old);new_at=v.bit_location(candidate);assert old_at!=new_at
    a.write_patch(seed,candidate*B,v.raw[old*B:(old+1)*B]);a.write_patch(seed,old_at,bytes([v.raw[old_at]&~(1<<(old%8))]));a.write_patch(seed,new_at,bytes([v.raw[new_at]|(1<<(candidate%8))]))
    rec=v.record(num);off,attr=a.get_attr(rec,0x80);ro=struct.unpack_from('<H',attr,32)[0];assert ro==64
    encoded=a.encode_runs(un.many.canonical([disks[0],candidate]));new_len=(ro+len(encoded)+7)//8*8
    new_attr=bytearray(new_len);new_attr[:ro]=attr[:ro];struct.pack_into('<I',new_attr,4,new_len);new_attr[ro:ro+len(encoded)]=encoded
    used=struct.unpack_from('<I',rec,24)[0];old_end=off+len(attr);new_used=used-len(attr)+new_len;assert new_used<=len(rec)
    nr=bytearray(rec);nr[off:off+new_len]=new_attr;nr[off+new_len:new_used]=rec[old_end:used];struct.pack_into('<I',nr,24,new_used)
    if new_used<used:nr[new_used:used]=bytes(used-new_used)
    a.write_patch(seed,v.location(num),rt.seal(nr));w=a.RawVolume(seed);actual,size,_=mapped.mapping_info(w,num,2);assert actual==[disks[0],candidate] and size==sz
    assert w.bit_location(actual[0])//B!=w.bit_location(actual[1])//B
    assert vm.run('ntfscat',seed,'/'+target(n),capture_output=True).stdout==original(n);vm.run('ntfsfix','-n',seed)
    print('Valid relocated synthetic mapped leaf spans two native volume bitmap blocks:',actual)

def main():
    p=argparse.ArgumentParser();p.add_argument('--smoke-only',action='store_true');p.add_argument('--keep',action='store_true');p.add_argument('--boundaries-only',action='store_true');p.add_argument('--wide-only',action='store_true');opts=p.parse_args()
    if os.geteuid()==0:raise RuntimeError('No host root')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    root=pathlib.Path(tempfile.mkdtemp(prefix='index-nr-suite-',dir=vm.TMP));print('Private indexed nonresident unlink suite',root,flush=True);passed=False
    try:
        d=root/'native';d.mkdir();seed=d/'volume.img';vm.format_image(seed,(256 if opts.wide_only else 64)*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-nr-prep',d),[seed],log,writable=True);assert 'INDEX_NR_PREP=PASS' in log.read_text()
        if opts.wide_only:prepare_wide(root,seed)
        original_sha=vm.sha(seed);v=a.RawVolume(seed)
        for n in (1,2):
            par,vcn,leaf,entry=find_leaf(v,n);num=rt.inode(seed,target(n));ds,size,_=mapped.mapping_info(v,num,n);assert size==len(original(n));assert vm.run('ntfscat',seed,'/'+target(n),capture_output=True).stdout==original(n)
            print('Native source',target(n),'leaf VCN',vcn,'data',ds,'MFT number',num)
        runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1]
        _,clean=jt.new_guest_dir(root,'clean',seed);guest('init',clean,1);bl=vm.sha(clean)
        if opts.wide_only:
            _,img=jt.new_guest_dir(root,'valid-wide-refusal',clean);before=vm.sha(img);guest('refuse-wide',img,2);assert vm.sha(img)==before
            print('Valid allocated-index multi-bitmap deletion refused EOPNOTSUPP, complete image and named data unchanged.')
        elif not opts.boundaries_only:
            for n in (1,2):
                _,img=jt.new_guest_dir(root,'success-'+str(n),clean);guest('success',img,n);success(clean,img,n)
            print('INDEX_NR_SMOKE=PASS 1/2 clusters, allocated leaf exact membership/native statfs/remount.')
            if not opts.smoke_only:
                for n in (1,2):faults(root,clean,n,jbase,n==2)
        if not opts.smoke_only and not opts.wide_only:boundaries(root,clean,jbase)
        assert vm.sha(clean)==bl and vm.sha(seed)==original_sha;passed=True
    finally:
        if passed and not opts.keep:shutil.rmtree(root)
        else:print('Preserved disposable fixture',root,flush=True)
if __name__=='__main__':main()
