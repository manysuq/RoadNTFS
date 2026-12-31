#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect matched exact prefilled pagecache diagnostic; no new module."""
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
sha=lambda b:hashlib.sha256(b).hexdigest()
module=sha((a.lab/'wide-data-draft-v3'/'rust_ntfs.ko').read_bytes())
allrows=[];groups={};stock=set()
for name,n in [('warm-cache-smoke.log',2),('warm-cache-g128.log',30)]:
 data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines()
 rows=[json.loads(l.split(' ',1)[1])for l in lines if l.startswith('WARM_CACHE_ROW ')]
 assert len(rows)==n and any(l==f'WARM_CACHE_PASS rows={n}'for l in lines),(name,len(rows))
 out=[]
 for r in rows:
    pf=r['prefill'];assert pf['cache']==4096 and pf['dirty']==pf['writeback']==pf['write_sectors']==pf['flushes']==0 and pf['ns']>0 and pf['cpu_ns']>0,pf
    assert r['source_bytes']==16<<20 and r['fsync_group']==128 and r['acknowledged_groups']==1 and r['native_readonly']
    assert len(r['pwrite_ns'])==128 and len(r['fsync_ns'])==1 and all(r['phase_cpu'][k]>0 for k in ('pwrite_ns','fsync_ns'))
    if r['mode']=='ntfs3':stock.add(r['module_sha256'])
    else:
        assert r['module_sha256']==module and r['exact_image'] and r['standard_reopen'] and r['counters']['fill_reads']==4096
        assert r['session']['acknowledgements']==(1 if r['mode'].startswith('wide')else 2) and r['session']['pending']==0
    x=dict(r);x['pwrite_total_ns']=sum(x.pop('pwrite_ns'));x['fsync_total_ns']=sum(x.pop('fsync_ns'));out.append(x)
 allrows+=out;groups[name]=dict(raw_sha256=sha(data),rows=out)
assert len(stock)==1
full=groups['warm-cache-g128.log']['rows'];modes=['base','large4','large16','wide16','ntfs3'];metrics={
 'warm_ns':lambda r:r['warm_ns'],'pwrite_ns':lambda r:r['pwrite_total_ns'],'fsync_ns':lambda r:r['fsync_total_ns'],
 'drain_ns':lambda r:r['drain_ns'],'mount_ns':lambda r:r['mount_ns'],'prefill_ns':lambda r:r['prefill']['ns'],
 'prefill_cpu_ns':lambda r:r['prefill']['cpu_ns'],'pwrite_cpu_ns':lambda r:r['phase_cpu']['pwrite_ns'],'fsync_cpu_ns':lambda r:r['phase_cpu']['fsync_ns']}
stats={}
for d in ['sparse','dense']:
 arms={m:[r for r in full if r['case']==d and r['mode']==m]for m in modes}
 assert all(len(rr)==3 for rr in arms.values())
 refs={m:{r['trial']:r for r in rr}for m,rr in arms.items()}
 out={}
 for m,rs in arms.items():
    assert all(r['seed_sha256']==refs['ntfs3'][r['trial']]['seed_sha256']for r in rs)
    q={k:st.median(f(r)for r in rs)for k,f in metrics.items()}
    q['wins_stock']={k:sum(f(r)<f(refs['ntfs3'][r['trial']])for r in rs)for k,f in metrics.items()}
    if m=='wide16':q['wins_large16']={k:sum(f(r)<f(refs['large16'][r['trial']])for r in rs)for k,f in metrics.items()}
    q['flushes']=[r['warm_flush']for r in rs];q['actual_wb_owners']=[r['large']['wb_owners']for r in rs]if m not in ('ntfs3','base')else None
    out[m]=q
 stats[d]=out
print(json.dumps(dict(status='cache-at-start diagnostic; no pin/no general reclaim claim; same module and checked contract',module_sha256=module,stock_sha256=next(iter(stock)),rows=len(allrows),acks=sum(r.get('session',{}).get('acknowledgements',0)for r in allrows),stats=stats,logs=groups),separators=(',',':')))
