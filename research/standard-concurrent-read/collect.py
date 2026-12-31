#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect exact concurrent random read scaling and existing aggregate lock phases."""
import argparse,hashlib,json,math,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
sha=lambda b:hashlib.sha256(b).hexdigest();module=sha((a.lab/'single-phase-draft-v1'/'rust_ntfs.ko').read_bytes())
allrows=[];logs={};stock=set();keys=('lock_ns','preflight_ns','alloc_ns','prepare_ns','submit_ns','post_ns','cleanup_ns')
for name,n in [('concurrent-read-smoke.log',4),('concurrent-read-matrix.log',36)]:
 data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines()
 rows=[json.loads(l.split(' ',1)[1])for l in lines if l.startswith('CONCURRENT_READ_ROW ')];assert len(rows)==n and 'CONCURRENT_READ_PASS'in lines
 out=[]
 for r in rows:
    assert r['exact_read'] and r['image_unchanged'] and r['open']['write_sectors']==r['open']['flushes']==0
    assert len(r['phases'])==2 and all(p['calls']==256 and p['bytes']==1<<20 and p['workers']==r['workers'] and p['write_sectors']==p['flushes']==0 for p in r['phases'])
    assert [p['read_sectors']for p in r['phases']]==[2048,0]
    if r['mode']=='road':
        assert r['module_sha256']==module and r['session']['acknowledgements']==0 and r['single']['direct']==256 and r['single']['fallback']==r['single']['fail']==0
        ph=r['single_phase'];assert all(ph[j]==256 for j in ('calls','preflights','allocs','prepared','submits')) and ph['total_ns']==sum(ph[j]for j in keys)
    else:stock.add(r['module_sha256'])
    x=dict(r);x['phases']=[]
    for ph in r['phases']:
        y=dict(ph);times=sorted(y.pop('call_ns'));assert len(times)==256
        y['call_median_ns']=st.median(times);y['call_p95_ns']=times[math.ceil(.95*len(times))-1];y['call_max_ns']=times[-1];x['phases'].append(y)
    out.append(x)
 allrows+=out;logs[name]=dict(raw_sha256=sha(data),rows=out)
assert len(stock)==1
full=logs['concurrent-read-matrix.log']['rows'];stats={}
for d in ['sparse','dense']:
 stats[d]={}
 for w in [1,2,4]:
    arms={m:[r for r in full if r['density']==d and r['workers']==w and r['mode']==m]for m in ('road','ntfs3')};assert all(len(rs)==3 for rs in arms.values())
    ref={r['trial']:r for r in arms['ntfs3']};out={}
    for m,x in arms.items():
        assert all(r['seed_sha256']==ref[r['trial']]['seed_sha256']for r in x)
        q={t+'_'+k:st.median(r['phases'][i][k]for r in x)for i,t in enumerate(('cold','warm'))for k in ('ns','cpu_ns','worker_cpu_ns','call_median_ns','call_p95_ns','call_max_ns')}
        if m=='road':q['single_phase']={k:st.median(r['single_phase'][k]for r in x)for k in x[0]['single_phase']}
        out[m]=q
    stats[d][str(w)]=out
print(json.dumps(dict(status='exact no-write concurrent read diagnostic; aggregate lock wait may exceed wall; no changed path',module_sha256=module,stock_sha256=next(iter(stock)),rows=len(allrows),stats=stats,logs=logs),separators=(',',':')))
