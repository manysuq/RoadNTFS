#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Retain the actual final joint comparison against original Standard."""
from pathlib import Path
import argparse,json,statistics
MOD={
    'standard':'1de43731cc9594887bdcf41b5587a9b4836e0795796e70797645cf422fe1abb2',
    'candidate':'39cc1d47abcb5f7226402edef77f5432aed89f49075e8e96639579bbbcdc3dfa',
}
MODES=('standard','candidate','ntfs3')
DENSITIES=('sparse','dense')
def rows(p,tag='STANDARD_ROW'):
    return [json.loads(l[len(tag)+1:]) for l in p.read_text().splitlines() if l.startswith(tag+' ')]
def ms(ns):
    return ns/1e6
def check(r):
    group=r['fsync_group'];mode=r['mode'];density=r['case']
    assert r['source_bytes']==1048576 and r['native_readonly'] and len(r['pwrite_ns'])==64
    assert r['acknowledged_groups']==len(r['fsync_ns'])==64//group
    if mode=='ntfs3':
        assert not r['exact_image'] and not r['standard_reopen'] and r['counters'] is None
        assert 'census_plan' not in r and 'control' not in r and 'validation' not in r
        return
    assert r['module_sha256']==MOD[mode] and r['exact_image'] and r['standard_reopen']
    c=r['counters'];assert c['rc']==c['errors']==c['fill_reads']==0 and c['pages']==256
    n=64 if group==1 else 40 if mode=='standard' else 16
    assert c['batches']==r['warm_flush']==n and r['warm_write_sectors']==2048
    assert c['members']==(64 if group==1 else 40)
    if mode=='standard':
        assert 'census_plan' not in r and 'control' not in r and 'validation' not in r
        return
    p=r['census_plan'];assert p['groups']==(p['records']+3)//4
    assert p['bytes']==4096+16+1024*24 and 0<p['spans']<=p['groups']<=1024
    vd=r['validation'];assert vd['grouped']==vd['shadow']==0 and vd['log_batch']==1
    assert vd['calls']==vd['hits']==c['batches'] and vd['full']==0
    assert vd['context_bytes']==4096*vd['hits'] and vd['log_pages']==512 and vd['log_batches']==16
    assert vd['spans']==vd['pages']==vd['hot']==vd['fallback']==vd['batches']==0
    assert vd['bytes']==(p['records']*1024+4096+(p['records']+7)//8+4096)*vd['calls']
    cd=r['control'];assert cd['grouped']==1 and cd['shadow']==cd['negative']==0
    assert cd['calls']==c['batches'] and cd['bytes']==cd['calls']*38*4096 and cd['ns']>0
    assert cd['spans']==cd['calls'] and cd['pages']==cd['calls']*38==cd['hot']+cd['fallback'] and cd['batches']>0
def summarize(raw):
    assert len(raw)==36
    for r in raw:check(r)
    summary=[]
    for group in (1,4):
        for density in DENSITIES:
            runs=[r for r in raw if r['fsync_group']==group and r['case']==density]
            assert len(runs)==9 and len({r['seed_sha256'] for r in runs})==1
            assert len({r['guest_sha256']for r in runs})==1
            for trial in (1,2,3):
                paired=[r for r in runs if r['trial']==trial]
                assert len(paired)==3 and {r['mode'] for r in paired}==set(MODES)
                order=list(MODES);rot=(trial-1+(density=='dense'))%3
                order=order[rot:]+order[:rot]
                assert [r['mode'] for r in paired]==order and all(r['order']==order for r in paired)
            for mode in MODES:
                arm=[r for r in runs if r['mode']==mode];assert len(arm)==3
                median=lambda f:statistics.median(map(f,arm))
                warm=median(lambda r:ms(r['warm_ns']))
                summary.append(dict(group=group,density=density,mode=mode,
                    per_trial_ms=[ms(r['warm_ns']) for r in arm],warm_ms=warm,mib_per_s=1000/warm,
                    pwrite_sum_ms=median(lambda r:ms(sum(r['pwrite_ns']))),
                    fsync_sum_ms=median(lambda r:ms(sum(r['fsync_ns']))),
                    drain_ms=median(lambda r:ms(r['drain_ns'])),
                    warm_cpu_ms=median(lambda r:ms(r['cpu']['warm_ns'])),
                    mount_ms=median(lambda r:ms(r['mount_ns'])),
                    cold_ms=median(lambda r:ms(r['cold_ns'])),
                    mount_read_kib=median(lambda r:r['mount_read_sectors']/2),
                    warm_write_kib=median(lambda r:r['warm_write_sectors']/2),
                    warm_flush=median(lambda r:r['warm_flush']),
                    control_ms=median(lambda r:ms(r['control']['ns']))if mode=='candidate'else None,
                    census_ms=median(lambda r:ms(r['validation']['census_ns']))if mode=='candidate'else None,
                    log_ms=median(lambda r:ms(r['validation']['log_ns']))if mode=='candidate'else None))
    return summary
def main(a):
    raw=rows(a.g1)+rows(a.g4);summary=summarize(raw)
    faults=rows(a.faults,'GROUP_FAULT_ROW');assert len(faults)==4
    assert {(f['density'],f['mode'])for f in faults}=={(d,m)for d in DENSITIES for m in ('write','flush')}
    for f in faults:
        assert f['module_sha256']==MOD['candidate'] and f['errors']==dict(first_errno=5,second_errno=5,next_write_errno=5)
        assert f['summary']['rc']==-5 and f['summary']['batches']==f['summary']['pages']==0
        assert f['only_intended_data'] and f['native_readonly']
        v=f['validation'];assert v['grouped']==v['shadow']==0 and v['log_batch']==1 and v['calls']==v['hits']==1 and v['full']==0
        assert v['log_pages']==512 and v['log_batches']==16
        c=f['control'];assert c['grouped']==1 and c['shadow']==c['negative']==0 and c['calls']==c['spans']==1 and c['bytes']==38*4096 and c['pages']==38==c['hot']+c['fallback']
    result=dict(environment=dict(kernel='7.3.8-arch1-1',qemu='10.0.13 TCG',rust='1.100.1',gcc='16.2.1',native_tools='ntfs-3g 2022.10.3',media='fresh synthetic regular files, cache=none',image_bytes=128<<20,source_bytes=1<<20),
        modules=MOD,raw=raw,controlled_eio=faults,summary=summary)
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
    for s in summary:
        print(s['group'],s['density'],s['mode'],*[round(s[k],2)for k in ('warm_ms','mib_per_s','pwrite_sum_ms','fsync_sum_ms','drain_ms','warm_cpu_ms','mount_ms','cold_ms')],s['warm_flush'])
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('g1','g4','faults','out'):p.add_argument('--'+name,type=Path,required=True)
    main(p.parse_args())
