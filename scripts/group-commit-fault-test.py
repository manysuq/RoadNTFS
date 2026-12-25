#!/usr/bin/env python3
"""Normal adjacent synchronous group success/cut/recovery and queue regressions."""
import importlib.util,os,pathlib,re,shutil,tempfile
import run as vm

def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p)
    m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
g=load('group-commit-bench');prior=load('fragment-write-fault-test')
f=g.f;jt,a,B,SIZE=f.jt,f.a,f.B,f.SIZE

def counters(s):
    return {k:int(re.search(r'^GROUP_'+k+r'=(\d+)\s*$',s,re.M).group(1)) for k in ('PAIRS','ATTEMPTED','COMMITTED','UNMERGED','SOLO')}

def exact_image(seed,img,jbase,want):
    v,n,ds,runs=f.layout_info(seed,f.oldbytes);w,nn,nd,rr=f.layout_info(img,want)
    assert n==nn and ds==nd and runs==rr
    assert all(v.bit(i)==w.bit(i) for i in range(v.total))
    expected=jt.normalized(seed,jbase)
    for i,d in enumerate(ds):expected[d*B:(d+1)*B]=want[i*B:(i+1)*B]
    assert jt.normalized(img,jbase)==expected
    native=vm.run('ntfscat',img,'/'+f.TARGET,capture_output=True).stdout;assert native==want
    vm.run('ntfsfix','-n',img)

def exact_prior_recover(root,tag,img,seed,jbase,prior_module,want=f.oldbytes):
    _,ok=jt.new_guest_dir(root,tag,img)
    g.guest('group-commit-recover-old' if want==f.oldbytes else 'group-commit-recover-new',ok,prior_module)
    assert jt.latest(ok,jbase)[1]==0;exact_image(seed,ok,jbase,want)
    return ok

def group_cuts(root,seed,jbase,layout,prior_module):
    before=vm.sha(seed);_,_,ds,_=f.layout_info(seed,f.oldbytes)
    gen,state,slot=jt.latest(seed,jbase);assert state==0
    cases=[('old-log',jbase+2*B,False),('prepared',jbase+(1-slot)*B,False)]
    cases.extend((f'target-{i}',ds[i]*B,True) for i in ((0,) if layout==1 else (0,16,31)))
    cases.append(('clean',jbase+slot*B,True))
    for label,off,pending in cases:
        g.guard();d,img=jt.new_guest_dir(root,f'failed-{layout}-{label}',seed)
        s=g.guest('group-commit-fail',img,cfg=jt.conf(d/'fault.conf',off//512),cut=True)
        assert 'PASS: actual combined 128 KiB transaction failed' in s
        assert 'PASS: both attempted synchronous writers return EIO' in s
        if pending:prior.check_pending(seed,img,jbase,complete=label=='clean')
        else:
            assert jt.latest(img,jbase)==(gen,state,slot)
            assert jt.normalized(img,jbase)==jt.normalized(seed,jbase)
        ok=exact_prior_recover(root,f'old-prior-{layout}-{label}',img,seed,jbase,prior_module)
        print('GROUP_COMMIT_FAULT=PASS',layout,label,'both EIO, actual combined transaction, exact previous module rollback',flush=True)
        if label=='clean' and layout==32:
            # Existing ordinary DATA recovery model: incomplete sectors in
            # one genuine grouped PREPARED history, interrupted rollback.
            _,mixed=jt.new_guest_dir(root,'group-mixed-sector',img)
            for i,lcn in enumerate(ds):
                old=f.oldbytes[i*B:(i+1)*B];new=f.firstbytes[i*B:(i+1)*B]
                data=b''.join((new if (s+i)%2 else old)[s*512:(s+1)*512] for s in range(8))
                a.write_patch(mixed,lcn*B,data)
            prior.check_pending(seed,mixed,jbase)
            md,interrupted=jt.new_guest_dir(root,'group-mixed-interrupted',mixed)
            f.guest('fragment-write-recovery-fail',interrupted,cfg=jt.conf(md/'fault.conf',ds[16]*B//512),cut=True)
            prior.check_pending(seed,interrupted,jbase)
            recovered=exact_prior_recover(root,'group-mixed-resume-prior',interrupted,seed,jbase,prior_module)
            print('GROUP_COMMIT_MIXED_REPEAT=PASS exact previous module recovery after interrupted original serial undo',flush=True)
            for x in (mixed,interrupted,recovered):shutil.rmtree(x.parent)
        shutil.rmtree(d);shutil.rmtree(ok.parent)
    assert vm.sha(seed)==before
    return len(cases)

def success_cut(root,seed,jbase,layout,prior_module):
    before=vm.sha(seed);d,img=jt.new_guest_dir(root,f'success-cut-{layout}',seed)
    s=g.guest('group-commit-success-cut',img,cut=True)
    assert 'BOTH_SYNCHRONOUS_PWRITE_SUCCEEDED' in s
    initial=jt.latest(seed,jbase)[0]
    assert jt.latest(img,jbase)[:2]==(initial+2,0),'actual one durable group, not two independent writes'
    exact_image(seed,img,jbase,f.firstbytes)
    ok=exact_prior_recover(root,f'success-cut-prior-new-{layout}',img,seed,jbase,prior_module,f.firstbytes)
    assert jt.latest(ok,jbase)[:2]==(initial+2,0)
    print('GROUP_COMMIT_SUCCESS_CUT=PASS',layout,'both O_DSYNC pwrite returned before power cut without explicit fsync/unmount; old module keeps complete durable new data',flush=True)
    assert vm.sha(seed)==before
    shutil.rmtree(d);shutil.rmtree(ok.parent)

def main():
    if os.geteuid()==0:raise RuntimeError('No host root')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');g.guard()
    baseline=vm.regular(vm.TMP/'group-commit-baseline.ko')
    assert vm.sha(baseline)=='f7b6ad6776f1d78a6ad1479c192f044bbd23cfddbeb9345d8cd3642b7acc0a84'
    vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    root=pathlib.Path(tempfile.mkdtemp(prefix='group-commit-faults-',dir=vm.TMP));passed=False
    try:
        seeds,jbase=f.seeds(root,(1,32))
        _,opt=jt.new_guest_dir(root,'options',seeds[1]);sha=vm.sha(opt)
        s=g.guest('group-commit-options',opt);assert vm.sha(opt)==sha and counters(s)==dict.fromkeys(('PAIRS','ATTEMPTED','COMMITTED','UNMERGED','SOLO'),0)
        print('GROUP_COMMIT_OPTIONS=PASS exact image SHA unchanged',flush=True);shutil.rmtree(opt.parent)
        _,partial=jt.new_guest_dir(root,'partial-fallback',seeds[32]);s=g.guest('group-commit-partial',partial)
        want=bytearray(f.oldbytes)
        for off,n in ((17,41),(B-23,2*B+41),(19*B+101,9*B+19),(SIZE-4097,4097)):want[off:off+n]=f.firstbytes[off:off+n]
        exact_image(seeds[32],partial,jbase,bytes(want))
        assert not counters(s)['PAIRS'] and not counters(s)['COMMITTED']
        assert jt.latest(partial,jbase)[0]==jt.latest(seeds[32],jbase)[0]+8
        print('GROUP_COMMIT_PARTIAL_FALLBACK=PASS original unaligned/EOF data and mapping',flush=True);shutil.rmtree(partial.parent)
        for layout,seed in seeds.items():
            _,stress=jt.new_guest_dir(root,f'stress-{layout}',seed);s=g.guest('group-commit-stress',stress)
            cs=counters(s);assert 0<cs['COMMITTED']<=14 and cs['ATTEMPTED']==cs['COMMITTED']
            assert jt.latest(stress,jbase)[0]==jt.latest(seed,jbase)[0]+2*(28-cs['COMMITTED'])
            exact_image(seed,stress,jbase,f.firstbytes)
            print('GROUP_COMMIT_STRESS=PASS',layout,'28 real synchronous pwrite calls; repeated two-caller and four-caller',cs,flush=True)
            shutil.rmtree(stress.parent)
            success_cut(root,seed,jbase,layout,baseline)
        cuts=sum(group_cuts(root,seed,jbase,layout,baseline) for layout,seed in seeds.items());assert cuts==10
        print('GROUP_COMMIT_FAULT_SUITE=PASS',cuts,'failed group cuts, 2 committed power cuts, repeated mixed recovery, ordinary queue controls',flush=True);passed=True
    finally:
        if passed:shutil.rmtree(root)
        else:print('Preserved disposable failed group fixture',root,flush=True)

if __name__=='__main__':main()
