#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect exact matched read cold/warm/open; native modes contextual."""
import argparse,hashlib,json,math,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
sha=lambda b:hashlib.sha256(b).hexdigest();module=sha((a.lab/'wide-data-draft-v3'/'rust_ntfs.ko').read_bytes())
allrows=[];logs={};modules={}
for name,n in [('large-native-read-smoke.log',3),('large-native-read-matrix.log',36)]:
 data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines()
 rows=[json.loads(l.split(' ',1)[1])for l in lines if l.startswith('LARGE_NATIVE_READ_ROW ')]
 assert len(rows)==n and 'LARGE_NATIVE_READ_PASS'in lines,(name,len(rows))
 out=[]
 for r in rows:
    m=r['mode'];modules.setdefault(m,set()).add(r['module_sha256']);assert r['exact_read'] and r['image_unchanged']
    assert r['open']['write_sectors']==r['open']['flushes']==0 and len(r['phases'])==2
    for p in r['phases']:
        calls=128 if r['workload']=='seq'else 256;size=(16<<20)if r['workload']=='seq'else(1<<20)
        assert p['calls']==calls==len(p['call_ns']) and p['bytes']==size and p['write_sectors']==p['flushes']==0 and p['ns']>0 and p['cpu_ns']>0,p
    assert r['phases'][1]['read_sectors']==0
    if m=='road':assert r['module_sha256']==module and r['session']['acknowledgements']==0 and r['standard']['pages']==0
    x=dict(r);x['phases']=[]
    for ph in r['phases']:
        y=dict(ph);times=sorted(y.pop('call_ns'));y['call_median_ns']=st.median(times);y['call_p95_ns']=times[math.ceil(.95*len(times))-1];y['call_max_ns']=times[-1];x['phases'].append(y)
    out.append(x)
 allrows+=out;logs[name]=dict(raw_sha256=sha(data),rows=out)
assert set(modules)=={'road','ntfs3','ntfs'}and all(len(s)==1 for s in modules.values())
metrics={'open_ns':lambda r:r['open']['ns']}
for i,t in enumerate(('cold','warm')):
 for k in ('ns','cpu_ns','call_median_ns','call_p95_ns','call_max_ns','read_sectors'):
    metrics[t+'_'+k]=lambda r,i=i,k=k:r['phases'][i][k]
full=logs['large-native-read-matrix.log']['rows'];stats={}
for d in ['sparse','dense']:
 stats[d]={}
 for w in ['seq','random']:
    arms={m:[r for r in full if r['density']==d and r['workload']==w and r['mode']==m]for m in modules}
    assert all(len(rr)==3 for rr in arms.values())
    refs={m:{r['trial']:r for r in rr}for m,rr in arms.items()}
    stats[d][w]={}
    for m,rs in arms.items():
        assert all(r['seed_sha256']==refs['ntfs3'][r['trial']]['seed_sha256']for r in rs)
        z={k:st.median(f(r)for r in rs)for k,f in metrics.items()}
        if m=='road':z['paired_wins']={n:{k:sum(f(r)<f(refs[n][r['trial']])for r in rs)for k,f in metrics.items()}for n in ('ntfs3','ntfs')}
        stats[d][w][m]=z
print(json.dumps(dict(status='ordinary no-write read comparison; all images exact unchanged; conditional NORMAL only',rows=len(allrows),modules={k:next(iter(v))for k,v in modules.items()},stats=stats,logs=logs),separators=(',',':')))
