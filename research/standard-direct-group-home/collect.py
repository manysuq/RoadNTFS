#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect full planned ordinary qualification or distinct normal timing.
All comparison arms matched within seed; no cross-VM speed comparison."""
import json,sys,collections,statistics
from pathlib import Path
NORMAL='a9a2fab8629c3bb5a78fc4161d7d65933147fea2d938d4c3f0d8c96d658180d8'
HOME=('scalar','shadow','exact')
BENCH=('road-home-scalar','road-home-exact','ntfs3-direct')
MODES=('open-only','disabled','physical-ro','good','cap','write-fault','flush-fault','partial','openers','cache','syncfs','close','race')
FULL=('open-only','good','write-fault','flush-fault')
PHASES=('mount_open_ns','work_ns','pwrite_ns','fsync_ns','drain_ns','total_ns')
def load(p,tag,done):
 ls=Path(p).read_text().splitlines();assert done in ls,p
 return [json.loads(l[len(tag)+1:])for l in ls if l.startswith(tag+' ')]
def no_time(x):return {k:v for k,v in x.items()if not k.endswith('ns')}
def road_home(r,mode):
 assert r['module_sha256']==NORMAL
 assert r['loaded_validation']==dict(primary=1,validation_shadow=0,control_shadow=0,grouped=1,log_batch=1,control_grouped=1)
 exact=mode!='scalar';shadow=mode=='shadow';assert r['home_settings']==dict(exact=int(exact),shadow=int(shadow))
 if 'home' not in r:return
 hm=r['home'];assert hm['exact']==int(exact) and hm['shadow']==int(shadow)
 calls=r['summary']['full']+r['group']['bounded_home'];assert hm['calls']==hm['success']==calls and hm['shadow_calls']==(calls if shadow else 0) and hm['poison']==0
 if exact:
  n=r.get('independent_native_groups')
  if n is None:
   # Benchmark includes same-seed native read count; group count derives
   # independently from the guest's complete qualified live observations.
   assert r['live']['attempts'] and r['live']['reads']%r['live']['attempts']==0
   n=r['live']['reads']//r['live']['attempts']
  assert n in (1,2) and hm['blocks']==hm['hits']==calls*(4+n) and hm['bytes']==calls*(512+(3+n)*4096),hm
 else:assert hm['blocks']==hm['hits']==hm['bytes']==0
def same_road(a,b,bench=False):
 for f in ('module_sha256','guest_sha256','seed_sha256','raw_sha256','summary','group','bio'):assert a.get(f)==b.get(f),(f,a.get(f),b.get(f))
 assert no_time(a.get('live',{}))==no_time(b.get('live',{}))
 if not bench:
  for f in ('changed','fault_sector','independent_native_groups','fresh_direct_no_write_admission'):assert a.get(f)==b.get(f),(f,a.get(f),b.get(f))
  for f in ('write_sectors','flushes'):assert a.get('io',{}).get(f)==b.get('io',{}).get(f)
 else:
  for f in ('work_write_sectors','final_write_sectors','work_flush','final_flush'):assert a['io'][f]==b['io'][f]
 if 'home'in a:assert (a['home']['calls'],a['home']['success'])==(b['home']['calls'],b['home']['success'])
def counts(rows):
 return dict(rows=len(rows),receipts=sum(r.get('summary',{}).get('completed',0)for r in rows),ack=sum(r.get('summary',{}).get('acks',0)for r in rows),implicit=sum(r.get('summary',{}).get('implicit',0)for r in rows),flush_attempts=sum(r.get('summary',{}).get('flush_attempts',0)for r in rows),parent=sum(r.get('bio',{}).get('submitted',0)for r in rows),callbacks=sum(r.get('bio',{}).get('callbacks',0)for r in rows),pages=sum(r.get('bio',{}).get('pages',0)for r in rows),home_calls=sum(r.get('home',{}).get('calls',0)for r in rows),home_exact_blocks=sum(r.get('home',{}).get('blocks',0)for r in rows),home_exact_bytes=sum(r.get('home',{}).get('bytes',0)for r in rows),home_shadow_calls=sum(r.get('home',{}).get('shadow_calls',0)for r in rows))
def qual(bounded,full):
 rows=load(bounded,'DIRECT_GROUP_HOME_ROW','DIRECT_GROUP_HOME_PASS')+load(full,'DIRECT_GROUP_HOME_ROW','DIRECT_GROUP_HOME_PASS')
 assert len(rows)==102
 c=collections.defaultdict(dict)
 for r in rows:
  k=(r['density'],r['arm'],r['mode']);m=r['home_mode'];assert m not in c[k];c[k][m]=r
  road_home(r,m);assert all(r[f]is True for f in ('exact_raw','native_records','control_log_bitmap_reserve_unchanged','stock_native_readonly'))
  if r['mode'] not in ('disabled','physical-ro','open-only'):assert r['fresh_direct_no_write_admission'] is True
 assert set(c)=={(d,a,m)for d in ('sparse','dense')for a,mods in [('bounded',MODES),('full',FULL)]for m in mods}
 for v in c.values():
  assert set(v)==set(HOME)
  for m in HOME[1:]:same_road(v['scalar'],v[m])
  if 'home'in v['exact']:assert all(v['exact']['home'][f]==v['shadow']['home'][f]for f in ('blocks','bytes','hits'))
 summary=dict(status='planned bounded full + full-proof targeted qualification complete; only bounded benchmark eligible',rows=102,matched_triples=34,bounded_rows=78,full_targeted_rows=24,counts={m:counts([r for r in rows if r['home_mode']==m])for m in HOME})
 return dict(summary=summary,rows=rows)
def triple(rows,shadow=False):
 assert len(rows)==3 and {r['mode']for r in rows}==set(BENCH)
 d={r['mode']:r for r in rows};b,e,n=(d[m]for m in BENCH)
 for f in ('density','workload','fsync_group','trial','source_bytes','guest_sha256','seed_sha256','order','acknowledged_groups'):
  assert b[f]==e[f]==n[f],f
 assert set(e['order'])==set(BENCH)
 for r in rows:
  io=r['io'];assert io['bytes']==r['source_bytes'] and io['groups']==r['acknowledged_groups'] and io['step']==r['fsync_group'] and r['stock_native_readonly']
  assert len(r['pwrite_samples'])==io['calls'] and len(r['fsync_samples'])==io['groups']
  assert io['pwrite_ns']==sum(r['pwrite_samples']) and io['fsync_ns']==sum(r['fsync_samples'])
  assert io['work_ns']>=io['pwrite_ns']+io['fsync_ns'] and all(t>0 for t in r['pwrite_samples']+r['fsync_samples'])
 for r,m in ((b,'scalar'),(e,'shadow'if shadow else 'exact')):
  road_home(r,m);assert r['exact_whole_image'] is True and r['home']['ns']>0
  assert r['io']['work_flush']==r['io']['final_flush']==r['acknowledged_groups'] and r['summary']['acks']==r['acknowledged_groups']
  assert r['io']['work_write_sectors']==r['io']['final_write_sectors']==r['source_bytes']//512 and r['bio']['submitted']==r['bio']['callbacks']
 assert n['exact_whole_image']is False;same_road(b,e,True)
 return d
def bench(smoke,matrix):
 sm=load(smoke,'DIRECT_GROUP_HOME_BENCH_ROW','DIRECT_GROUP_HOME_BENCH_PASS');triple(sm)
 rows=load(matrix,'DIRECT_GROUP_HOME_BENCH_ROW','DIRECT_GROUP_HOME_BENCH_PASS');assert len(rows)==72
 c=collections.defaultdict(list)
 for r in rows:c[(r['density'],r['workload'],r['fsync_group'],r['trial'])].append(r)
 assert set(c)=={(d,w,g,t)for d in ('sparse','dense')for w in ('sequential','random')for g in (4,128)for t in range(1,4)}
 cells=[];wins=home_wins=stock_wins=0
 for d in ('sparse','dense'):
  for w in ('sequential','random'):
   for g in (4,128):
    tr=[triple(c[(d,w,g,t)])for t in range(1,4)]
    assert all({v[m]['order'].index(m)for v in tr}=={0,1,2}for m in BENCH)
    med={m:{k:round(statistics.median(v[m]['io'][k] for v in tr)/1e6,3)for k in PHASES}for m in BENCH}
    for m in BENCH[:2]:med[m]['home_ns']=round(statistics.median(v[m]['home']['ns']for v in tr)/1e6,3)
    pwin=sum(v[BENCH[1]]['io']['work_ns']<v[BENCH[0]]['io']['work_ns']for v in tr);hwin=sum(v[BENCH[1]]['home']['ns']<v[BENCH[0]]['home']['ns']for v in tr);swin=sum(v[BENCH[2]]['io']['work_ns']<v[BENCH[1]]['io']['work_ns']for v in tr)
    cells.append(dict(density=d,workload=w,fsync_group=g,median_ms=med,exact_work_wins=pwin,exact_home_wins=hwin,stock_wins=swin));wins+=pwin;home_wins+=hwin;stock_wins+=swin
 summary=dict(rows=72,triples=24,exact_work_wins=wins,exact_home_wins=home_wins,stock_wins=stock_wins,median_cells=cells,counts={m:counts([r for r in rows if r['mode']==m])for m in BENCH[:2]})
 return dict(summary=summary,smoke=sm,rows=rows)
if __name__=='__main__':
 arg=sys.argv
 if arg[1]=='qual':out=qual(arg[2],arg[3])
 elif arg[1]=='bench':out=bench(arg[2],arg[3])
 else:raise ValueError('qual or bench')
 Path(arg[4]).write_text(json.dumps(out,indent=2,sort_keys=True)+'\n');print(json.dumps(out['summary'],indent=2,sort_keys=True))
