#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect fully planned wide qualification and independent matched width timing.
No claim of paired equality for independently regenerated ordinary fixture seeds.
"""
import json,sys,collections,statistics,hashlib
from pathlib import Path
MODULE='70f38f80e4b3707a672fc99439cc2efb15b69efacda813ff22374cac4a38f53c'
DENS=('sparse','dense');BASIC=('open-only','disabled','physical-ro','good','cap','write-fault','flush-fault','partial','openers','cache','syncfs','close','race')
FULL=('open-only','good','partial','write-fault','flush-fault')
PAIR=('good','partial','write-fault','flush-fault')
SPECIAL=('wide-open','wide-good','wide-cap','wide-write-fault','wide-flush-fault','wide-partial','wide-cache','wide-race')
SPECIAL_FULL=('wide-open','wide-good','wide-write-fault','wide-flush-fault','wide-partial')
BENCH=('road-narrow','road-wide','stock-narrow','stock-wide')
PHASES=('mount_open_ns','work_ns','pwrite_ns','fsync_ns','drain_ns','total_ns')
def load(p,tag,done):
 ls=p.read_text().splitlines();assert ls[-1]==done,p
 rows=[json.loads(l[len(tag)+1:])for l in ls if l.startswith(tag+' ')]
 assert rows,p
 return rows
def notime(x):return {k:v for k,v in x.items()if not k.endswith('ns')}
def counts(rows):
 return dict(rows=len(rows),receipts=sum(r.get('summary',{}).get('completed',0)for r in rows),
  acks=sum(r.get('summary',{}).get('acks',0)for r in rows),implicit=sum(r.get('summary',{}).get('implicit',0)for r in rows),
  flush_attempts=sum(r.get('summary',{}).get('flush_attempts',0)for r in rows),
  parents=sum(r.get('bio',{}).get('submitted',0)for r in rows),callbacks=sum(r.get('bio',{}).get('callbacks',0)for r in rows),
  pages=sum(r.get('bio',{}).get('pages',0)for r in rows),parent_errors=sum(r.get('bio',{}).get('errors',0)for r in rows),
  user_partials=sum(r.get('bio',{}).get('user_partial',0)for r in rows),
  max_request=max((r.get('wide_stats',{}).get('max_request',0)for r in rows),default=0),
  max_parent=max((r.get('wide_stats',{}).get('max_parent',0)for r in rows),default=0),
  cross_word=sum(r.get('wide_stats',{}).get('cross_word',0)for r in rows),
  high_parent=sum(r.get('wide_stats',{}).get('high_parent',0)for r in rows),
  home_calls=sum(r.get('home',{}).get('calls',0)for r in rows))
def rawchecks(r):
 assert r['module_sha256']==MODULE and r['home_mode']=='exact'
 assert all(r[k]is True for k in ('exact_raw','native_records','control_log_bitmap_reserve_unchanged','stock_native_readonly'))
 assert r.get('bio',{}).get('submitted',0)==r.get('bio',{}).get('callbacks',0)
 if r['mode']not in ('disabled','physical-ro','open-only'):assert r['fresh_direct_no_write_admission'] is True,r
def ordinary(r):
 rawchecks(r);wide=r['wide'];assert r['wide_settings']==dict(enabled=int(wide))
 assert r['loaded_validation']==dict(primary=1,validation_shadow=0,control_shadow=0,grouped=1,log_batch=1,control_grouped=1)
 assert r['home_settings']==dict(exact=1,shadow=0)
 if 'wide_stats'in r:
  w=r['wide_stats'];assert w['wide']==int(wide)and w['cap_pages']==(256 if wide else 32)and w['max_request']<=32 and w['max_parent']<=32 and w['cross_word']==w['high_parent']==0
  b=r['bio'];assert all(b[n]==0 for n in ('rejected','protocol','wait_anomaly','cancelled'))
def pair(a,b):
 assert not a['wide']and b['wide']
 for f in ('density','mode','arm','home_mode','module_sha256','guest_sha256','seed_sha256','raw_sha256','changed','fault_sector','summary','group','bio','independent_native_groups','fresh_direct_no_write_admission'):
  assert a.get(f)==b.get(f),(f,a.get(f),b.get(f))
 for f in ('live','home'):assert notime(a[f])==notime(b[f]),f
 for f in ('write_sectors','flushes'):assert a['io'][f]==b['io'][f],f
 assert all(a['wide_stats'][f]==b['wide_stats'][f]for f in ('max_request','max_parent','cross_word','high_parent'))
def qual(root):
 rows=[]
 for w in ('narrow','enabled'):
  for part in ('smoke','sparse-remaining','dense','full'):
   rr=load(root/f'direct-group-wide-{w}-{part}.log','DIRECT_GROUP_WIDE_ORDINARY_ROW','DIRECT_GROUP_WIDE_ORDINARY_PASS')
   assert all(r['wide']==(w=='enabled')for r in rr);rows+=rr
 assert len(rows)==72
 keys=[(r['density'],r['arm'],r['mode'],r['wide'])for r in rows]
 assert len(set(keys))==len(keys)and set(keys)=={(d,a,m,w)for d in DENS for a,mods in [('bounded',BASIC),('full',FULL)]for m in mods for w in (False,True)}
 for r in rows:ordinary(r)
 pr=load(root/'direct-group-wide-paired.log','DIRECT_GROUP_WIDE_PAIRED_ROW','DIRECT_GROUP_WIDE_PAIRED_PASS')
 assert len(pr)==16;c=collections.defaultdict(dict)
 for r in pr:
  ordinary(r);x=(r['density'],r['arm'],r['mode']);assert r['wide']not in c[x];c[x][r['wide']]=r
 assert set(c)=={(d,'bounded',m)for d in DENS for m in PAIR}
 for x in c.values():assert set(x)=={False,True};pair(x[False],x[True])
 sr=[]
 for part in ('sparse','dense','full'):
  sr+=load(root/f'direct-group-wide-special-{part}.log','DIRECT_GROUP_WIDE_SPECIAL_ROW','DIRECT_GROUP_WIDE_SPECIAL_PASS')
 assert len(sr)==26
 keys=[(r['density'],r['arm'],r['mode'])for r in sr]
 assert len(set(keys))==len(keys)and set(keys)=={(d,a,m)for d in DENS for a,mods in [('bounded',SPECIAL),('full',SPECIAL_FULL)]for m in mods}
 for r in sr:
  rawchecks(r);w=r['wide_stats'];assert w['wide']==1 and w['cap_pages']==256 and r['fresh_direct_no_write_admission'] is True
  b=r['bio'];s=r['summary'];assert all(b[n]==0 for n in ('rejected','protocol','wait_anomaly'))
  if r['mode']=='wide-good':assert w['max_request']==256 and w['high_parent']>0 and w['cross_word']>0 and w['max_parent']>64
  if r['mode']=='wide-cap':assert r['group']['peak_pages']==4096 and r['group']['cap_rejects']==1 and s['acks']==2
  if r['mode']=='wide-write-fault':assert s['pending']==1 and s['acks']==1 and s['durable']==1 and b['errors']>=1 and r['fault_changed_sectors']
  if r['mode']=='wide-flush-fault':assert s['pending']==1 and s['acks']==1 and s['durable']==1 and s['flush_attempts']==2
  if r['mode']=='wide-partial':assert s['pending']==1 and s['acks']==s['flush_attempts']==0 and b['pages']==65 and b['user_partial']==1
  if r['mode']=='wide-cache':assert s['completed']==1 and s['acks']==s['flush_attempts']==0 and b['pages']==1
 summary=dict(benchmark_eligible=True,module_sha256=MODULE,home_mode='exact',ordinary_rows=72,paired_rows=16,paired_same_seed=8,special_rows=26,
  ordinary_independent_seed=True,ordinary_counts={str(w):counts([r for r in rows if r['wide']==w])for w in (False,True)},
  paired_counts={str(w):counts([r for r in pr if r['wide']==w])for w in (False,True)},
  special_counts=counts(sr),special_bound_counts=counts([r for r in sr if r['arm']=='bounded']),
  real_fault_changed_sectors=[dict(density=r['density'],arm=r['arm'],sectors=len(r['fault_changed_sectors']),parent_pages=r['bio']['pages'],errors=r['bio']['errors'])for r in sr if r['mode']=='wide-write-fault'])
 return dict(summary=summary,ordinary=rows,paired=pr,special=sr)
def quartet(rows):
 assert len(rows)==4 and {r['mode']for r in rows}==set(BENCH)
 d={r['mode']:r for r in rows};r=d['road-narrow']
 for x in rows:
  for f in ('density','workload','trial','source_bytes','group_mib','group_bytes','acknowledged_groups','block_order','fence_order','payload_sha256','seed_sha256','guest_sha256','order'):assert x[f]==r[f],f
  wide=x['mode'].endswith('-wide');stock=x['mode'].startswith('stock-');width=(1<<20)if wide else (128<<10)
  io=x['io'];assert x['request_bytes']==width and io['bytes']==x['source_bytes']==16<<20 and io['groups']==x['acknowledged_groups'] and io['step']*width==x['group_bytes']
  assert x['loaded_validation']==dict(stock=int(stock),wide=int(wide),exact=int(not stock),width=width,group_bytes=x['group_bytes'],permuted=int(x['workload']=='permuted-1m'))
  assert len(x['pwrite_samples'])==io['calls'] and len(x['fsync_samples'])==io['groups']
  assert io['pwrite_ns']==sum(x['pwrite_samples'])and io['fsync_ns']==sum(x['fsync_samples'])and io['work_ns']>=io['pwrite_ns']+io['fsync_ns']and all(y>0 for y in x['pwrite_samples']+x['fsync_samples'])
  assert x['stock_native_readonly']is True and x['exact_whole_image']==(not stock)
  if not stock:
   assert x['module_sha256']==MODULE and x['raw_sha256']==r['raw_sha256'] and x['summary']['acks']==x['acknowledged_groups']==x['summary']['flush_attempts']==io['work_flush']==io['final_flush']
   assert x['bio']['pages']==r['bio']['pages']==4096 and x['bio']['submitted']==x['bio']['callbacks']
   assert x['group']['fence_pages']==r['group']['fence_pages']==8192 and x['group']['fence_maps']==r['group']['fence_maps']
   assert x['live']['pages']==r['live']['pages'] and x['home']['calls']==2*io['calls']+2*io['groups']
   assert io['work_write_sectors']==io['final_write_sectors']==(16<<20)//512
 assert d['stock-narrow']['module_sha256']==d['stock-wide']['module_sha256']
 return d
def bench(root):
 sm=load(root/'direct-group-wide-bench-smoke.log','DIRECT_GROUP_WIDE_BENCH_ROW','DIRECT_GROUP_WIDE_BENCH_PASS');quartet(sm)
 rows=sum((load(root/f'direct-group-wide-bench-{d}.log','DIRECT_GROUP_WIDE_BENCH_ROW','DIRECT_GROUP_WIDE_BENCH_PASS')for d in DENS),[])
 assert len(rows)==128;c=collections.defaultdict(list)
 for r in rows:c[(r['density'],r['workload'],r['group_mib'],r['trial'])].append(r)
 assert set(c)=={(d,w,g,t)for d in DENS for w in ('sequential','permuted-1m')for g in (4,16)for t in range(1,5)}
 cells=[];wins=collections.Counter()
 for d in DENS:
  for w in ('sequential','permuted-1m'):
   for g in (4,16):
    tr=[quartet(c[(d,w,g,t)])for t in range(1,5)]
    assert all({v[m]['order'].index(m)for v in tr}=={0,1,2,3}for m in BENCH)
    med={m:{k:round(statistics.median(v[m]['io'][k] for v in tr)/1e6,3)for k in PHASES}for m in BENCH}
    for m in BENCH[:2]:
     for k,sub in [('home_ns','home'),('ns','live')]:
      field=k if k=='ns'else 'ns';key='live_ns'if sub=='live'else 'home_ns'
      med[m][key]=round(statistics.median(v[m][sub][field]for v in tr)/1e6,3)
     med[m]['home_calls']=tr[0][m]['home']['calls']
    x=dict(road_wide_wins=sum(v['road-wide']['io']['work_ns']<v['road-narrow']['io']['work_ns']for v in tr),
      stock_wide_wins=sum(v['stock-wide']['io']['work_ns']<v['stock-narrow']['io']['work_ns']for v in tr),
      road_wide_beats_stock_wide=sum(v['road-wide']['io']['work_ns']<v['stock-wide']['io']['work_ns']for v in tr),
      road_narrow_beats_stock_narrow=sum(v['road-narrow']['io']['work_ns']<v['stock-narrow']['io']['work_ns']for v in tr))
    wins.update(x);cells.append(dict(density=d,workload=w,group_mib=g,median_ms=med,**x))
 summary=dict(rows=128,quartets=32,**wins,median_cells=cells,counts={m:counts([r for r in rows if r['mode']==m])for m in BENCH[:2]})
 return dict(summary=summary,smoke=sm,rows=rows)
if __name__=='__main__':
 assert len(sys.argv)==4
 root=Path(sys.argv[2]);payload=qual(root)if sys.argv[1]=='qual'else bench(root)if sys.argv[1]=='bench'else None;assert payload is not None
 Path(sys.argv[3]).write_text(json.dumps(payload,indent=2,sort_keys=True)+'\n');print(json.dumps(payload['summary'],indent=2,sort_keys=True))
