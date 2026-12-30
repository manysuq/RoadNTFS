#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect verified read-wave matrix and correctness; raw logs retain every pread."""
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
matrix,md=rows('read-wave-matrix.log','READ_WAVE_ROW')
smoke,sd=rows('read-wave-smoke.log','READ_WAVE_ROW')
qual,qd=rows('read-wave-qual.log','READ_WAVE_QUAL_ROW')
raw,rd=rows('read-wave-raw-refault.log','READ_WAVE_QUAL_ROW')
fault,fd=rows('read-wave-eio.log','READ_WAVE_FAULT_ROW')
cold,cd=rows('read-wave-cold-admission.log','READ_WAVE_COLD_ADMISSION_ROW')
assert (len(matrix),len(smoke),len(qual),len(raw),len(fault),len(cold))==(36,2,10,4,12,13)
files=[md,sd,qd,rd,fd,cd]
for name in ('read-wave-cold-admission-harness-tag.log','read-wave-kbuild.log'):
    b=(H/name).read_bytes();files.append(dict(path=name,sha256=hashlib.sha256(b).hexdigest(),bytes=len(b)))
assert all(x['whole_128MiB_unchanged'] for x in cold)
summary=[];pairs=[]
for density in ('sparse','dense'):
 for work in ('seq','random'):
    subset=[x for x in matrix if x['density']==density and x['workload']==work];assert len(subset)==9
    assert len(set(x['seed_sha256'] for x in subset))==1 and len(set(x['guest_sha256']for x in subset))==1
    assert all(x['exact_read']and x['image_unchanged']for x in subset)
    sectors=32768 if work=='seq'else 2048
    for x in subset:
        assert x['phases'][0]['read_sectors']==sectors and x['phases'][1]['read_sectors']==0
        assert all(q['write_sectors']==q['flushes']==0 for q in x['phases'])
        if x['mode']!='ntfs3':assert x['standard']['batches']==x['session']['acknowledgements']==0
        if x['mode']=='wave':
            wa=x['wave']
            if work=='seq':assert wa==dict(attempts=128,submitted=128,pages=4096,bios=130,drained=128,max=32,fallback=0,scalar_pages=0,alloc_scalar_pages=0,single_pages=0,fail=0),wa
            else:assert wa==dict(attempts=0,submitted=0,pages=0,bios=0,drained=0,max=0,fallback=0,scalar_pages=0,alloc_scalar_pages=0,single_pages=256,fail=0),wa
    for trial in (1,2,3):
        q={x['mode']:x for x in subset if x['trial']==trial}
        assert set(q)=={'scalar','wave','ntfs3'} and q['scalar']['module_sha256']==q['wave']['module_sha256']
        assert all(x['order']==q['scalar']['order']for x in q.values())
        pairs.append(dict(density=density,workload=work,trial=trial,order=q['scalar']['order'],
                          cold_ns={m:x['phases'][0]['ns']for m,x in q.items()},warm_ns={m:x['phases'][1]['ns']for m,x in q.items()}))
    stat={}
    for mode in ('scalar','wave','ntfs3'):
        rs=[compact(x)for x in subset if x['mode']==mode];assert len(rs)==3
        phs=[]
        for i in (0,1):
            ph={k:round(statistics.median(x['phases'][i][k]for x in rs)/1e6,6)for k in ('ns','cpu_ns','call_p50_ns','call_p95_ns','call_max_ns')}
            ph['sectors']=[x['phases'][i]['read_sectors']for x in rs]
            phs.append(ph)
        stat[mode]=dict(mount_ms=round(statistics.median(x['open']['ns'] for x in rs)/1e6,6),phases_ms=phs,fill_reads=[x.get('standard',{}).get('fill_reads')for x in rs])
    trio=pairs[-3:]
    summary.append(dict(density=density,workload=work,stats=stat,
                        wave_cold_wins_scalar=sum(x['cold_ns']['wave']<x['cold_ns']['scalar']for x in trio),
                        wave_cold_wins_stock=sum(x['cold_ns']['wave']<x['cold_ns']['ntfs3']for x in trio)))
waves=[x['wave']for x in matrix if x['mode']=='wave']
tot={k:sum(x[k] for x in waves)for k in waves[0] if k!='max'};tot['max']=max(x['max']for x in waves)
print(json.dumps(dict(rows=[compact(x)for x in matrix],smoke=[compact(x)for x in smoke],qualification=qual,raw_refault=raw,actual_eio=fault,cold_admission=cold,summary=summary,pairs=pairs,wave_totals=tot,raw_logs=files),sort_keys=True))
