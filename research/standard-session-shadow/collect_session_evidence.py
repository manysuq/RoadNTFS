#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Summarize disposable shadow parity runs. Diagnostic timing only."""
import collections,hashlib,json,pathlib,statistics,sys
p=pathlib.Path(sys.argv[1] if len(sys.argv)>1 else '.').absolute()
sha=lambda x:hashlib.sha256(x.read_bytes()).hexdigest()
def read_rows(name,tag,done,n):
 f=p/name;text=f.read_text();assert done in text and 'Traceback (most recent call last)' not in text
 rows=[json.loads(line[len(tag):]) for line in text.splitlines() if line.startswith(tag)]
 assert len(rows)==n,(name,len(rows),n)
 return rows
allrows=[];cohorts={}
for g in (1,4):
 rows=read_rows(f'session-matrix-g{g}.log','STANDARD_ROW ','STANDARD_CLEAN_PASS rows=18',18)
 assert all(r['fsync_group']==g and r['acknowledged_groups']==64//g and r['native_readonly'] for r in rows)
 for density in ('sparse','dense'):
  d=[r for r in rows if r['case']==density];assert len(d)==9 and len({r['seed_sha256'] for r in d})==1
  assert len({tuple(r['order']) for r in d})==3
  modes={}
  for mode in ('standard','candidate','ntfs3'):
   m=[r for r in d if r['mode']==mode];assert {r['trial'] for r in m}=={1,2,3}
   for r in m:
    if mode!='ntfs3':
     assert r['exact_image'] and r['standard_reopen'];c=r['counters'];v=r['validation'];k=r['control'];n=64//g
     assert c['pages']==256 and c['batches']==n and c['rc']==c['errors']==0
     assert v['grouped']==v['shadow']==v['full']==0 and v['log_batch']==1 and v['log_pages']==512 and v['log_batches']==16 and v['hits']==v['calls']==n
     assert k['grouped']==1 and k['shadow']==k['negative']==0 and k['calls']==n and k['bytes']==n*38*4096
     assert r['warm_flush']==n and r['warm_write_sectors']==2048
     if mode=='candidate':
      assert r['session_shadow']==dict(normal_shadow=1,live_exact=1,strict_terminal=0,maps=1,map_pages=4096,prospective=n-1,full_compares=n,acknowledgements=n,mismatches=0,oracle_rejects=0,pending=0)
     else:assert 'session_shadow' not in r
    else:assert not r['exact_image'] and not r['standard_reopen']
   def med(key):return round(statistics.median(r[key] for r in m)/1e6,3)
   modes[mode]=dict(warm_ms=med('warm_ns'),mount_ms=med('mount_ns'),cold_ms=med('cold_ns'),drain_ms=med('drain_ns'),pwrite_ms=round(statistics.median(sum(r['pwrite_ns']) for r in m)/1e6,3),fsync_ms=round(statistics.median(sum(r['fsync_ns']) for r in m)/1e6,3),cpu_warm_ms=round(statistics.median(r['cpu']['warm_ns'] for r in m)/1e6,3),flushes=[r['warm_flush'] for r in m])
  cohorts[f'g{g}-{density}']=modes
 allrows+=rows
fault=read_rows('session-fault.log','GROUP_FAULT_ROW ','GROUP_FAULT_PASS',4)
assert {(r['density'],r['mode'])for r in fault}=={(d,m)for d in ('sparse','dense')for m in ('write','flush')}
for r in fault:
 assert r['native_readonly'] and r['only_intended_data'] and r['errors']==dict(first_errno=5,second_errno=5,next_write_errno=5)
 assert r['summary']['rc']==-5 and r['summary']['batches']==r['summary']['pages']==0
 assert r['session_shadow']==dict(normal_shadow=1,live_exact=1,strict_terminal=0,maps=1,map_pages=4096,prospective=0,full_compares=1,acknowledgements=0,mismatches=0,oracle_rejects=0,pending=0)
admission=read_rows('session-admission.log','ADMISSION_ROW ','ADMISSION_MATRIX_PASS',2)
assert {r['enabled'] for r in admission}=={0,1} and all(r['whole_128MiB_unchanged'] for r in admission)
smoke=read_rows('session-smoke-g1-sparse.log','STANDARD_ROW ','STANDARD_CLEAN_PASS rows=3',3)
shadow=[r['session_shadow'] for r in allrows if r['mode']=='candidate'];assert len(shadow)==12
totals={k:sum(r[k]for r in shadow)for k in ('maps','map_pages','prospective','full_compares','acknowledgements','mismatches','oracle_rejects','pending')}
assert totals==dict(maps=12,map_pages=49152,prospective=468,full_compares=480,acknowledgements=480,mismatches=0,oracle_rejects=0,pending=0),totals
out=dict(normal_runs=len(allrows),road_exact_images=sum(r['exact_image']for r in allrows),native_readonly_runs=sum(r['native_readonly']for r in allrows),clean_reopens=sum(r['standard_reopen']for r in allrows),shadow_totals=totals,ordinary_eio=len(fault),no_write_admission=len(admission),extra_smoke=len(smoke),cohorts=cohorts,diagnostic_timing_only=True,prior_live_checks_unchanged=True,strict_terminal_proven=False,fast_mode_enabled=False,power_cut_tested=False,real_disk_tested=False,source_commit='43052a4f7e59b3f8cbb30ac54245377cd75af9f0',source_tree_manifest_sha256='562329b173862bf5edb4f3780695ab269bdd165e1513d1b4f7daa8e7f46b4e31',source_zip_sha256='c2c9445bca80038e8c46fe052dbf0ef2f76eeefa7aa7bc8c83d0c44eb82fb441',signed_lab_packages=151,signed_lab_total_bytes=630305412,verified_manifest_sha256=sha(p/'browser-verified-full.json'),kbuild={d:dict(module_sha256=sha(p/d/'rust_ntfs.ko'),log_sha256=sha(p/f'{d}-kbuild.log'))for d in ('baseline','staged')},log_sha256={n:sha(p/n)for n in ('session-matrix-g1.log','session-matrix-g4.log','session-fault.log','session-admission.log','session-smoke-g1-sparse.log')})
for name,rows in [('kernel-g1-results.json',[r for r in allrows if r['fsync_group']==1]),('kernel-g4-results.json',[r for r in allrows if r['fsync_group']==4]),('kernel-eio-results.json',fault),('kernel-admission-results.json',admission),('kernel-smoke-results.json',smoke),('kernel-summary.json',out)]:
 (p/name).write_text(json.dumps(rows,indent=2,sort_keys=True)+'\n')
print(json.dumps(out,indent=2,sort_keys=True))
