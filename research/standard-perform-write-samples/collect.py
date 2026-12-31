#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Normalize exact signed synthetic guest software-clock IP sample evidence."""
import argparse,collections,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args();sha=lambda b:hashlib.sha256(b).hexdigest();module=sha((a.lab/'initial-control-wave-draft-v2'/'rust_ntfs.ko').read_bytes());assert module=='399c098e22573e5fcc1de9902a891f4a9c687175197a3a2e7ec9de4921988e82';smap='d5c62b9bac84ddb60d8ca4429979c794efade7ce4393154c4c62cc114c52e0e7';logs={};stock=set();allrows=[]
specs=(('cold','smoke',2,True),('cold','matrix',12,True),('warm','smoke',2,True),('warm','matrix',7,False),('warm','dense-repeat',6,True))
for cond,typ,n,completed in specs:
  f=f'perform-sample-{cond}-{typ}.log';data=(a.lab/f).read_bytes();lines=data.decode(errors='replace').splitlines();tag='PERFORM_SAMPLE_'+cond.upper();rows=[json.loads(l.split(' ',1)[1])for l in lines if l.startswith(tag+'_ROW ')];assert len(rows)==n,(f,len(rows));out=[]
  if completed:assert tag+f'_PASS rows={n}' in lines,f
  else:
   # Partial matrix: the six sparse rows were fully qualified. Retain the
   # independently qualified dense stock row but exclude the broken pair.
   # Next VM failed during startup, with no loaded modules or /init markers.
   assert all(r['case']=='sparse' for r in rows[:6]) and rows[6]['case']=='dense' and rows[6]['mode']=='ntfs3' and rows[6]['trial']==1
   tail=data.decode(errors='replace').rsplit(tag+'_ROW ',1)[-1].split('\n',1)[1]
   assert 'Kernel panic - not syncing: Fatal exception in interrupt' in tail and 'RIP: 0010:sched_clock_cpu' in tail and 'Modules linked in:\r\n' in tail and 'Run /init' not in tail and 'PERF_MAP' not in tail and tag+'_PASS' not in tail

  for r in rows:
   assert r['native_readonly']and r['source_bytes']==1<<24 and r['fsync_group']==128 and len(r['pwrite_ns'])==128
   if r['mode']=='wide16':assert r['module_sha256']==module and r['exact_image']and r['standard_reopen']and r['session']['acknowledgements']==r['warm_flush']==r['cold_flush']==1
   else:assert r['mode']=='ntfs3';stock.add(r['module_sha256'])
   if cond=='warm':assert r['prefill']['cache']==4096 and r['prefill']['dirty']==r['prefill']['writeback']==r['prefill']['write_sectors']==r['prefill']['flushes']==0
   s=r['sampling'];cf=s['config'];res=s['result'];assert s['system_map_sha256']==smap and (s['module_sha256']==module if r['mode']=='wide16'else s['module_sha256'] is None)
   assert cf['period_ns']==200000 and cf['kernel_only']==1 and res['samples']==sum(s['symbols'].values())==sum(s['categories'].values())>0 and res['lost_records']==res['throttle_records']==res['unknown_records']==res['bad_samples']==0 and res['value_ns']>0 and 0<res['running_ns']<=res['enabled_ns']
   x=dict(r);t=x.pop('pwrite_ns');fs=x.pop('fsync_ns');x['pwrite_ns_stats']=dict(count=len(t),sum=sum(t),median=st.median(t));x['fsync_ns_stats']=dict(count=len(fs),sum=sum(fs));out.append(x)
  allrows+=out;logs[f]=dict(raw_sha256=sha(data),rows=out)
assert len(stock)==1
stats={}
for cond in ('cold','warm'):
 stats[cond]={}
 for density in ('sparse','dense'):
  stats[cond][density]={};rr=logs[f'perform-sample-{cond}-matrix.log' if cond=='cold' or density=='sparse' else 'perform-sample-warm-dense-repeat.log']['rows']
  rr=[r for r in rr if r['case']==density];assert len(rr)==6 and len({r['seed_sha256'] for r in rr})==1
  for trial in (1,2,3):
   pair=[r for r in rr if r['trial']==trial];order=['wide16','ntfs3'] if (trial-1+(density=='dense'))%2==0 else ['ntfs3','wide16']
   assert [r['mode'] for r in pair]==order and all(r['order']==order for r in pair),pair
  for mode in ('wide16','ntfs3'):
   rs=[r for r in rr if r['case']==density and r['mode']==mode];assert len(rs)==3;ss=[r['sampling']for r in rs];n=[s['result']['samples']for s in ss];sc=collections.Counter();cc=collections.Counter()
   for s in ss:sc.update(s['symbols']);cc.update(s['categories'])
   copy=[100*s['symbols'].get('copy_folio_from_iter_atomic',0)/k for s,k in zip(ss,n)];clear=[100*s['symbols'].get('clear_highpages_kasan_tagged',0)/k for s,k in zip(ss,n)]
   z=dict(sample_counts=n,pooled_samples=sum(n),copy_pct=st.median(copy),copy_pct_range=[min(copy),max(copy)],clear_pct=st.median(clear),clear_pct_range=[min(clear),max(clear)],copy_clear_pct=st.median(a+b for a,b in zip(copy,clear)),pooled_symbol_counts=dict(sc.most_common()),pooled_category_counts=dict(cc),sample_clock_value_ns=st.median(s['result']['value_ns']for s in ss),sample_period_coverage=[s['result']['samples']*s['config']['period_ns']/s['result']['value_ns']for s in ss],running_enabled=[s['result']['running_ns']/s['result']['enabled_ns']for s in ss]);
   z['road_module_pct']=st.median(100*s['categories'].get('road_module',0)/k for s,k in zip(ss,n));z['dirty_throttle_pct']=st.median(100*s['categories'].get('dirty_throttle',0)/k for s,k in zip(ss,n));stats[cond][density][mode]=z
print(json.dumps(dict(status='kernel-only guest software CPU clock IP sampling, approximate sample shares not exact CPU time or speed comparison',module_sha256=module,system_map_sha256=smap,stock_sha256=next(iter(stock)),rows=len(allrows),paired_matrix_rows=24,smoke_rows=4,unpaired_qualified_dense_stock_rows=1,excluded_boot_failures=1,checked_data_acknowledgements=sum(r.get('session',{}).get('acknowledgements',0)for r in allrows),stats=stats,logs=logs),separators=(',',':')))
