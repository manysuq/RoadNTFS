#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read profile evidence; raw logs retain every pread sample."""
import argparse,hashlib,json,math,statistics
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('lab',type=Path);a=p.parse_args()
def rows(log):
    b=(a.lab/log).read_bytes()
    out=[json.loads(l.split(' ',1)[1]) for l in b.decode(errors='replace').splitlines() if l.startswith('READ_COMPARE_ROW ')]
    return out,dict(path=log,sha256=hashlib.sha256(b).hexdigest(),bytes=len(b))
def compact(x):
    x=dict(x);phases=[]
    for q in x['phases']:
        q=dict(q);samples=sorted(q.pop('call_ns'))
        q.update(call_p50_ns=statistics.median(samples),call_p95_ns=samples[math.ceil(0.95*len(samples))-1],call_max_ns=samples[-1])
        phases.append(q)
    x['phases']=phases;return x
smoke,sd=rows('read-profile-smoke.log');base,bd=rows('read-profile-baseline.log')
assert len(smoke)==2 and len(base)==24
agg=[]
for density in ('sparse','dense'):
 for work in ('seq','random'):
    subset=[x for x in base if x['density']==density and x['workload']==work];assert len(subset)==6
    assert len(set(x['seed_sha256'] for x in subset))==1 and len(set(x['guest_sha256']for x in subset))==1
    stat={}
    for mode in ('road','ntfs3'):
        rs=[compact(x)for x in subset if x['mode']==mode];assert len(rs)==3
        assert all(x['exact_read']for x in rs)
        if mode=='road':assert all(x['image_unchanged'] and x['standard']['batches']==x['session']['acknowledgements']==0 for x in rs)
        mp=round(statistics.median(x['open']['ns'] for x in rs)/1e6,6)
        phs=[]
        for i in (0,1):
            ph={k:round(statistics.median(x['phases'][i][k]for x in rs)/1e6,6)for k in ('ns','cpu_ns','call_p50_ns','call_p95_ns','call_max_ns')}
            ph['sectors']=[x['phases'][i]['read_sectors']for x in rs]
            phs.append(ph)
        stat[mode]=dict(mount_ms=mp,phases_ms=phs,fill_reads=[x.get('standard',{}).get('fill_reads')for x in rs])
    agg.append(dict(density=density,workload=work,stats=stat))
print(json.dumps(dict(smoke=[compact(x)for x in smoke],rows=[compact(x)for x in base],summary=agg,logs=[sd,bd]),sort_keys=True))
