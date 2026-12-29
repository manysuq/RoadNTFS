#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Report paired completed workloads; no mixing trace-proof timing or failed runs."""
import argparse, json, statistics
from pathlib import Path
ROAD='ordinary-scatter-compiled-wave'
STOCK='ntfs3'

def summary(rows,group):
    n=64//group
    assert len(rows)==16, 'need all two-mode/two-density/four-trial arms'
    assert all(r['status']=='verified' for r in rows), 'a missing observation is not a timing'
    assert all(r['calls']==64 and r['fsync_calls']==n and r['scatter_workload'] and r['native_readonly'] for r in rows)
    assert len({r['module_sha256'] for r in rows if r['mode']==ROAD})==1
    assert len({r['module_sha256'] for r in rows if r['mode']==STOCK})==1
    assert len({r['guest_sha256'] for r in rows})==1
    def elapsed(ns):return round(ns/1e6,4)
    def stats(x):return dict(samples=x,median=round(statistics.median(x),4),min=min(x),max=max(x))
    report={}
    for case in ('sparse','dense'):
        allcase=[r for r in rows if r['case']==case];assert len(allcase)==8
        assert len({r['seed_sha256'] for r in allcase})==1
        arms={m:[] for m in (ROAD,STOCK)}
        pair=[]
        for trial in range(1,5):
            c=[r for r in allcase if r['trial']==trial];assert len(c)==2
            assert [r['mode'] for r in c]==c[0]['order'] and set(c[0]['order'])==set(arms)
            b={r['mode']:r for r in c};road=b[ROAD];stock=b[STOCK]
            pair.append(dict(trial=trial,order=c[0]['order'],warm_ratio=round(road['warm_ns']/stock['warm_ns'],4),
              steady_fsync_median_ratio=round(statistics.median(road['fsync_ns'][1:])/statistics.median(stock['fsync_ns'][1:]),4)))
            for m,r in b.items():
                x=dict(warm_ms=elapsed(r['warm_ns']),mount_ms=elapsed(r['mount_ns']),drain_ms=elapsed(r['drain_ns']),
                  pwrite_sum_ms=elapsed(sum(r['pwrite_ns'])),fsync_sum_ms=elapsed(sum(r['fsync_ns'])),
                  first_fsync_ms=elapsed(r['fsync_ns'][0]),steady_fsync_median_ms=elapsed(statistics.median(r['fsync_ns'][1:])),
                  warm_process_cpu_ms=elapsed(r['cpu']['warm_ns']),write_sectors=r['warm_write_sectors'],flushes=r['warm_flush'],
                  mount_read_sectors=r['mount_read_sectors'])
                if m==ROAD:
                    assert r['exact_image'] and r['direct_reopen']
                    assert r['wave']['completed']==n and r['wave']['fallbacks']==0
                    assert r['counters']['checked_flushes']==n+2 and r['counters']['guard_transitions']==2
                    p=r['phase_budget'];assert p['epochs']==n
                    for k in ('total','scope','map','guard','stamp','data','times'):
                        x[k+'_ms']=elapsed(p[k+'_ns'])
                    dirty,times,clean=p['metadata']
                    for i,key in enumerate(('dirty','times','clean')):
                        for k,v in p['metadata'][i].items():x[f'{key}_{k[:-3]}_ms']=elapsed(v)
                    x['guard_cycle_ms']=elapsed(dirty['prepare_ns']+dirty['apply_ns']+clean['prepare_ns']+clean['apply_ns'])
                    # No legal deletion of the exact scope or the predecessor/successor checks.
                    # Arithmetic only: how much elapsed time is actually tagged to these,
                    # including map resolution and generation of native successor stamps.
                    checks=p['scope_ns']+p['map_ns']+p['stamp_ns']+times['pre_ns']+times['post_ns']
                    assert checks<p['total_ns']
                    x['all_named_warm_checks_ms']=elapsed(checks)
                    x['warm_less_all_named_checks_ms']=elapsed(r['warm_ns']-checks)
                    x['named_checks_share_percent']=round(100*checks/r['warm_ns'],4)
                    x['warm_difference_vs_stock_ms']=elapsed(r['warm_ns']-stock['warm_ns'])
                    x['warm_less_named_checks_difference_vs_stock_ms']=elapsed(r['warm_ns']-checks-stock['warm_ns'])
                    x['scope_observed_bytes']=r['ordinary']['summary']['bytes']
                arms[m].append(x)
        # Two repetitions per starting arm in each fixture.
        assert sum(p['order'][0]==ROAD for p in pair)==2
        report[case]=dict(arms={m:{k:stats([x[k] for x in data]) for k in data[0]}for m,data in arms.items()},paired=pair)
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('matrix',type=Path);p.add_argument('--group',type=int,required=True,choices=(1,4));a=p.parse_args()
    print(json.dumps(summary(json.loads(a.matrix.read_text()),a.group),indent=2))
