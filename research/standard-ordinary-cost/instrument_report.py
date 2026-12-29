#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check whether clock reads plausibly dominate the measured contract gap."""
import argparse,json,statistics
from pathlib import Path
PROFILE='ordinary-scatter-compiled-wave';REF=PROFILE+'-reference'
def summarize(rows,step):
    assert len(rows)==8 and all(x['status']=='verified' for x in rows)
    assert all(x['calls']==64 and x['fsync_calls']==64//step and x['scatter_workload'] and x['exact_image'] and x['native_readonly'] and x['direct_reopen'] for x in rows)
    assert len({x['guest_sha256'] for x in rows})==1
    assert len({x['module_sha256'] for x in rows})==2
    for m in (PROFILE,REF):assert len({x['module_sha256'] for x in rows if x['mode']==m})==1
    out={}
    for case in ('sparse','dense'):
        group=[x for x in rows if x['case']==case];assert len(group)==4 and len({x['seed_sha256'] for x in group})==1
        pairs=[]
        for trial in (1,2):
            ordered=[x for x in group if x['trial']==trial];assert len(ordered)==2 and [x['mode'] for x in ordered]==ordered[0]['order']
            a={x['mode']:x for x in ordered};r=a[REF];p=a[PROFILE]
            assert p['phase_budget'] is not None and r['phase_budget'] is None
            assert all(x['counters']['checked_flushes']==64//step+2 and x['wave']['fallbacks']==0 for x in ordered)
            pairs.append(dict(trial=trial,order=ordered[0]['order'],profile_ms=round(p['warm_ns']/1e6,4),reference_ms=round(r['warm_ns']/1e6,4),
              profile_over_reference=round(p['warm_ns']/r['warm_ns'],4),
              profile_minus_reference_ms=round((p['warm_ns']-r['warm_ns'])/1e6,4),
              steady_fsync_profile_ms=round(statistics.median(p['fsync_ns'][1:])/1e6,4),
              steady_fsync_reference_ms=round(statistics.median(r['fsync_ns'][1:])/1e6,4)))
        assert pairs[0]['order']!=pairs[1]['order']
        out[case]=dict(pairs=pairs,profile_sha256=p['module_sha256'],reference_sha256=r['module_sha256'])
    return out
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('matrix',type=Path);p.add_argument('--group',type=int,required=True,choices=(1,4));a=p.parse_args()
    print(json.dumps(summarize(json.loads(a.matrix.read_text()),a.group),indent=2))
