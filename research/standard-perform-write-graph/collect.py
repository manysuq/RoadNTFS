#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Summarize qualified synthetic guest-only sampled graph, not speed score."""
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args();sha=lambda b:hashlib.sha256(b).hexdigest()
module=sha((a.lab/'initial-control-wave-draft-v2'/'rust_ntfs.ko').read_bytes());assert module=='399c098e22573e5fcc1de9902a891f4a9c687175197a3a2e7ec9de4921988e82';logs={};stock=set();allrows=[]
for cond in ('cold','warm'):
 for typ,n in (('smoke',2),('matrix',12)):
  f=f'perform-graph-{cond}-{typ}.log';data=(a.lab/f).read_bytes();lines=data.decode(errors='replace').splitlines();tag='PERFORM_GRAPH_'+cond.upper();rows=[json.loads(l.split(' ',1)[1])for l in lines if l.startswith(tag+'_ROW ')];assert len(rows)==n and tag+f'_PASS rows={n}'in lines,(f,len(rows))
  out=[]
  for r in rows:
   assert r['native_readonly']and r['source_bytes']==1<<24 and r['fsync_group']==128 and len(r['pwrite_ns'])==128
   if r['mode']=='wide16':assert r['module_sha256']==module and r['exact_image']and r['standard_reopen']and r['session']['acknowledgements']==r['warm_flush']==r['cold_flush']==1;root='generic_perform_write'
   else:assert r['mode']=='ntfs3';stock.add(r['module_sha256']);root='iomap_file_buffered_write'
   if cond=='warm':assert r['prefill']['cache']==4096 and r['prefill']['dirty']==r['prefill']['writeback']==r['prefill']['write_sectors']==r['prefill']['flushes']==0
   g=r['graph'];inc=g['inclusive'];assert g['top_calls']==32 and g['ring_overrun']==0 and g['entries']==2*sum(v['calls']for v in inc.values())and inc[root]['calls']==32 and 'copy_folio_from_iter_atomic'in g['unavailable']
   sampled=sum(r['pwrite_ns'][::4]);q=inc[root];assert 0<=q['exclusive_selected_ns']<=q['inclusive_ns']<=sampled,(q,sampled)
   x=dict(r);t=x.pop('pwrite_ns');fs=x.pop('fsync_ns');x['pwrite_ns_stats']=dict(count=len(t),sum=sum(t),median=st.median(t),sampled_count=32,sampled_sum=sampled);x['fsync_ns_stats']=dict(count=len(fs),sum=sum(fs));x['root']=root
   out.append(x)
  allrows+=out;logs[f]=dict(raw_sha256=sha(data),rows=out)
assert len(stock)==1
stats={}
for cond in ('cold','warm'):
 stats[cond]={}
 for density in ('sparse','dense'):
  stats[cond][density]={};rr=logs[f'perform-graph-{cond}-matrix.log']['rows']
  for mode in ('wide16','ntfs3'):
   rs=[r for r in rr if r['case']==density and r['mode']==mode];assert len(rs)==3;root=rs[0]['root'];z={}
   for k in ('inclusive_ns','exclusive_selected_ns'):z['root_'+k]=st.median(r['graph']['inclusive'][root][k]for r in rs)
   z['sampled_pwrite_ns']=st.median(r['pwrite_ns_stats']['sampled_sum']for r in rs);z['unavailable']=sorted(set.union(*(set(r['graph']['unavailable'])for r in rs)));z['selected']={}
   for f in ('__filemap_get_folio_mpol','filemap_alloc_folio_noprof','clear_highpages_kasan_tagged','slf_write_begin','slf_write_end','iomap_write_begin','iomap_write_end','balance_dirty_pages_ratelimited','balance_dirty_pages_ratelimited_flags','folio_mark_dirty','filemap_dirty_folio','fault_in_readable'):
    if all(f in r['graph']['inclusive']for r in rs):z['selected'][f]={k:st.median(r['graph']['inclusive'][f][k]for r in rs)for k in ('calls','inclusive_ns','exclusive_selected_ns')}
   z['root_range_ns']=[min(r['graph']['inclusive'][root]['inclusive_ns']for r in rs),max(r['graph']['inclusive'][root]['inclusive_ns']for r in rs)];stats[cond][density][mode]=z
excluded=[dict(file=f,sha256=sha((a.lab/f).read_bytes()),reason=why)for f,why in [('perform-graph-excluded-guest-braces.log','compile-only guest if braces'),('perform-graph-excluded-copy-untraceable.log','actual guest ftrace availability excludes direct copy helper; no trace counted'),('perform-graph-excluded-module-annotation.log','module trace suffix syntax before full raw/native verification; retained offline graph only'),('perform-graph-excluded-warm-cpu-anchor.log','warm CPU instrumentation source anchor before guest compilation')]]
print(json.dumps(dict(status='guest-only sampled graph diagnostic; selected-exclusive includes untraced functions and overhead, NOT actual speed comparison',module_sha256=module,stock_sha256=next(iter(stock)),rows=len(allrows),checked_data_acknowledgements=sum(r.get('session',{}).get('acknowledgements',0)for r in allrows),stats=stats,logs=logs,excluded=excluded),separators=(',',':')))
