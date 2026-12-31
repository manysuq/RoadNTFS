#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect actual guest-only function graph, inclusive attribution not speed."""
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
sha=lambda b:hashlib.sha256(b).hexdigest();module=sha((a.lab/'parallel-read-draft-v2'/'rust_ntfs.ko').read_bytes())
assert module=='f5f6070ee6a152255974858e22b4479adc215bfeaa0e2cfe4f76121434b9936c'
logs={};allrows=[];stock=set()
for name,n in [('pagecache-graph-smoke-v1.log',2),('pagecache-graph-matrix.log',8)]:
 data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines();rows=[json.loads(l.split(' ',1)[1])for l in lines if l.startswith('PAGECACHE_GRAPH_ROW ')]
 assert len(rows)==n and f'PAGECACHE_GRAPH_PASS rows={n}'in lines
 out=[]
 for r in rows:
    assert r['native_readonly']and r['source_bytes']==1<<24 and r['fsync_group']==128
    g=r['graph'];inc=g['inclusive'];root=inc['__filemap_get_folio_mpol'];assert g['ring_overrun']==0 and g['entries']==2*sum(v['calls']for v in inc.values())
    assert root['calls']==inc['filemap_alloc_folio_noprof']['calls']==inc['filemap_add_folio']['calls']
    assert root['inclusive_ns']>=inc['filemap_alloc_folio_noprof']['inclusive_ns']+inc['filemap_add_folio']['inclusive_ns']
    if name.endswith('matrix.log'):
        cl=inc['clear_highpages_kasan_tagged'];prep=inc['prep_new_page']
        assert cl['calls']>0 and cl['calls']==prep['calls']and prep['inclusive_ns']>=cl['inclusive_ns']>0
    if r['mode']=='ntfs3':stock.add(r['module_sha256'])
    else:
        assert r['module_sha256']==module and r['exact_image']and r['standard_reopen']and r['large']['begins']==root['calls']==256
        assert r['session']['acknowledgements']==r['warm_flush']==r['cold_flush']==1 and r['session']['pending']==0
    x=dict(r)
    for k in ('pwrite_ns','fsync_ns'):
        t=x.pop(k);x[k+'_stats']=dict(count=len(t),sum=sum(t),median=st.median(t))
    out.append(x)
 allrows+=out;logs[name]=dict(raw_sha256=sha(data),rows=out)
assert len(stock)==1
stats={}
for d in ('sparse','dense'):
 stats[d]={}
 for m in ['wide16p','ntfs3']:
    rr=[r for r in logs['pagecache-graph-matrix.log']['rows']if r['case']==d and r['mode']==m];assert len(rr)==2
    q=[r['graph']['inclusive']for r in rr];stats[d][m]={k:{v:st.median(r[k][v]for r in q)for v in ('calls','inclusive_ns')}for k in q[0]}
abort={}
for n,reason in [('pagecache-graph-inline-root-abort.log','inline __filemap_get_folio wrapper absent from trace list; actual exported _mpol implementation selected'),
                 ('pagecache-graph-filter-token-abort.log','tracefs multi-token short write; exact one-token append and filter readback'),
                 ('pagecache-graph-tracer-option-abort.log','tracer-specific options before selecting graph; exact filters and PID already read back, tracing off'),
                 ('pagecache-graph-format-abort.log','guest completed, optional text header absent; no completed raw oracle; retained raw before validation and exact documented per-CPU event counts with no drops and paired graph calls')]:
 abort[n]=dict(raw_sha256=sha((a.lab/n).read_bytes()),qualified_rows=0,reason=reason)
print(json.dumps(dict(status='guest-only function graph attribution; trace overhead differs by call counts; no speed comparison or memory initialization change',module_sha256=module,stock_sha256=next(iter(stock)),rows=len(allrows),checked_data_acknowledgements=sum(r.get('session',{}).get('acknowledgements',0)for r in allrows),stats=stats,logs=logs,aborted=abort),separators=(',',':')))
