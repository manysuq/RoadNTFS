#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect larger-folio synthetic writer/read qualification and paired timing."""
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
spec=[('large-folio-read16.log','LARGE_FOLIO_READ_ROW ',4,'LARGE_FOLIO_READ_PASS'),
      ('large-folio-read4.log','LARGE_FOLIO_READ_ROW ',4,'LARGE_FOLIO_READ_PASS'),
      ('large-folio-smoke.log','LARGE_FOLIO_ROW ',2,'LARGE_FOLIO_PASS'),
      ('large-folio-g128.log','LARGE_FOLIO_ROW ',24,'LARGE_FOLIO_PASS'),
      ('large-folio-g8.log','LARGE_FOLIO_ROW ',24,'LARGE_FOLIO_PASS'),
      ('large-folio-qual.log','LARGE_FOLIO_QUAL_ROW ',24,'LARGE_FOLIO_QUAL_PASS'),
      ('large-folio-eio.log','LARGE_FOLIO_FAULT_ROW ',10,'LARGE_FOLIO_FAULT_PASS')]
sha=lambda b:hashlib.sha256(b).hexdigest()
module=sha((a.lab/'large-folio-draft'/'rust_ntfs.ko').read_bytes())
logs={};full={}
for name,tag,n,done in spec:
 data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines()
 rows=[json.loads(l[len(tag):])for l in lines if l.startswith(tag)]
 assert len(rows)==n and any(l.startswith(done)for l in lines),(name,len(rows))
 full[name]=rows;xs=[]
 for row in rows:
    if row['mode']!='ntfs3':assert row['module_sha256']==module,row
    x=dict(row)
    for k in ('pwrite_ns','fsync_ns'):
        if k in x:
            v=x.pop(k);x[k+'_stats']=dict(count=len(v),sum=sum(v),median=st.median(v),min=min(v),max=max(v))
    if 'phases' in x:
        x['phases']=[dict({k:v for k,v in ph.items() if k!='call_ns'},
                            call_ns_stats=dict(count=len(ph['call_ns']),sum=sum(ph['call_ns']),median=st.median(ph['call_ns']),min=min(ph['call_ns']),max=max(ph['call_ns'])))for ph in x['phases']]
    xs.append(x)
 logs[name]=dict(raw_sha256=sha(data),rows=xs)
stats={};wins={m:0 for m in ('large4','large16','ntfs3')}
for n in (128,8):
 rows=full[f'large-folio-g{n}.log'];stats[str(n)]={}
 for density in ('sparse','dense'):
    arms={m:[]for m in ('base','large4','large16','ntfs3')}
    for r in rows:
        if r['case']==density:arms[r['mode']].append(r)
    assert all(len(rr)==3 for rr in arms.values())
    baseline={r['trial']:r for r in arms['base']};out={}
    for m,rs in arms.items():
        assert all(r['seed_sha256']==baseline[r['trial']]['seed_sha256']for r in rs)
        w=sum(r['warm_ns']<baseline[r['trial']]['warm_ns']for r in rs)
        if m in wins:wins[m]+=w
        out[m]=dict(warm_ns=st.median(r['warm_ns']for r in rs),pwrite_ns=st.median(sum(r['pwrite_ns'])for r in rs),
                    fsync_ns=st.median(sum(r['fsync_ns'])for r in rs),mount_ns=st.median(r['mount_ns']for r in rs),
                    drain_ns=st.median(r['drain_ns']for r in rs),wins=w)
    stats[str(n)][density]=out
all_rows=[x for f in full.values()for x in f]
ack=sum(x.get('session',{}).get('acknowledgements',0)for x in all_rows)
result=dict(base='3b6c4e875518633cbef2b76a752ada09064171cf',module_sha256=module,
            manifest_sha256=sha((a.lab/'large-folio-draft.json').read_bytes()),
            status='explicit synthetic opt-in only; grouped read follow-up separate; no default',
            rows=len(all_rows),all_checked_data_acknowledgements=ack,stats=stats,paired_wins=wins,logs=logs)
print(json.dumps(result,separators=(',',':')))
