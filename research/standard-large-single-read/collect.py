#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect single-request read qualification, paired timing, and exact failures."""
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
spec=[('large-single-smoke.log','LARGE_SINGLE_READ_ROW ',4,'LARGE_SINGLE_READ_PASS'),
      ('large-single-compare.log','LARGE_SINGLE_READ_ROW ',40,'LARGE_SINGLE_READ_PASS'),
      ('large-single-eio.log','LARGE_SINGLE_FAULT_ROW ',4,'LARGE_SINGLE_FAULT_PASS'),
      ('large-single-qual.log','LARGE_SINGLE_QUAL_ROW ',30,'LARGE_SINGLE_QUAL_PASS')]
sha=lambda b:hashlib.sha256(b).hexdigest()
module=sha((a.lab/'large-single-draft'/'rust_ntfs.ko').read_bytes())
old=sha((a.lab/'read-window-candidate'/'rust_ntfs.ko').read_bytes())
all_rows=[];logs={};full={}
for name,tag,n,done in spec:
 data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines()
 rows=[json.loads(l[len(tag):])for l in lines if l.startswith(tag)]
 assert len(rows)==n and any(l.startswith(done)for l in lines),(name,tag,len(rows))
 full[tag+name]=rows;all_rows+=rows;xs=[]
 for row in rows:
    assert row['module_sha256']==(old if row.get('mode')=='oldwave'else module)
    x=dict(row)
    if 'phases' in x:
        x['phases']=[dict({k:v for k,v in ph.items() if k!='call_ns'},
                            call_ns_stats=dict(count=len(ph['call_ns']),sum=sum(ph['call_ns']),median=st.median(ph['call_ns']),min=min(ph['call_ns']),max=max(ph['call_ns'])))for ph in x['phases']]
    xs.append(x)
 logs[tag+name]=dict(raw_sha256=sha(data),rows=xs)
rows=full['LARGE_SINGLE_READ_ROW large-single-compare.log'];stats={}
modes=('oldwave','group16','bypass16','direct16')
for density in ('sparse','dense'):
 stats[density]={}
 for workload in ('seq','random'):
    arms={m:[r for r in rows if r['density']==density and r['workload']==workload and r['mode']==m]for m in modes}
    assert all(len(rr)==(3 if workload=='random'else 2) for rr in arms.values())
    baseline={r['trial']:r for r in arms['oldwave']};out={}
    for m,rs in arms.items():
        assert all(r['seed_sha256']==baseline[r['trial']]['seed_sha256']for r in rs)
        out[m]=dict(cold_ns=st.median(r['phases'][0]['ns']for r in rs),warm_ns=st.median(r['phases'][1]['ns']for r in rs),
                    cpu_cold_ns=st.median(r['phases'][0]['cpu_ns']for r in rs),mount_ns=st.median(r['open']['ns']for r in rs),
                    wins=sum(r['phases'][0]['ns']<baseline[r['trial']]['phases'][0]['ns']for r in rs),
                    bios=[r.get('grouped',r.get('wave',r.get('large',{}))).get('bios',r.get('large',{}).get('read_bios',0))for r in rs])
    stats[density][workload]=out
ack=sum(x.get('session',{}).get('acknowledgements',0)for x in all_rows)
result=dict(base='c443aab604b310791fa56e7041dd75e6e36cc511',module_sha256=module,old_wave_module_sha256=old,
            manifest_sha256=sha((a.lab/'large-single-draft.json').read_bytes()),
            status='explicit synthetic single request NORMAL only; no default; no recovery claim',rows=len(all_rows),all_checked_data_acknowledgements=ack,stats=stats,logs=logs)
print(json.dumps(result,separators=(',',':')))
