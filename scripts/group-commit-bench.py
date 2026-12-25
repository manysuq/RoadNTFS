#!/usr/bin/env python3
"""Equal two actual synchronous callers vs bounded adjacent group commit.
Only normal private regular-file QEMU images; no host filesystem mount.
"""
import argparse,csv,importlib.util,os,pathlib,random,re,shutil,statistics,tempfile
import run as vm

p=pathlib.Path(__file__).with_name('fragment-write-bench.py')
sp=importlib.util.spec_from_file_location('fragment_bench',p)
f=importlib.util.module_from_spec(sp);sp.loader.exec_module(f)
jt,a,B,SIZE=f.jt,f.a,f.B,f.SIZE
VARIANTS=('prior','grouped','native','staticprior','staticnew','adaptive')
WORKLOADS=('pair','solo','nonadj','different','sync')
LAYOUTS=(1,4,16,32)
FIELDS=tuple(p+'_'+k for p in ('FIRST','WARM') for k in
    ('TOTAL_NS','A_PWRITE_NS','B_PWRITE_NS','A_TOTAL_NS','B_TOTAL_NS',
     'READ_IOS','WRITE_IOS','WRITE_SECTORS','FLUSH_IOS'))+tuple('GROUP_'+k for k in
    ('PAIRS','ATTEMPTED','COMMITTED','UNMERGED','SOLO'))+tuple('ADAPTIVE_'+k for k in ('DIRECT','LEARNED','HINT'))

def guard():f.guard()

def guest(kind,img,old=None,cfg=None,cut=False):
    guard();d=img.parent;arc=vm.initramfs(kind,d,old_module=old);log=d/f'{kind}.log'
    vm.qemu(arc,[img],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    s=log.read_text();assert ('JOURNAL_POWER_CUT_READY' if cut else 'GROUP_COMMIT_GUEST=PASS') in s
    vm.persist(log,kind);return s

def final_bytes(workload):
    if workload=='solo':return f.lastbytes[:SIZE//2]+f.oldbytes[SIZE//2:]
    if workload=='nonadj':return f.lastbytes[:SIZE//4]+f.oldbytes[SIZE//4:3*SIZE//4]+f.lastbytes[3*SIZE//4:]
    return f.lastbytes

def independent(seed,img,layout,jbase,variant,workload,row):
    want=final_bytes(workload)
    v,num,ds,runs=f.layout_info(seed,f.oldbytes)
    w,nn,nd,rr=f.layout_info(img,want)
    assert num==nn and ds==nd and runs==rr and len(rr)==layout
    assert all(v.bit(i)==w.bit(i) for i in range(v.total))
    gen,state,_=jt.latest(img,jbase);assert state==0
    before=jt.latest(seed,jbase)[0]
    if variant!='native':
        expect=jt.normalized(seed,jbase)
        for i,d in enumerate(ds):expect[d*B:(d+1)*B]=want[i*B:(i+1)*B]
        assert jt.normalized(img,jbase)==expect,'ordinary writer modified non-target bytes'
        commits=(2 if workload=='solo' else 4)-row['GROUP_COMMITTED']
        assert gen==before+2*commits,(gen,before,commits,row)
        assert row['GROUP_ATTEMPTED']==row['GROUP_COMMITTED']
        assert row['GROUP_PAIRS']==row['GROUP_ATTEMPTED']+row['GROUP_UNMERGED']
        if workload not in ('pair','sync'):assert row['GROUP_PAIRS']==row['GROUP_COMMITTED']==0
        if variant=='prior':assert all(not row[k] for k in FIELDS if k.startswith('GROUP_'))
        if variant!='adaptive':assert all(not row[k] for k in FIELDS if k.startswith('ADAPTIVE_'))
        elif workload in ('pair','sync'):
            assert row['FIRST_WRITE_SECTORS']==544, 'cold adaptive pair must not wait to group'
            assert row['GROUP_COMMITTED']<=1
        else:
            assert row['GROUP_SOLO']==row['ADAPTIVE_LEARNED']==row['ADAPTIVE_HINT']==0
            assert row['ADAPTIVE_DIRECT']==(2 if workload=='solo' else 4)
        if workload in ('pair','sync'):
            # Each individual 64 KiB transaction logs old/new data and two
            # 4 KiB headers. A genuine pair replaces two with one header pair.
            assert row['FIRST_WRITE_SECTORS']+row['WARM_WRITE_SECTORS']==1088-16*row['GROUP_COMMITTED'],row
    else:assert gen==before
    vm.run('ntfsfix','-n',img)
    print('GROUP_COMMIT_INDEPENDENT_VERIFIED',layout,variant,workload,'exact data/map/bitmap and effective journal transaction count',flush=True)

def sample(root,seed,layout,jbase,variant,workload,r,prior,staticprior=None):
    guard();_,img=jt.new_guest_dir(root,f'bench-{r}-{layout}-{variant}-{workload}',seed)
    kind=f'group-commit-bench-{variant}-{workload}-{layout}'
    s=guest(kind,img,prior if variant=='prior' else staticprior if variant=='staticprior' else None)
    row={k:int(re.search(r'^'+k+r'=(\d+)\s*$',s,re.M).group(1)) for k in FIELDS}
    independent(seed,img,layout,jbase,variant,workload,row)
    print('BENCH',r,layout,variant,workload,row,flush=True)
    shutil.rmtree(img.parent);return {'round':r,'runs':layout,'variant':variant,'workload':workload,**row}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--rounds',type=int,default=6)
    p.add_argument('--layouts',nargs='+',type=int,choices=LAYOUTS,default=list(LAYOUTS))
    p.add_argument('--variants',nargs='+',choices=VARIANTS,default=list(VARIANTS))
    p.add_argument('--workloads',nargs='+',choices=WORKLOADS,default=['pair'])
    p.add_argument('--baseline-sha',required=True)
    p.add_argument('--static-baseline-sha')
    p.add_argument('--output',default='group-commit-compare.csv')
    o=p.parse_args()
    if os.geteuid()==0 or not 1<=o.rounds<=6 or any(len(set(xs))!=len(xs) for xs in (o.layouts,o.variants,o.workloads)) or not re.fullmatch(r'[A-Za-z0-9_-]+\.csv',o.output):
        raise RuntimeError('No unsafe arguments')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');guard()
    prior=vm.regular(vm.TMP/'group-commit-baseline.ko');assert vm.sha(prior)==o.baseline_sha
    staticprior=None
    if 'staticprior' in o.variants:
        staticprior=vm.regular(vm.TMP/'static-group-baseline.ko');assert vm.sha(staticprior)==o.static_baseline_sha
    vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    print('Prior module SHA',vm.sha(prior),'current',vm.sha(vm.ROOT/'rust_ntfs.ko'),'kernel',vm.KVER,vm.sha(vm.KERNEL),flush=True)
    if staticprior:print('Static prior SHA',vm.sha(staticprior),flush=True)
    root=pathlib.Path(tempfile.mkdtemp(prefix='group-commit-bench-',dir=vm.TMP));passed=False
    try:
        seeds,jbase=f.seeds(root,o.layouts);digests={k:vm.sha(v) for k,v in seeds.items()}
        order=[(n,v,w) for n in o.layouts for v in o.variants for w in o.workloads]
        rng=random.Random(92173);rows=[];out=vm.TMP/o.output
        with out.open('x',newline='') as csvfile:
            writer=csv.DictWriter(csvfile,fieldnames=('round','runs','variant','workload',*FIELDS));writer.writeheader();csvfile.flush()
            for r in range(1,o.rounds+1):
                rng.shuffle(order)
                for n,v,w in order:
                    row=sample(root,seeds[n],n,jbase,v,w,r,prior,staticprior);rows.append(row);writer.writerow(row);csvfile.flush();assert vm.sha(seeds[n])==digests[n]
        for n in o.layouts:
            for w in o.workloads:
                for v in o.variants:
                    xs=[r for r in rows if r['runs']==n and r['variant']==v and r['workload']==w]
                    groups=sum(x['GROUP_COMMITTED'] for x in xs)
                    for phase in ('FIRST','WARM'):
                        ms=[r[phase+'_TOTAL_NS']/1e6 for r in xs]
                        med=lambda k:statistics.median(r[phase+'_'+k] for r in xs)
                        print('SUMMARY',n,w,v,phase,'n',len(ms),'median_ms',statistics.median(ms),'range_ms',min(ms),max(ms),
                              'median_caller_a_pwrite_ms',med('A_PWRITE_NS')/1e6,'median_caller_b_pwrite_ms',med('B_PWRITE_NS')/1e6,
                              'median_caller_a_total_ms',med('A_TOTAL_NS')/1e6,'median_caller_b_total_ms',med('B_TOTAL_NS')/1e6,
                              'median_reads',med('READ_IOS'),'median_writes',med('WRITE_IOS'),'median_sectors',med('WRITE_SECTORS'),'median_flush',med('FLUSH_IOS'),
                              'all_group_commits',groups,'out_of',2*len(xs) if w in ('pair','sync') else 0,flush=True)
        passed=True;print('GROUP_COMMIT_BENCH_SUITE=PASS',out,flush=True)
    finally:
        if passed:shutil.rmtree(root)
        else:print('Preserved disposable failed benchmark fixture',root,flush=True)

if __name__=='__main__':main()
