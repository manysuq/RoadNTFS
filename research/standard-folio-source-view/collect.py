#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect order-zero source-view regression; not a new speed claim."""
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
spec=[('source-view-smoke.log','SOURCE_VIEW_ROW ',2,'SOURCE_VIEW_PASS'),
      ('source-view-g128.log','SOURCE_VIEW_ROW ',12,'SOURCE_VIEW_PASS'),
      ('source-view-g8.log','SOURCE_VIEW_ROW ',12,'SOURCE_VIEW_PASS'),
      ('source-view-partial.log','SOURCE_VIEW_PARTIAL_ROW ',8,'SOURCE_VIEW_PARTIAL_PASS'),
      ('source-view-coherence.log','DIRECT_QUAL_ROW ',12,'DIRECT_QUAL_PASS'),
      ('source-view-eio.log','DIRECT_FAULT_ROW ',10,'DIRECT_FAULT_PASS')]
sha=lambda b:hashlib.sha256(b).hexdigest()
module=sha((a.lab/'source-view-stage'/'rust_ntfs.ko').read_bytes())
prior=sha((a.lab/'read-window-candidate'/'rust_ntfs.ko').read_bytes())
full={};compact={}
for name,tag,n,done in spec:
 data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines()
 rows=[json.loads(l[len(tag):])for l in lines if l.startswith(tag)]
 assert len(rows)==n and any(l.startswith(done)for l in lines),(name,len(rows))
 full[name]=rows;xs=[]
 for row in rows:
    if row['mode']=='base':assert row['module_sha256']==prior
    elif row['mode']!='ntfs3':assert row['module_sha256']==module,row
    x=dict(row)
    for k in ('pwrite_ns','fsync_ns'):
        if k in x:
            v=x.pop(k);x[k+'_stats']=dict(count=len(v),sum=sum(v),median=st.median(v),min=min(v),max=max(v))
    xs.append(x)
 compact[name]=dict(raw_sha256=sha(data),rows=xs)
stats={}
for n in (128,8):
 stats[str(n)]={}
 for density in ('sparse','dense'):
    rs=[r for r in full[f'source-view-g{n}.log']if r['case']==density]
    arms={m:[r for r in rs if r['mode']==m]for m in ('base','view','ntfs3')}
    assert all(len(rr)==2 for rr in arms.values()) and len({r['seed_sha256']for r in rs})==1
    stats[str(n)][density]={m:dict(warm_ns=st.median(r['warm_ns']for r in rr),
         pwrite_ns=st.median(sum(r['pwrite_ns'])for r in rr),fsync_ns=st.median(sum(r['fsync_ns'])for r in rr),
         mount_ns=st.median(r['mount_ns']for r in rr),drain_ns=st.median(r['drain_ns']for r in rr))for m,rr in arms.items()}
all_rows=[x for f in full.values()for x in f]
view_rows=[r for r in all_rows if r['mode'] not in ('base','ntfs3')]
ack=sum(x.get('session',{}).get('acknowledgements',0)for x in view_rows)
plan=(a.lab/'source-view-plan.log').read_text();assert 'FOLIO_VIEW_PLAN_PASS\noracle_checks=1378744' in plan
result=dict(base='b4721a5fb651c3c0c43b62159c7091f3cff694a1',purpose='qualified order0 representation only; no larger mutable folios',
            module_sha256=module,base_module_sha256=prior,manifest_sha256=sha((a.lab/'source-view-candidate.json').read_bytes()),
            rows=len(all_rows),view_checked_acknowledgements=ack,host_shape_checks=1378744,stats=stats,logs=compact)
print(json.dumps(result,separators=(',',':')))
