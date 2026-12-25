#!/usr/bin/env python3
"""Interleaved same-guest durable allocation benchmark; private regular images only."""
import argparse, csv, hashlib, importlib.util, os, pathlib, random, re, shutil, statistics, tempfile
import run as vm

def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
bulk=load('bulk-test');a=bulk.a;jt,rt=a.jt,a.rt;B=a.B
def fields_for(workload):
    return ('BULK_BENCH_NS','PWRITE_NS' if workload=='write' else 'TRUNCATE_NS','FSYNC_NS','SYNCFS_NS','READ_IOS','WRITE_IOS','WRITE_SECTORS','FLUSH_IOS','FINAL_ALLOCATED_SECTORS','ALLOCATED_CLUSTER_DELTA')
truncate_variants=('baseline','batch','native','steps')
def independent(seed,img,variant,workload):
    data,sz=bulk.expected(1,12,'truncate')
    if workload=='write':
        data=bytearray(data)
        for i in range(708,sz):data[i]=(i*29+17)%251+1
        data=bytes(data)
    assert vm.run('ntfscat',img,'/'+a.TARGET,capture_output=True).stdout==data[:sz]
    if variant in ('baseline','batch','prior') and workload!='write':
        bulk.success(seed,img,1,12,'truncate')
    elif variant in ('baseline','batch','prior'):
        v=a.RawVolume(seed);out=a.RawVolume(img);num=rt.inode(seed,a.TARGET);assert rt.inode(img,a.TARGET)==num
        old,size,_=bulk.mapped.mapping_info(v,num,1);actual,logical,runs=bulk.mapped.mapping_info(out,num,12);cand=bulk.select(v,old,12)
        assert size==708 and logical==sz and actual==old+cand and runs==bulk.many.canonical(actual)
        assert [i for i in range(v.total) if v.bit(i)!=out.bit(i)]==cand
        for i,lcn in enumerate(actual):assert out.raw[lcn*B:(lcn+1)*B]==data[i*B:(i+1)*B]
        owner=list(out.owners())
        for lcn in cand:assert [(r[0],r[1],r[2]) for r in owner if r[3]<=lcn<r[3]+r[4]]==[(num,0x80,'')]
        vm.run('ntfsfix','-n',img);print('Independent',variant,'full pwrite exact allocation owners and all initialized/slack physical bytes.')
    else:
        v=a.RawVolume(img);num=rt.inode(img,a.TARGET);_,attr=a.get_attr(v.record(num),0x80)
        import struct
        alloc,logical,initialized=struct.unpack_from('<QQQ',attr,40);assert logical==sz and initialized<=logical
        if workload=='write':assert initialized==logical, 'native pwrite must actually initialize data'
        print('Independent',variant,'native raw allocated/logical/initialized',alloc,logical,initialized,'runs',a.runlist(attr))
        vm.run('ntfsfix','-n',img)

def disk_guard():
    if shutil.disk_usage(vm.TMP).free<4*1024**3:raise RuntimeError('Less than 4 GiB free; stop heavy guest tests')

def sample(root,seed,baseline,variant,roundnum,workload):
    disk_guard()
    d,img=jt.new_guest_dir(root,f'{roundnum:02d}-{variant}',seed)
    arc=vm.initramfs('bulk-bench-'+variant+('-write' if workload=='write' else ''),d,old_module=baseline if variant in ('baseline','steps','prior') else None);log=d/'workload.log'
    # Abort any real test/module error. Only unrelated boot panics before
    # any guest activity with identical private image SHA may be retried.
    before=vm.sha(img)
    for attempt in range(3):
        try:vm.qemu(arc,[img],log,writable=True);break
        except RuntimeError:
            if not log.is_file():raise
            out=log.read_text(errors='replace')
            if (attempt==2 or 'Kernel panic' not in out or 'PASS:' in out or 'loading out-of-tree module' in out
                or not any(line.rstrip().endswith('Modules linked in:') for line in out.splitlines()) or vm.sha(img)!=before):raise
            vm.persist(log,'benchmark-unrelated-preboot-panic');print('RETRY_PREBOOT_ONLY before measurement and unchanged image',flush=True);log.unlink()
    t=log.read_text();assert 'BULK_BENCH_GUEST=PASS' in t
    fields=fields_for(workload);op=fields[1]
    row={k:int(re.search(r'^'+k+r'=(-?\d+)\s*$',t,re.M)[1]) for k in fields}
    assert row['BULK_BENCH_NS']==row[op]+row['FSYNC_NS']+row['SYNCFS_NS'] and row['BULK_BENCH_NS']>0
    assert all(row[k]>=0 for k in fields[:-1])
    independent(seed,img,variant,workload);vm.persist(log,'bulk-bench-'+variant+'-'+workload)
    print('BENCH',roundnum,variant,row,flush=True);shutil.rmtree(d)
    return {'round':roundnum,'variant':variant,**row}

def main():
    p=argparse.ArgumentParser();p.add_argument('--baseline-sha',required=True);p.add_argument('--rounds',type=int,default=6);p.add_argument('--workload',choices=('truncate','write'),default='truncate');p.add_argument('--prior-batch',action='store_true',help='prior module is tested with the same opt-in batch mode');p.add_argument('--output',default='alloc-batch-benchmark.csv');o=p.parse_args()
    if os.geteuid()==0 or not 1<=o.rounds<=6 or not re.fullmatch(r'[A-Za-z0-9_-]+\.csv',o.output):raise RuntimeError('Refuse unsafe benchmark arguments')
    if o.prior_batch and o.workload!='write':raise RuntimeError('Prior batch comparison requires equal full pwrite')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');vm.TMP.mkdir(exist_ok=True)
    baseline=vm.regular(vm.TMP/'bulk-bench-baseline.ko');assert vm.sha(baseline)==o.baseline_sha
    vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2');assert vm.sha(vm.ROOT/'rust_ntfs.ko')!=vm.sha(baseline)
    print('Baseline SHA',vm.sha(baseline),'new batch module SHA',vm.sha(vm.ROOT/'rust_ntfs.ko'),'kernel',vm.KVER,vm.sha(vm.KERNEL),'CPUset',os.environ['RNTFS_CPUSET'],flush=True)
    disk_guard();root=pathlib.Path(tempfile.mkdtemp(prefix='bulk-bench-',dir=vm.TMP));passed=False
    try:
        clean,jbase=a.prepare(root);_,one=jt.new_guest_dir(root,'one',clean);a.guest('success',one);a.native_bytes(one,clean)
        seed=bulk.stale_seed(root,'identical-seed',one,1,12);digest=vm.sha(seed);print('All trials identical starting image SHA',digest,flush=True)
        variants=('prior','batch','native') if o.prior_batch else truncate_variants if o.workload=='truncate' else ('baseline','batch','native');order=list(variants);rng=random.Random(73689);rows=[]
        out=vm.TMP/o.output
        with out.open('x',newline='') as f:
            w=csv.DictWriter(f,fieldnames=('round','variant',*fields_for(o.workload)),lineterminator='\n');w.writeheader();f.flush()
            for roundnum in range(1,o.rounds+1):
                rng.shuffle(order)
                for variant in order:
                    r=sample(root,seed,baseline,variant,roundnum,o.workload);rows.append(r);w.writerow(r);f.flush();assert vm.sha(seed)==digest
        for v in variants:
            xs=[r for r in rows if r['variant']==v];ms=[r['BULK_BENCH_NS']/1e6 for r in xs]
            print('SUMMARY',v,'n',len(ms),'median_ms',statistics.median(ms),'range_ms',min(ms),max(ms),('median_pwrite_ms' if o.workload=='write' else 'median_truncate_ms'),statistics.median(r[fields_for(o.workload)[1]]/1e6 for r in xs),'median_write_ios',statistics.median(r['WRITE_IOS'] for r in xs),'median_sectors',statistics.median(r['WRITE_SECTORS'] for r in xs),'median_flush_ios',statistics.median(r['FLUSH_IOS'] for r in xs),flush=True)
        passed=True;print('BULK_BENCH_SUITE=PASS',out,flush=True)
    finally:
        if passed:shutil.rmtree(root)
        else:print('Preserved disposable benchmark fixture',root,flush=True)
if __name__=='__main__':main()
