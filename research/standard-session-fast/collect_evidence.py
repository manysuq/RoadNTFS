#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect only complete validated final runs; never merge preliminary smoke into medians."""
import argparse,collections,hashlib,json,statistics as st
from pathlib import Path
MODES=('baseline','shadow','fast','ntfs3')
def load(p,tag,done,n):
    lines=p.read_text().splitlines();rows=[json.loads(x.split(' ',1)[1])for x in lines if x.startswith(tag+' ')]
    assert len(rows)==n and done in lines and not any(x.startswith('Traceback')for x in lines),(p,len(rows))
    return rows
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main(a):
    d=a.lab;o=a.out;o.mkdir(exist_ok=True)
    mods={n:sha(d/n/'rust_ntfs.ko')for n in MODES[:-1]}
    verified=json.loads((d/'browser-verified.json').read_text())
    assert verified['count']==151 and not verified['missing'] and verified['total_bytes']==630305412
    manifest=json.loads((d/'fast-manifest.json').read_text())
    assert len(manifest['base'])==54 and len(manifest['candidate'])==55
    adm=load(d/'fast-admission.log','ADMISSION_ROW','ADMISSION_MATRIX_PASS',2);assert sum(len(x['denials'])for x in adm)==17
    assert all(x['whole_128MiB_unchanged'] and x['module_sha256']==mods['fast']for x in adm)
    faults=load(d/'fast-eio.log','GROUP_FAULT_ROW','GROUP_FAULT_PASS',10)
    assert {(r['density'],r['mode'],r['qualified'])for r in faults}=={(density,mode,q)for density in ('dense','sparse')for mode,q in (('write',False),('flush',False),('write',True),('flush',True),('read',True))}
    for r in faults:
        assert r['only_intended_data'] and r['native_readonly'] and r['module_sha256']==mods['fast']
        assert r['session']['acknowledgements']==int(r['qualified']) and r['session']['pending']==0
        assert r['session']['observed_error']==int(r['mode']=='read')
        assert r['session']['omitted_census']==int(r['qualified'] and r['mode']!='read')
        assert all(v==5 for v in r['errors'].values())
    mutate=load(d/'fast-mutators.log','MUTATOR_ROW','MUTATOR_MATRIX_PASS',2)
    assert {r['density'] for r in mutate}=={'sparse','dense'}
    for r in mutate:
        assert r['whole_image_expected'] and r['native_readonly'] and r['module_sha256']==mods['fast']
        assert len(r['denials'])==15 and all(rc==-1 and err==95 for _,rc,err in r['denials'])
        assert r['session']['acknowledgements']==2 and r['session']['full_census']==1 and r['session']['omitted_census']==1
        assert r['summary']['rc']==r['summary']['errors']==0 and r['summary']['pages']==8 and r['session']['pending']==0
    smoke=load(d/'fast-smoke.log','STANDARD_FAST_ROW','STANDARD_FAST_MATRIX_PASS rows=4',4)
    for r in smoke:
        if r['mode']!='ntfs3':assert r['module_sha256']==mods[r['mode']]
    allrows=[];cohorts=[]
    for g in (1,4):
        rows=load(d/f'fast-g{g}.log','STANDARD_FAST_ROW','STANDARD_FAST_MATRIX_PASS rows=32',32);allrows+=rows
        for density in ('sparse','dense'):
            sub=[r for r in rows if r['case']==density]
            by={m:[r for r in sub if r['mode']==m]for m in MODES}
            assert all(len(rr)==4 and {r['trial']for r in rr}==set(range(1,5))for rr in by.values())
            assert len({r['seed_sha256']for r in sub})==1 and len({r['guest_sha256']for r in sub})==1
            for m,rr in by.items():
                assert {r['order'].index(m)for r in rr}==set(range(4))
                assert all(r['acknowledged_groups']==64//g and r['source_bytes']==1<<20 and r['native_readonly']for r in rr)
                if m=='ntfs3':continue
                for r in rr:
                    assert r['module_sha256']==mods[m] and r['exact_image'] and r['standard_reopen']
                    batches=r['counters']['batches']
                    assert r['warm_flush']==r['cold_flush']==batches
                    assert r['validation']['calls']==(1 if m=='fast' else batches)
                    assert r['control']['calls']==batches
                    if m!='baseline':
                        assert r['session']['acknowledgements']==batches and r['session']['pending']==0
                        assert r['reopen_session']['maps']==r['reopen_session']['acknowledgements']==0
                    if m=='fast':assert r['session']['full_census']==1 and r['session']['omitted_census']==batches-1
            med={}
            for m,rr in by.items():
                metrics={x.replace("_ns","_ms"):st.median(r[x]for r in rr)/1e6 for x in ('mount_ns','warm_ns','cold_ns','drain_ns')}
                metrics['pwrite_total_ms']=st.median(sum(r['pwrite_ns'])for r in rr)/1e6
                metrics['fsync_total_ms']=st.median(sum(r['fsync_ns'])for r in rr)/1e6
                metrics['cpu_warm_ms']=st.median(r['cpu']['warm_ns']for r in rr)/1e6
                metrics['MiB_s_workload']=1000/metrics['warm_ms']
                metrics['warm_ms_all']=[r['warm_ns']/1e6 for r in rr]
                med[m]=metrics
            f={r['trial']:r for r in by['fast']}
            paired={m:dict(warm_wins=sum(f[r['trial']]['warm_ns']<r['warm_ns']for r in by[m]),
                           cold_wins=sum(f[r['trial']]['cold_ns']<r['cold_ns']for r in by[m]),
                           warm_ratio=st.median(f[r['trial']]['warm_ns']/r['warm_ns']for r in by[m]),
                           cold_ratio=st.median(f[r['trial']]['cold_ns']/r['cold_ns']for r in by[m]))for m in MODES if m!='fast'}
            cohorts.append(dict(group=g,density=density,trials=4,medians=med,paired=paired))
        (o/f'kernel-g{g}-results.json').write_text(json.dumps(rows,indent=2,sort_keys=True)+'\n')
    fast=[r for r in allrows if r['mode']=='fast'];road=[r for r in allrows if r['mode']!='ntfs3']
    summary=dict(final_module_sha256=mods,stage_manifest_sha256=sha(d/'fast-manifest.json'),
        signed_packages=verified['count'],signed_package_bytes=verified['total_bytes'],rows=len(allrows),
        road_full_image=len(road),native_readonly=len(allrows),road_reopens=len(road),fast_rows=len(fast),
        fast_maps=sum(r['session']['maps']for r in fast),fast_map_pages=sum(r['session']['map_pages']for r in fast),
        fast_full_warm_census=sum(r['session']['full_census']for r in fast),
        fast_omitted_warm_census=sum(r['session']['omitted_census']for r in fast),
        fast_per_batch_comparisons=sum(r['session']['member_compares']for r in fast),
        fast_ack=sum(r['session']['acknowledgements']for r in fast),fast_actual_checked_flushes=sum(r['warm_flush']for r in fast),
        shadow_checked_flushes=sum(r['warm_flush']for r in allrows if r['mode']=='shadow'),baseline_checked_flushes=sum(r['warm_flush']for r in allrows if r['mode']=='baseline'),
        stock_observed_flushes=sum(r['warm_flush']for r in allrows if r['mode']=='ntfs3'),ordinary_eio_cases=len(faults),qualified_mutator_guests=len(mutate),qualified_mutator_denials=sum(len(r['denials'])for r in mutate),admissions=len(adm),admission_denials=sum(len(r['denials'])for r in adm),cohorts=cohorts)
    for n,r in [('kernel-smoke-results',smoke),('kernel-eio-results',faults),('kernel-admission-results',adm),('kernel-mutator-results',mutate),('kernel-summary',summary)]:
        (o/(n+'.json')).write_text(json.dumps(r,indent=2,sort_keys=True)+'\n')
    print(json.dumps(summary,indent=2,sort_keys=True))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('lab',type=Path);p.add_argument('--out',type=Path,required=True);main(p.parse_args())
