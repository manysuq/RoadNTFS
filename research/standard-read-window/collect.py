#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect bounded window matrix and actual EIO/coherence evidence."""
import argparse,hashlib,json,math,statistics
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('lab',type=Path);a=p.parse_args()
H=a.lab
def rows(file,tag):
    b=(H/file).read_bytes();out=[json.loads(line[len(tag)+1:]) for line in b.decode(errors='replace').splitlines() if line.startswith(tag+' ')]
    return out,dict(path=file,sha256=hashlib.sha256(b).hexdigest(),bytes=len(b))
def compact(x):
    x=dict(x);phases=[]
    for q in x['phases']:
        q=dict(q);samples=sorted(q.pop('call_ns'))
        q.update(call_p50_ns=statistics.median(samples),call_p95_ns=samples[math.ceil(0.95*len(samples))-1],call_max_ns=samples[-1])
        phases.append(q)
    x['phases']=phases;return x
seq,sd=rows('read-window-seq.log','READ_WINDOW_ROW')
random,rd=rows('read-window-random-control.log','READ_WINDOW_ROW')
smoke,sm=rows('read-window-smoke.log','READ_WINDOW_ROW')
qs,qsd=rows('read-window-qual-sparse.log','READ_WINDOW_QUAL_ROW')
qd,qdd=rows('read-window-qual-dense.log','READ_WINDOW_QUAL_ROW')
large,ld=rows('read-window-large-eio.log','READ_WINDOW_FAULT_ROW')
reg,rg=rows('read-window-regression-eio.log','READ_WINDOW_REGRESSION_ROW')
assert (len(seq),len(random),len(smoke),len(qs),len(qd),len(large),len(reg))==(32,8,2,13,5,4,12)
files=[sd,rd,sm,qsd,qdd,ld,rg]
for name in ('read-window-kbuild.log','read-window-qual-run.log','read-window-matrix.log'):
 b=(H/name).read_bytes();files.append(dict(path=name,sha256=hashlib.sha256(b).hexdigest(),bytes=len(b)))
assert all(x['wave']['pages']==128 and x['wave']['max']==128 and x['wave']['bios']==2 and
           x['wave']['submitted']==x['wave']['drained']==x['wave']['fail']==1 and x['wave']['fallback']==0 for x in large)
summary=[];pairs=[]
for density in ('sparse','dense'):
    subset=[x for x in seq if x['density']==density];assert len(subset)==16
    assert len(set(x['seed_sha256'] for x in subset))==1 and len(set(x['guest_sha256']for x in subset))==1
    assert all(x['exact_read']and x['image_unchanged']for x in subset)
    for x in subset:
        assert x['phases'][0]['read_sectors']==32768 and x['phases'][1]['read_sectors']==0 and all(q['write_sectors']==q['flushes']==0 for q in x['phases'])
        if x['mode']!='ntfs3':
            n=int(x['mode'][1:]);wa=x['wave']
            assert x['standard']['batches']==x['session']['acknowledgements']==0 and x['standard']['fill_reads']==4096 and x['window']==dict(requested=n)
            assert wa==dict(attempts=4096//n,submitted=4096//n,pages=4096,bios=4096//n+2,drained=4096//n,max=n,fallback=0,scalar_pages=0,alloc_scalar_pages=0,single_pages=0,fail=0),wa
    for trial in range(1,5):
        q={x['mode']:x for x in subset if x['trial']==trial}
        assert set(q)=={'w32','w64','w128','ntfs3'} and len(set(q[m]['module_sha256']for m in ('w32','w64','w128')))==1
        assert all(x['order']==q['w32']['order']for x in q.values())
        pairs.append(dict(density=density,trial=trial,order=q['w32']['order'],
                          cold_ns={m:x['phases'][0]['ns']for m,x in q.items()},warm_ns={m:x['phases'][1]['ns']for m,x in q.items()}))
    stat={}
    for mode in ('w32','w64','w128','ntfs3'):
        rs=[compact(x)for x in subset if x['mode']==mode];assert len(rs)==4
        phs=[]
        for i in (0,1):
            ph={k:round(statistics.median(x['phases'][i][k]for x in rs)/1e6,6)for k in ('ns','cpu_ns','call_p50_ns','call_p95_ns','call_max_ns')}
            ph['sectors']=[x['phases'][i]['read_sectors']for x in rs]
            phs.append(ph)
        stat[mode]=dict(mount_ms=round(statistics.median(x['open']['ns'] for x in rs)/1e6,6),phases_ms=phs)
    quad=pairs[-4:]
    wins={m:{v:sum(x['cold_ns'][m]<x['cold_ns'][v]for x in quad)for v in ('w32','w64','ntfs3') if m!=v}for m in ('w64','w128')}
    summary.append(dict(density=density,stats=stat,wins=wins))
for x in random:
    assert x['exact_read'] and x['image_unchanged'] and x['phases'][0]['read_sectors']==2048 and x['phases'][1]['read_sectors']==0
    assert all(q['write_sectors']==q['flushes']==0 for q in x['phases'])
    if x['mode']!='ntfs3':
        n=int(x['mode'][1:]);assert x['window']==dict(requested=n)
        assert x['wave']==dict(attempts=0,submitted=0,pages=0,bios=0,drained=0,max=0,fallback=0,scalar_pages=0,alloc_scalar_pages=0,single_pages=256,fail=0)
print(json.dumps(dict(seq=[compact(x)for x in seq],random_controls=[compact(x)for x in random],smoke=[compact(x)for x in smoke],qualification=qs+qd,large_eio=large,regression_eio=reg,summary=summary,pairs=pairs,raw_logs=files),sort_keys=True))
