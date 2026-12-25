#!/usr/bin/env python3
"""Dedicated instrumented guest-only profile, not a latency comparison."""
import importlib.util, os, pathlib, re, shutil, statistics, tempfile
import run as vm

def load(name):
 p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
bench=load('bulk-bench');bulk=bench.bulk;a=bulk.a;jt=bulk.jt
if __name__=='__main__':
 if os.geteuid()==0 or shutil.disk_usage(vm.TMP).free<4*1024**3:raise RuntimeError('No host root; disk guard')
 os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2');root=pathlib.Path(tempfile.mkdtemp(prefix='instrumented-profile-',dir=vm.TMP));passed=False
 print('Instrumented module SHA',vm.sha(vm.ROOT/'rust_ntfs.ko'),'kernel',vm.KVER,'cpus',os.environ['RNTFS_CPUSET'],flush=True)
 try:
  clean,jbase=a.prepare(root);_,one=jt.new_guest_dir(root,'one',clean);a.guest('success',one);a.native_bytes(one,clean)
  seed=bulk.stale_seed(root,'seed',one,1,12);digest=vm.sha(seed);samples=[]
  print('All profile trials identical seed',digest)
  for i in range(3):
   if shutil.disk_usage(vm.TMP).free<4*1024**3:raise RuntimeError('Disk guard')
   d,img=jt.new_guest_dir(root,'profile-'+str(i+1),seed);log=d/'workload.log';arc=vm.initramfs('bulk-bench-batch-write',d)
   start_digest=vm.sha(img)
   for attempt in range(3):
    try:vm.qemu(arc,[img],log,writable=True);break
    except RuntimeError:
     if not log.is_file():raise
     out=log.read_text(errors='replace')
     if (attempt==2 or 'Kernel panic' not in out or 'PASS:' in out or 'loading out-of-tree module' in out or not any(line.rstrip().endswith('Modules linked in:') for line in out.splitlines()) or vm.sha(img)!=start_digest):raise
     vm.persist(log,'profile-unrelated-preboot');log.unlink();print('RETRY_PREBOOT_ONLY',flush=True)
   text=log.read_text();assert 'BULK_BENCH_GUEST=PASS' in text
   pairs=re.findall(r'RNTFS_ALLOC_PROFILE phase=(\w+) count=(\d+) ns=(\d+)',text);data={phase:(int(count),int(ns)) for phase,count,ns in pairs}
   expected={'whole','prepare','commit','refresh','ownership','transaction','flush','write_raw','write_run','write_blocks','read','crc32c'};assert set(data)==expected and len(pairs)==len(expected)
   for phase in ('whole','prepare','commit','refresh','transaction'):assert data[phase][0]==1
   assert data['ownership'][0]==2 and all(count>0 and elapsed>0 for count,elapsed in data.values())
   assert data['whole'][1]>=sum(data[p][1] for p in ('prepare','commit','refresh')) and data['commit'][1]>=data['transaction'][1]>=data['flush'][1]
   bench.independent(seed,img,'batch','write');assert vm.sha(seed)==digest;vm.persist(log,'instrumented-alloc-profile');samples.append(data)
   print('PROFILE_TRIAL',i+1,data,flush=True);shutil.rmtree(d)
  for p in sorted(expected):print('PROFILE_SUMMARY',p,'count',statistics.median(v[p][0] for v in samples),'median_ms',statistics.median(v[p][1] for v in samples)/1e6,'range_ms',min(v[p][1] for v in samples)/1e6,max(v[p][1] for v in samples)/1e6)
  print('INSTRUMENTED_PROFILE=PASS',flush=True);passed=True
 finally:
  if passed:shutil.rmtree(root)
  else:print('Preserved disposable fixture',root,flush=True)
