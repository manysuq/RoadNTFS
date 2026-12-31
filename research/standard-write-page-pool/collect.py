#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect verified pool experiment rows; full per-call arrays remain in raw logs."""
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
spec=[('page-pool-smoke.log','WRITE_POOL_ROW ',2,'WRITE_POOL_PASS'),
      ('page-pool-g128.log','WRITE_POOL_ROW ',24,'WRITE_POOL_PASS'),
      ('page-pool-g8.log','WRITE_POOL_ROW ',24,'WRITE_POOL_PASS'),
      ('page-pool-probes.log','WRITE_POOL_ROW ',4,'WRITE_POOL_PASS'),
      ('page-pool-qual.log','WRITE_POOL_QUAL_ROW ',18,'WRITE_POOL_QUAL_PASS'),
      ('page-pool-eio.log','WRITE_POOL_FAULT_ROW ',10,'WRITE_POOL_FAULT_PASS')]
sha=lambda b:hashlib.sha256(b).hexdigest()
module=sha((a.lab/'page-pool-v3-candidate'/'rust_ntfs.ko').read_bytes())
logs={};full={}
for name,tag,n,done in spec:
    data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines()
    rows=[json.loads(l[len(tag):])for l in lines if l.startswith(tag)]
    assert len(rows)==n and any(l.startswith(done)for l in lines),(name,len(rows))
    for row in rows:
        if row.get('mode')!='ntfs3':assert row['module_sha256']==module,(name,row)
    full[name]=rows
    compact=[]
    for row in rows:
        x=dict(row)
        for k in ('pwrite_ns','fsync_ns'):
            if k in x:
                v=x.pop(k);x[k+'_stats']=dict(count=len(v),sum=sum(v),median=st.median(v),min=min(v),max=max(v))
        compact.append(x)
    logs[name]=dict(raw_sha256=sha(data),rows=compact)
stats={}
wins={m:0 for m in ('pool8','pool32','ntfs3')}
for n in (128,8):
    rows=full[f'page-pool-g{n}.log'];stats[str(n)]={}
    for density in ('sparse','dense'):
        arms={m:[]for m in ('direct','pool8','pool32','ntfs3')}
        for r in rows:
            if r['case']==density:arms[r['mode']].append(r)
        assert all(len(rr)==3 for rr in arms.values())
        baseline={r['trial']:r for r in arms['direct']}
        out={}
        for m,rs in arms.items():
            assert all(r['seed_sha256']==baseline[r['trial']]['seed_sha256']for r in rs)
            w=sum(r['warm_ns']<baseline[r['trial']]['warm_ns']for r in rs)
            if m in wins:wins[m]+=w
            out[m]=dict(warm_ns=st.median(r['warm_ns']for r in rs),
                        pwrite_ns=st.median(sum(r['pwrite_ns'])for r in rs),
                        fsync_ns=st.median(sum(r['fsync_ns'])for r in rs),
                        mount_ns=st.median(r['mount_ns']for r in rs),
                        drain_ns=st.median(r['drain_ns']for r in rs),wins=w)
        stats[str(n)][density]=out
all_rows=[x for f in full.values()for x in f]
ack=sum(x.get('session',{}).get('acknowledgements',0)for x in all_rows)
result=dict(base='b4721a5fb651c3c0c43b62159c7091f3cff694a1',diagnostic='44b257a2632534e63391e60a991c1fd51628bcd7',
            module_sha256=module,manifest_sha256=sha((a.lab/'page-pool-v3-candidate.json').read_bytes()),
            status='mixed; not promoted; original direct route retained',rows=len(all_rows),all_checked_data_acknowledgements=ack,
            stats=stats,paired_wins= wins,logs=logs)
print(json.dumps(result,separators=(',',':')))
