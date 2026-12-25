#!/usr/bin/env python3
"""Actual ordered allocation-batch faults: no serial-prefix assumption.
Only private regular disposable guest images, with prior exact independent oracles.
"""
import argparse, importlib.util, os, pathlib, shutil, tempfile
import run as vm

def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
promo=load('promote-test');bulk=promo.bulk;life=load('large-life-test');a=promo.a;jt,rt,ct=promo.jt,promo.rt,promo.ct;B=a.B

# Rare TCG/kernel boot failures are not driver results. Retry only when
# *no* guest test/module ran and all private image SHAs remain unchanged.
# Retain the original panic log; never retry a filesystem or post-load error.
original_qemu=vm.qemu
def qemu_preboot_retry(archive,paths,log,**kwargs):
    hashes=[vm.sha(p) for p in paths]
    for attempt in range(3):
        try:return original_qemu(archive,paths,log,**kwargs)
        except RuntimeError:
            if not log.is_file():raise
            out=log.read_text(errors='replace')
            if (attempt==2 or 'Kernel panic' not in out or 'PASS:' in out or 'loading out-of-tree module' in out
                or not any(line.rstrip().endswith('Modules linked in:') for line in out.splitlines())
                or [vm.sha(p) for p in paths]!=hashes):raise
            vm.persist(log,'unrelated-preboot-panic')
            print('RETRY_PREBOOT_ONLY all image SHAs unchanged, no test/module loaded',flush=True)
            log.unlink()
vm.qemu=qemu_preboot_retry

def disk_guard():
    if shutil.disk_usage(vm.TMP).free<4*1024**3:raise RuntimeError('Less than 4 GiB free; stop heavy guest tests')

def option(on):
    if on:os.environ['RNTFS_BATCH_ALLOC_TEST']='1'
    else:os.environ.pop('RNTFS_BATCH_ALLOC_TEST',None)

def geometry(seed,disks,changed):
    v=a.RawVolume(seed);num=rt.inode(seed,a.TARGET);parent=rt.inode(seed,'sandbox');bits=[v.bit_location(x)//B*B for x in changed]
    assert bits and len(set(bits))==1
    p=[v.location(3)//B*B]+[x*B for x in disks]+[bits[0],v.location(num)//B*B,v.location(parent)//B*B]
    assert len(set(p))==len(p);return p

def check_pending(seed,img,jbase,hdr,plan,prior,current,immutable):
    assert hdr[0]==1;old,new=hdr[-2:];bl=jt.normalized(seed,jbase);raw=jt.normalized(img,jbase);expected=bl.copy()
    assert [x[0] for x in hdr[6]]==plan
    for i,p in enumerate(plan):
        data=raw[p:p+B]
        if i in prior:assert data==new[i],('prior not durable',i)
        elif i in current:
            # A plugged group may complete neither serial prefix nor all;
            # every sector must still be a member of its checksummed pictures.
            for k in range(0,B,512):assert data[k:k+512] in (old[i][k:k+512],new[i][k:k+512]),('unexpected sector',i,k)
        else:assert data==old[i],('future phase modified',i)
        if i in immutable:assert data==old[i]==new[i],('immutable witness written',i)
        expected[p:p+B]=data
    assert raw==expected,'mutation outside verified targets'

def exercise(root,label,seed,jbase,plan,groups,fail,recover,oracle,immutable,full):
    before=vm.sha(seed);bl=jt.normalized(seed,jbase);count=len(plan);generation,state,clean_slot=jt.latest(seed,jbase);assert state==0
    # Physical target sector filters, never infer partition of merged writes
    # from ordinal. Failed payload/header must not mutate volume targets.
    cases=[]
    if full:cases += [('old-log-payload',jbase+2*B,None),('new-log-payload',jbase+(2+count)*B,None)]
    cases += [('prepared',jbase+(1-clean_slot)*B,None)]
    for gi,g in enumerate(groups):
        for i in ([g[0],g[-1]] if full and len(g)>1 else [g[0]]):cases.append((f'phase-{gi}-target-{i}',plan[i],gi))
    cases.append(('committed',jbase+clean_slot*B,len(groups)))
    for name,physical,phase in cases:
        disk_guard()
        d,img=jt.new_guest_dir(root,label+'-'+name,seed);cfg=rt.config(d/'fault.conf',physical//512)
        option(True);fail(img,cfg);option(False)
        if phase is None:assert jt.latest(img,jbase)[1]==0 and jt.normalized(img,jbase)==bl
        else:
            hdr=ct.header(img,jbase);assert oracle(seed,img,jbase,hdr)==plan
            prior=[x for g in groups[:phase] for x in g];current=groups[phase] if phase<len(groups) else []
            check_pending(seed,img,jbase,hdr,plan,prior,current,immutable)
        _,ok=jt.new_guest_dir(root,label+'-'+name+'-serial-recover',img);recover(ok);assert jt.latest(ok,jbase)[1]==0 and jt.normalized(ok,jbase)==bl
        if name=='committed' and full:
            # Synthetic mixed sectors across every mutable target; recovery
            # under the explicit *serial* mode must independently reconstruct.
            _,torn=jt.new_guest_dir(root,label+'-mixed-sectors',img);old,new=hdr[-2:]
            for i,p in enumerate(plan):
                if i not in immutable:a.write_patch(torn,p,b''.join((new[i] if sec%2 else old[i])[sec*512:(sec+1)*512] for sec in range(8)))
            option(False);recover(torn);assert jt.normalized(torn,jbase)==bl and jt.latest(torn,jbase)[1]==0;print('BATCH_MIXED_RECOVERY=PASS',label,flush=True)
        print('BATCH_FAULT=PASS',label,name,'exact ordered phases and whole-volume serial recovery',flush=True)
        shutil.rmtree(d);shutil.rmtree(ok.parent)
        if name=='committed' and full:shutil.rmtree(torn.parent)
    assert vm.sha(seed)==before

def main():
    p=argparse.ArgumentParser();p.add_argument('--smoke-only',action='store_true');p.add_argument('--quick',action='store_true');p.add_argument('--keep',action='store_true');o=p.parse_args()
    if os.geteuid()==0:raise RuntimeError('No host root')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2');option(False)
    disk_guard();root=pathlib.Path(tempfile.mkdtemp(prefix='batch-phase-',dir=vm.TMP));passed=False
    try:
        clean,jbase=a.prepare(root);_,one=jt.new_guest_dir(root,'one',clean);a.guest('success',one);a.native_bytes(one,clean)
        _,two=jt.new_guest_dir(root,'two',one);promo.two.guest('success',two);promo.two.success(one,two,'success')
        _,eight=jt.new_guest_dir(root,'eight',two);bulk.guest('pwrite',eight,2,8);bulk.success(two,eight,2,8,'pwrite')
        first=bulk.stale_seed(root,'bulk-stale',one,1,12);resident=promo.stale_seed(root,'resident-stale',clean,0,12);extended=promo.stale_seed(root,'extend-stale',eight,8,12,True)
        option(True)
        _,big=jt.new_guest_dir(root,'bulk-batch-success',first);bulk.guest('pwrite',big,1,12);bulk.success(first,big,1,12,'pwrite')
        for src,old,frag in [(resident,0,False),(extended,8,True)]:
            _,img=jt.new_guest_dir(root,'promote-batch-success-'+str(old),src);promo.guest('pwrite',img,old,12,frag);promo.success(src,img,old,12,'pwrite',frag)
        _,img=jt.new_guest_dir(root,'newfile-batch-success',resident);promo.guest('newfile',img,0,12);promo.success(resident,img,0,12,'newfile')
        for mode,keep in [('same',12),('append',12),('tail',6),('zero-trunc',1)]:
            _,img=jt.new_guest_dir(root,'lifecycle-batch-'+mode,big);life.guest(mode,img,1,12,keep);life.success(big,img,1,12,keep,mode)
        option(False);print('BATCH_SMOKE=PASS',flush=True)
        if not o.smoke_only:
            growths=[('bulk46',first,1,False),('promote55',resident,0,False),('extend56',extended,8,True)]
            for label,seed,old,frag in growths:
                v=a.RawVolume(seed);_,disks=promo.old_mapping(v,old,frag) if old!=1 else (None,bulk.mapped.mapping_info(v,rt.inode(seed,a.TARGET),old)[0]);cand=promo.select(v,disks,12);plan=geometry(seed,disks+cand,cand)
                if label=='bulk46':
                    fail=lambda img,cfg:bulk.guest('fail',img,1,12,cfg,cut=True)
                    rec=lambda img:bulk.guest('recover-old',img,1,12)
                    oracle=lambda seed,img,j,h:bulk.oracle(seed,img,j,h,1,12)
                else:
                    fail=lambda img,cfg:promo.guest('fail',img,old,12,frag,cfg,cut=True)
                    rec=lambda img:promo.guest('recover-old',img,old,12,frag)
                    oracle=lambda seed,img,j,h:promo.oracle(seed,img,j,h,old,12,frag)
                exercise(root,label,seed,jbase,plan,[[0],list(range(1,13)),[13],[14,15]],fail,rec,oracle,set(),not o.quick)
            for mode,keep in [('same',12),('tail',6),('zero',0)]:
                v=a.RawVolume(big);disks=bulk.mapped.mapping_info(v,rt.inode(big,a.TARGET),12)[0];plan=geometry(big,disks,disks[keep:] if keep<12 else disks[:1]);groups=[[0]]+([list(range(1,keep+1))] if keep else [])+[[14,15]]+([[13]] if keep<12 else []);immutable=set(range(keep+1,13))|({13} if keep==12 else set());k=max(1,keep)
                exercise(root,'life-'+mode,big,jbase,plan,groups,lambda img,cfg:life.guest('fail-'+mode,img,1,12,k,cfg,cut=True),lambda img:life.guest('recover-old',img,1,12,k),lambda seed,img,j,h:life.oracle(seed,img,j,h,1,12,k,mode),immutable,not o.quick)
        passed=True;print('BATCH_PHASE_SUITE=PASS',flush=True)
    finally:
        option(False)
        if passed and not o.keep:shutil.rmtree(root)
        else:print('Preserved disposable fixture',root,flush=True)
if __name__=='__main__':main()
