#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect exactly matched bounded primary vs duplicate vs stock benchmark.
No comparison with a prior VM's timings. Diagnostic metrics are separate."""
from pathlib import Path
import json,sys,statistics,collections
MOD='52eb13a610a35a757862383da4b17895308e2a81c50209cb79aaa3702f909f2a'
MODES=('road-bounded','road-primary','ntfs3-direct')
PHASES=('mount_open_ns','work_ns','pwrite_ns','fsync_ns','drain_ns','total_ns')
def load(p,tag,done):
 lines=Path(p).read_text().splitlines(); assert done in lines
 return [json.loads(l[len(tag)+1:]) for l in lines if l.startswith(tag+' ')]
def no_time(x):
 return {k:v for k,v in x.items()if not k.endswith('ns')}
def triple(rows, expected_module=MOD, profile=False):
 assert len(rows)==3 and {r['mode']for r in rows}==set(MODES)
 d={r['mode']:r for r in rows}
 b,p,n=(d[m]for m in MODES)
 for field in ('density','workload','fsync_group','trial','source_bytes','guest_sha256','seed_sha256','order','acknowledged_groups'):
  assert b[field]==p[field]==n[field],(field,b[field],p[field],n[field])
 assert len(b['order'])==3 and set(b['order'])==set(MODES)
 calls=128 if p['workload']=='sequential'else 256
 amount=calls*(131072 if p['workload']=='sequential'else 4096)
 assert p['source_bytes']==amount and p['acknowledged_groups']==calls//p['fsync_group']
 for r in rows:
  io=r['io']; assert io['calls']==calls and io['bytes']==amount and io['step']==r['fsync_group'] and io['groups']==r['acknowledged_groups']
  assert len(r['pwrite_samples'])==calls and len(r['fsync_samples'])==r['acknowledged_groups']
  assert sum(r['pwrite_samples'])==io['pwrite_ns'] and sum(r['fsync_samples'])==io['fsync_ns']
  assert io['work_ns']>=io['pwrite_ns']+io['fsync_ns'] and r['stock_native_readonly']
  assert all(t>0 for t in r['pwrite_samples']+r['fsync_samples']) and all(io[k]>=0 for k in PHASES)
 for r,primary in ((b,False),(p,True)):
  assert r['module_sha256']==expected_module and r['exact_whole_image']
  assert r['loaded_validation']==dict(primary=int(primary),validation_shadow=int(not primary),control_shadow=int(not primary),grouped=1,log_batch=1,control_grouped=1)
  assert r['io']['work_write_sectors']==r['io']['final_write_sectors']==amount//512
  assert r['io']['work_flush']==r['io']['final_flush']==r['acknowledged_groups']
  assert r['summary']['acks']==r['acknowledged_groups'] and not r['summary']['pending'] and not r['summary']['errors']
  assert r['bio']['submitted']==r['bio']['callbacks']
 assert n['exact_whole_image'] is False
 for f in ('raw_sha256','summary','group','bio'):assert b[f]==p[f],(f,b[f],p[f])
 assert no_time(b['live'])==no_time(p['live'])
 if profile:
  for r in (b,p):
   assert r['control_metrics']['pages']==r['control_metrics']['hot']+r['control_metrics']['fallback']
   assert r['census_metrics']['pages']==r['census_metrics']['hot']+r['census_metrics']['fallback']
 return d
def summarize(rows,trials,expected_mod=MOD,profile=False):
 c=collections.defaultdict(list)
 for r in rows:c[(r['density'],r['workload'],r['fsync_group'],r['trial'])].append(r)
 assert set(c)=={(d,w,g,t)for d in ('sparse','dense')for w in ('sequential','random')for g in (4,128)for t in range(1,trials+1)}
 cells=[];wins=stock_wins=0
 for density in ('sparse','dense'):
  for workload in ('sequential','random'):
   for group in (4,128):
    tr=[triple(c[(density,workload,group,t)],expected_mod,profile) for t in range(1,trials+1)]
    if not profile:assert all({v[m]['order'].index(m)for v in tr}=={0,1,2}for m in MODES)
    med={m:{k:round(statistics.median(v[m]['io'][k] for v in tr)/1e6,3)for k in PHASES}for m in MODES}
    for m in MODES:med[m]['work_plus_drain_ns']=round(statistics.median(v[m]['io']['work_ns']+v[m]['io']['drain_ns'] for v in tr)/1e6,3)
    pwin=sum(v['road-primary']['io']['work_ns']<v['road-bounded']['io']['work_ns']for v in tr)
    swin=sum(v['ntfs3-direct']['io']['work_ns']<v['road-primary']['io']['work_ns']for v in tr)
    cell=dict(density=density,workload=workload,fsync_group=group,median_ms=med,primary_wins=pwin,stock_wins=swin)
    if profile:
     cell['diagnostic']={m:dict(control_ms=round(tr[0][m]['control_metrics']['ns']/1e6,3),census_ms=round(tr[0][m]['census_metrics']['ns']/1e6,3),live_ms=round(tr[0][m]['live']['ns']/1e6,3),work_ms=med[m]['work_ns'],control_calls=tr[0][m]['control_metrics']['calls'],census_calls=tr[0][m]['census_metrics']['calls'])for m in MODES[:2]}
    cells.append(cell);wins+=pwin;stock_wins+=swin
 counts={}
 for m in MODES[:2]:
  r=[x for x in rows if x['mode']==m]
  counts[m]=dict(rows=len(r),receipts=sum(x['summary']['completed']for x in r),ack=sum(x['summary']['acks']for x in r),physical_flush=sum(x['io']['work_flush']for x in r),parent_bio=sum(x['bio']['submitted']for x in r),callbacks=sum(x['bio']['callbacks']for x in r),pages=sum(x['bio']['pages']for x in r),live_attempts=sum(x['live']['attempts']for x in r),full=sum(x['summary']['full']for x in r),bounded_home=sum(x['group']['bounded_home']for x in r),fence_pages=sum(x['group']['fence_pages']for x in r))
 assert counts[MODES[0]]==counts[MODES[1]]
 return dict(rows=len(rows),triples=len(c),primary_wins=wins,stock_wins=stock_wins,median_cells=cells,counts=counts,metrics_only=profile,expected_module=expected_mod)
if __name__=='__main__':
 if sys.argv[1]=='bench':
  smoke=load(sys.argv[2],'DIRECT_GROUP_PRIMARY_BENCH_ROW','DIRECT_GROUP_PRIMARY_BENCH_PASS');triple(smoke)
  rows=load(sys.argv[3],'DIRECT_GROUP_PRIMARY_BENCH_ROW','DIRECT_GROUP_PRIMARY_BENCH_PASS');assert len(rows)==72
  summary=summarize(rows,3); out=dict(summary=summary,smoke=smoke,rows=rows)
 elif sys.argv[1]=='profile':
  rows=load(sys.argv[2],'DIRECT_GROUP_PRIMARY_PROFILE_ROW','DIRECT_GROUP_PRIMARY_PROFILE_PASS');assert len(rows)==24
  summary=summarize(rows,1,sys.argv[3],True);out=dict(summary=summary,rows=rows)
 else:raise ValueError('bench or profile')
 Path(sys.argv[4]).write_text(json.dumps(out,indent=2,sort_keys=True)+'\n')
 print(json.dumps(summary,indent=2,sort_keys=True))
