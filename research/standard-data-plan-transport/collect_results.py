#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Retain separate transport, log and scalar-shadow cohorts."""
from pathlib import Path
import argparse,json,statistics
MOD={
    'standard':'69645e0694e59295e493ecbeb64741808d1d230b8731ca345391c6fee0002711',
    'candidate':'4089087cd621eababd36cf5d840aa13423a69c44ca8402265732b5eaf7ad4f25',
}
MODES=('standard','candidate','ntfs3')
DENSITIES=('sparse','dense')
def rows(p):
    return [json.loads(l[13:]) for l in p.read_text().splitlines() if l.startswith('STANDARD_ROW ')]
def ms(ns):
    return ns/1e6
def check(r,variant):
    group=r['fsync_group'];mode=r['mode'];density=r['case']
    assert r['source_bytes']==1048576 and r['native_readonly'] and len(r['pwrite_ns'])==64
    assert r['acknowledged_groups']==len(r['fsync_ns'])==64//group
    if mode!='ntfs3':
        assert r['module_sha256']==MOD[mode] and r['exact_image'] and r['standard_reopen']
        c=r['counters'];assert c['rc']==c['errors']==c['fill_reads']==0 and c['pages']==256
        assert c['batches']==r['warm_flush']==64//group and r['warm_write_sectors']==2048
        assert c['members']==(64 if group==1 else 40)
        p=r['census_plan'];assert p['groups']==(p['records']+3)//4
        assert p['bytes']==4096+16+1024*24 and 0<p['spans']<=p['groups']<=1024
    else:
        assert not r['exact_image'] and not r['standard_reopen'] and r['counters'] is None
        assert 'census_plan' not in r
    if mode=='candidate':
        vd=r['validation'];grouped=variant in ('transport','shadow','both');logbatch=variant in ('log','shadow','both')
        assert vd['grouped']==int(grouped) and vd['log_batch']==int(logbatch) and vd['shadow']==int(variant=='shadow')
        assert vd['calls']==vd['hits']==r['counters']['batches'] and vd['full']==0
        assert vd['context_bytes']==4096*vd['hits']
        records=r['census_plan']['records']
        assert vd['bytes']==(records*1024+4096+(records+7)//8+4096)*vd['calls']
        assert vd['log_pages']==(512 if logbatch else 0) and vd['log_batches']==(16 if logbatch else 0)
        if grouped:assert vd['pages']==vd['native_blocks']==vd['hot']+vd['fallback'] and vd['spans']>0 and vd['batches']>0
        else:assert vd['spans']==vd['pages']==vd['hot']==vd['fallback']==vd['batches']==0
    else:assert 'validation' not in r
def summarize(raw,variant,groups,trials):
    assert len(raw)==len(groups)*2*3*trials
    for r in raw:check(r,variant)
    summary=[]
    for group in groups:
        for density in DENSITIES:
            runs=[r for r in raw if r['fsync_group']==group and r['case']==density]
            assert len(runs)==3*trials and len({r['seed_sha256'] for r in runs})==1
            assert len({r['guest_sha256']for r in runs})==1
            for trial in range(1,trials+1):
                paired=[r for r in runs if r['trial']==trial]
                assert len(paired)==3 and {r['mode'] for r in paired}==set(MODES)
                order=list(MODES);rot=(trial-1+(density=='dense'))%3
                order=order[rot:]+order[:rot]
                assert [r['mode'] for r in paired]==order and all(r['order']==order for r in paired)
                plans=[r['census_plan']for r in paired if r['mode']!='ntfs3']
                assert len(plans)==2 and plans[0]==plans[1]
            for mode in MODES:
                arm=[r for r in runs if r['mode']==mode]
                assert len(arm)==trials
                if variant=='shadow':continue  # no timing conclusion
                median=lambda f:statistics.median(map(f,arm))
                warm=median(lambda r:ms(r['warm_ns']))
                summary.append(dict(variant=variant,group=group,density=density,mode=mode,
                    per_trial_ms=[ms(r['warm_ns']) for r in arm],warm_ms=warm,mib_per_s=1000/warm,
                    pwrite_sum_ms=median(lambda r:ms(sum(r['pwrite_ns']))),
                    fsync_sum_ms=median(lambda r:ms(sum(r['fsync_ns']))),
                    drain_ms=median(lambda r:ms(r['drain_ns'])),
                    warm_cpu_ms=median(lambda r:ms(r['cpu']['warm_ns'])),
                    mount_ms=median(lambda r:ms(r['mount_ns'])),
                    warm_write_kib=median(lambda r:r['warm_write_sectors']/2),
                    warm_flush=median(lambda r:r['warm_flush']),
                    validation_median={k:median(lambda r:r['validation'][k])for k in arm[0]['validation']}if mode=='candidate'else None))
    return summary
def main(a):
    transport=rows(a.g1)+rows(a.g4);log=rows(a.log);shadow=rows(a.shadow)
    summary=summarize(transport,'transport',(1,4),3)+summarize(log,'log',(4,),3)+summarize(shadow,'shadow',(1,),1)
    faults=[json.loads(l[len('GROUP_FAULT_ROW '):])for l in a.faults.read_text().splitlines()if l.startswith('GROUP_FAULT_ROW ')]
    assert len(faults)==4 and {(f['density'],f['mode'])for f in faults}=={(d,m)for d in DENSITIES for m in ('write','flush')}
    for f in faults:
        assert f['module_sha256']==MOD['candidate'] and f['errors']==dict(first_errno=5,second_errno=5,next_write_errno=5)
        assert f['summary']['rc']==-5 and f['summary']['batches']==f['summary']['pages']==0
        assert f['only_intended_data'] and f['native_readonly']
        v=f['validation'];assert v['grouped']==v['log_batch']==1 and v['shadow']==0 and v['calls']==v['hits']==1 and v['full']==0
        assert v['context_bytes']==4096 and v['log_pages']==512 and v['log_batches']==16 and v['pages']==v['native_blocks']==v['hot']+v['fallback']
    result=dict(environment=dict(kernel='7.3.8-arch1-1',qemu='10.0.13 TCG',rust='1.100.1',gcc='16.2.1',native_tools='ntfs-3g 2022.10.3',media='fresh synthetic regular files, cache=none',image_bytes=128<<20,source_bytes=1<<20),
        modules=MOD,transport=transport,log=log,shadow=shadow,controlled_eio=faults,summary=summary)
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
    for s in summary:
        print(s['variant'],s['group'],s['density'],s['mode'],*[round(s[k],2)for k in ('warm_ms','mib_per_s','pwrite_sum_ms','fsync_sum_ms','drain_ms','warm_cpu_ms','mount_ms')],s['warm_flush'])
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('g1','g4','log','shadow','faults','out'):p.add_argument('--'+name,type=Path,required=True)
    main(p.parse_args())
