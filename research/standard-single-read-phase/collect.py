#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect exact measurement-only random read breakdown and existing mount counters."""
import argparse,hashlib,json,math,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
sha=lambda b:hashlib.sha256(b).hexdigest();module=sha((a.lab/'single-phase-draft-v1'/'rust_ntfs.ko').read_bytes())
allrows=[];logs={};modules={}
keys=('lock_ns','preflight_ns','alloc_ns','prepare_ns','submit_ns','post_ns','cleanup_ns')
for name,n in [('single-phase-smoke.log',6),('single-phase-random.log',18)]:
 data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines()
 rows=[json.loads(l.split(' ',1)[1])for l in lines if l.startswith('SINGLE_PHASE_ROW ')];assert len(rows)==n and 'SINGLE_PHASE_PASS'in lines
 out=[]
 for r in rows:
    m=r['mode'];modules.setdefault(m,set()).add(r['module_sha256']);assert r['exact_read'] and r['image_unchanged'] and r['open']['write_sectors']==r['open']['flushes']==0
    assert len(r['phases'])==2 and all(p['write_sectors']==p['flushes']==0 for p in r['phases']) and r['phases'][1]['read_sectors']==0
    if m=='road':
        assert r['module_sha256']==module and r['session']['acknowledgements']==0 and r['standard']['pages']==0
        ph=r['single_phase'];want=256 if r['workload']=='random'else 0
        assert all(ph[k]==want for k in ('calls','preflights','allocs','prepared','submits')) and ph['total_ns']==sum(ph[k]for k in keys)
        assert r['validation']['log_pages']==512 and r['validation']['log_batches']==16
    x=dict(r);x['phases']=[]
    for ph in r['phases']:
        y=dict(ph);times=sorted(y.pop('call_ns'));y['call_median_ns']=st.median(times);y['call_p95_ns']=times[math.ceil(.95*len(times))-1];y['call_max_ns']=times[-1];x['phases'].append(y)
    out.append(x)
 allrows+=out;logs[name]=dict(raw_sha256=sha(data),rows=out)
assert set(modules)=={'road','ntfs3','ntfs'}and all(len(s)==1 for s in modules.values())
full=logs['single-phase-random.log']['rows'];stats={}
for d in ['sparse','dense']:
 arms={m:[r for r in full if r['density']==d and r['mode']==m]for m in modules};assert all(len(rs)==3 for rs in arms.values())
 ref={r['trial']:r for r in arms['ntfs3']};out={}
 for m,x in arms.items():
    assert all(r['seed_sha256']==ref[r['trial']]['seed_sha256']for r in x)
    z=dict(open_ns=st.median(r['open']['ns']for r in x),cold_ns=st.median(r['phases'][0]['ns']for r in x),cold_cpu_ns=st.median(r['phases'][0]['cpu_ns']for r in x),warm_ns=st.median(r['phases'][1]['ns']for r in x))
    if m=='road':
        z['single_phase']={k:st.median(r['single_phase'][k]for r in x)for k in x[0]['single_phase']}
        z['submit_share']=st.median(r['single_phase']['submit_ns']/r['single_phase']['total_ns']for r in x)
        z['alloc_share']=st.median(r['single_phase']['alloc_ns']/r['single_phase']['total_ns']for r in x)
        z['log_ns']=st.median(r['validation']['log_ns']for r in x)
    out[m]=z
 stats[d]=out
print(json.dumps(dict(status='measurement-only wall phases: same checked path; no-write raw exact, not benchmark promotion',module_sha256=module,manifest_sha256=sha((a.lab/'single-phase-draft-v1.json').read_bytes()),rows=len(allrows),modules={k:next(iter(v))for k,v in modules.items()},stats=stats,logs=logs),separators=(',',':')))
