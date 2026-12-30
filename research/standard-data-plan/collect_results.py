#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Retain every raw matched observation, exact plan coverage and failure test."""
from pathlib import Path
import argparse,json,statistics
MOD={
    'standard':'fe3ce87c7742db4fb882cf6a2b4a1cbc052243893adf9ba553de594aedf644af',
    'candidate':'69645e0694e59295e493ecbeb64741808d1d230b8731ca345391c6fee0002711',
}
MODES=('standard','candidate','ntfs3')
DENSITIES=('sparse','dense')
def rows(p,tag):
    return [json.loads(l[len(tag)+1:]) for l in p.read_text().splitlines() if l.startswith(tag+' ')]
def ms(ns):
    return ns/1e6
def check(r):
    group=r['fsync_group'];mode=r['mode'];density=r['case']
    assert r['source_bytes']==1048576 and r['native_readonly'] and len(r['pwrite_ns'])==64
    assert r['acknowledged_groups']==len(r['fsync_ns'])==64//group
    if mode!='ntfs3':
        assert r['module_sha256']==MOD[mode] and r['exact_image'] and r['standard_reopen']
        c=r['counters'];assert c['rc']==c['errors']==c['fill_reads']==0 and c['pages']==256
        assert c['batches']==r['warm_flush']==64//group and r['warm_write_sectors']==2048
        assert c['members']==(64 if group==1 else 40)
    else:
        assert not r['exact_image'] and not r['standard_reopen'] and r['counters'] is None
    if mode=='candidate':
        p=r['census_plan'];assert p['groups']==(p['records']+3)//4
        assert p['bytes']==4096+16+1024*24 and 0<p['spans']<=p['groups']<=1024
    else:assert 'census_plan' not in r
def summarize(raw):
    assert len(raw)==36
    assert len({r['module_sha256'] for r in raw if r['mode']=='ntfs3'})==1
    assert len({r['guest_sha256'] for r in raw})==1
    for r in raw:check(r)
    summary=[]
    for group in (1,4):
        for density in DENSITIES:
            runs=[r for r in raw if r['fsync_group']==group and r['case']==density]
            assert len(runs)==9 and len({r['seed_sha256'] for r in runs})==1
            for trial in (1,2,3):
                paired=[r for r in runs if r['trial']==trial]
                assert len(paired)==3 and {r['mode'] for r in paired}==set(MODES)
                order=list(MODES);rot=(trial-1+(density=='dense'))%3
                order=order[rot:]+order[:rot]
                assert [r['mode'] for r in paired]==order and all(r['order']==order for r in paired)
            for mode in MODES:
                arm=[r for r in runs if r['mode']==mode]
                assert len(arm)==3
                median=lambda f:statistics.median(map(f,arm))
                warm=median(lambda r:ms(r['warm_ns']))
                summary.append(dict(group=group,density=density,mode=mode,
                    per_trial_ms=[ms(r['warm_ns']) for r in arm],warm_ms=warm,mib_per_s=1000/warm,
                    pwrite_sum_ms=median(lambda r:ms(sum(r['pwrite_ns']))),
                    fsync_sum_ms=median(lambda r:ms(sum(r['fsync_ns']))),
                    drain_ms=median(lambda r:ms(r['drain_ns'])),
                    warm_cpu_ms=median(lambda r:ms(r['cpu']['warm_ns'])),
                    mount_ms=median(lambda r:ms(r['mount_ns'])),
                    warm_write_kib=median(lambda r:r['warm_write_sectors']/2),
                    warm_flush=median(lambda r:r['warm_flush']),
                    members=median(lambda r:r['counters']['members']) if mode!='ntfs3' else None,
                    batches=median(lambda r:r['counters']['batches']) if mode!='ntfs3' else None,
                    census_plans=[r['census_plan']for r in arm]if mode=='candidate'else None))
    return summary
def main(a):
    raw=rows(a.g1,'STANDARD_ROW')+rows(a.g4,'STANDARD_ROW')
    faults=rows(a.faults,'GROUP_FAULT_ROW');assert len(faults)==4
    assert {(f['density'],f['mode'])for f in faults}=={(d,m)for d in DENSITIES for m in ('write','flush')}
    for f in faults:
        assert f['errors']==dict(first_errno=5,second_errno=5,next_write_errno=5)
        assert f['summary']['rc']==-5 and f['summary']['batches']==f['summary']['pages']==0
        assert f['only_intended_data'] and f['native_readonly']
    smoke=rows(a.smoke,'STANDARD_ROW');assert len(smoke)==6
    for r in smoke:check(r)
    result=dict(environment=dict(kernel='7.3.8-arch1-1',qemu='10.0.13 TCG',rust='1.100.1',gcc='16.2.1',native_tools='ntfs-3g 2022.10.3',media='fresh synthetic regular files, cache=none',image_bytes=128<<20,source_bytes=1<<20),
        modules=MOD,raw=raw,summary=summarize(raw),smoke=smoke,controlled_eio=faults)
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
    for s in result['summary']:
        print(s['group'],s['density'],s['mode'],*[round(s[k],2)for k in ('warm_ms','mib_per_s','pwrite_sum_ms','fsync_sum_ms','drain_ms','warm_cpu_ms','mount_ms')],s['warm_flush'])
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('g1','g4','faults','smoke','out'):p.add_argument('--'+name,type=Path,required=True)
    main(p.parse_args())
