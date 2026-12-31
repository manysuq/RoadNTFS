#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect chunk transport qualification/probe and identical matched write timing."""
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
spec=[('large-chunk-qual.log','LARGE_CHUNK_QUAL_ROW ',30,'LARGE_CHUNK_QUAL_PASS'),
      ('large-chunk-qual.log','LARGE_CHUNK_FAULT_ROW ',10,'LARGE_CHUNK_FAULT_PASS'),
      ('large-chunk-probe.log','LARGE_CHUNK_MISS_ROW ',8,'LARGE_CHUNK_MISS_PASS'),
      ('large-chunk-smoke.log','LARGE_CHUNK_ROW ',3,'LARGE_CHUNK_PASS'),
      ('large-chunk-g128.log','LARGE_CHUNK_ROW ',36,'LARGE_CHUNK_PASS'),
      ('large-chunk-g8.log','LARGE_CHUNK_ROW ',36,'LARGE_CHUNK_PASS')]
sha=lambda b:hashlib.sha256(b).hexdigest()
module=sha((a.lab/'large-chunk-draft'/'rust_ntfs.ko').read_bytes())
probe=sha((a.lab/'large-chunk-probe'/'rust_ntfs.ko').read_bytes())
all_rows=[];logs={};full={};stock=set()
for name,tag,n,done in spec:
 data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines()
 rows=[json.loads(l[len(tag):])for l in lines if l.startswith(tag)]
 assert len(rows)==n and any(l.startswith(done)for l in lines),(name,tag,len(rows))
 full[tag+name]=rows;all_rows+=rows;xs=[]
 for row in rows:
    if row.get('mode')=='ntfs3':stock.add(row['module_sha256'])
    else:assert row['module_sha256']==(probe if tag=='LARGE_CHUNK_MISS_ROW 'else module),row
    x=dict(row)
    for k in ('pwrite_ns','fsync_ns'):
        if k in x:
            t=x.pop(k);x[k+'_stats']=dict(count=len(t),sum=sum(t),median=st.median(t),min=min(t),max=max(t))
    xs.append(x)
 logs[tag+name]=dict(raw_sha256=sha(data),rows=xs)
assert len(stock)==1
modes=('base','large4','chunk4','large16','chunk16','ntfs3')
stats={};wins={'chunk4':0,'chunk16':0};fwins=dict(wins)
for g in (128,8):
 rows=full[f'LARGE_CHUNK_ROW large-chunk-g{g}.log'];stats[str(g)]={}
 for density in ('sparse','dense'):
    arms={m:[r for r in rows if r['case']==density and r['mode']==m]for m in modes}
    assert all(len(rr)==3 for rr in arms.values())
    baseline={r['trial']:r for r in arms['base']};out={}
    stockref={r['trial']:r for r in arms['ntfs3']}
    for m,rs in arms.items():
        assert all(r['seed_sha256']==baseline[r['trial']]['seed_sha256']for r in rs)
        z=dict(warm_ns=st.median(r['warm_ns']for r in rs),pwrite_ns=st.median(sum(r['pwrite_ns'])for r in rs),
               fsync_ns=st.median(sum(r['fsync_ns'])for r in rs),drain_ns=st.median(r['drain_ns']for r in rs),
               mount_ns=st.median(r['mount_ns']for r in rs),wins_stock=sum(r['warm_ns']<stockref[r['trial']]['warm_ns']for r in rs))
        if m.startswith('chunk'):
            ref={r['trial']:r for r in arms['large'+m[5:]]}
            w=sum(r['warm_ns']<ref[r['trial']]['warm_ns']for r in rs)
            fw=sum(sum(r['fsync_ns'])<sum(ref[r['trial']]['fsync_ns'])for r in rs)
            wins[m]+=w;fwins[m]+=fw
            z.update(paired_wins=w,fsync_paired_wins=fw,adds=st.median(r['chunks']['adds']for r in rs),
                     actual_bvec=st.median(r['chunks']['actual']for r in rs),pages=st.median(r['chunks']['pages']for r in rs))
        out[m]=z
    stats[str(g)][density]=out
ack=sum(x.get('session',{}).get('acknowledgements',0)for x in all_rows)
interrupted=(a.lab/'large-chunk-g8-interleaved.log').read_bytes()
assert interrupted.count(b'LARGE_CHUNK_ROW ')==4 and b'ValueError: guest gate failed' in interrupted
assert b'SWAP_NTFS3_READO[' in interrupted and b'NLY=PASS' in interrupted
result=dict(aborted_native_serial_attempt=dict(raw_sha256=sha(interrupted),qualified_prefix_excluded=4,reason='native readonly PASS marker interrupted by kernel clocksource INFO; entire matrix rerun with readonly console loglevel5; strict gate unchanged'),base='14a203d2763d20dda59eea8addf25217cc2a3757',module_sha256=module,probe_sha256=probe,stock_sha256=next(iter(stock)),
            manifest_sha256=sha((a.lab/'large-chunk-draft.json').read_bytes()),probe_manifest_sha256=sha((a.lab/'large-chunk-probe.json').read_bytes()),
            status='explicit synthetic owner-chunk transport only; no default; no recovery claim',rows=len(all_rows),all_checked_data_acknowledgements=ack,
            stats=stats,paired_wins=wins,paired_fsync_wins=fwins,logs=logs)
print(json.dumps(result,separators=(',',':')))
