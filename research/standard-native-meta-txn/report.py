#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Summarize only a complete matched old/typed/stock matrix and exact oracles."""
import argparse,json,statistics as st
from pathlib import Path
OLD='ordinary-scatter-compiled-wave';NEW=OLD+'-typed';STOCK='ntfs3'

def summary(rows,group):
    n=64//group;modes=(OLD,NEW,STOCK)
    assert len(rows)==18, 'complete 2-namespace/3-mode/3-rotation series required'
    assert all(r['status']=='verified' and r['calls']==64 and r['scatter_workload'] and r['fsync_calls']==n and r['native_readonly'] for r in rows)
    assert len({r['module_sha256'] for r in rows if r['mode']!=STOCK})==1
    assert len({r['module_sha256'] for r in rows if r['mode']==STOCK})==1
    assert len({r['guest_sha256'] for r in rows})==1
    def ms(x):return round(x/1e6,4)
    def stats(x):return dict(samples=x,median=round(st.median(x),4),min=min(x),max=max(x))
    out={}
    for case in ('sparse','dense'):
        c=[r for r in rows if r['case']==case];assert len(c)==9 and len({r['seed_sha256'] for r in c})==1
        arms={m:[] for m in modes};pairs=[]
        for trial in (1,2,3):
            ordered=[r for r in c if r['trial']==trial];assert len(ordered)==3 and [r['mode']for r in ordered]==ordered[0]['order']
            a={r['mode']:r for r in ordered};base=a[OLD];new=a[NEW];stock=a[STOCK]
            pairs.append(dict(trial=trial,order=ordered[0]['order'],typed_over_old=round(new['warm_ns']/base['warm_ns'],4),
              typed_over_stock=round(new['warm_ns']/stock['warm_ns'],4),typed_mount_over_old=round(new['mount_ns']/base['mount_ns'],4)))
            for m,r in a.items():
                x=dict(warm_ms=ms(r['warm_ns']),mount_ms=ms(r['mount_ns']),drain_ms=ms(r['drain_ns']),
                  first_fsync_ms=ms(r['fsync_ns'][0]),steady_fsync_median_ms=ms(st.median(r['fsync_ns'][1:])),fsync_sum_ms=ms(sum(r['fsync_ns'])),
                  pwrite_sum_ms=ms(sum(r['pwrite_ns'])),sectors=r['warm_write_sectors'],flushes=r['warm_flush'])
                if m!=STOCK:
                    assert r['exact_image'] and r['direct_reopen'] and r['wave']['completed']==n and r['wave']['fallbacks']==0
                    assert r['counters']['checked_flushes']==n+2 and r['counters']['guard_transitions']==2
                    t=r['native_meta'];b=r['phase_budget'];assert t is not None and b['epochs']==n
                    assert t['enabled']==int(m==NEW) and t['state']==t['aborts']==0
                    if m==NEW:
                        assert t['prepares']==t['commits']==n+2 and t['resident']==t['engine']<t['legacy']
                        assert r['reopen_native']['resident']==t['resident'] and r['reopen_native']['commits']==0
                    else:assert t['resident']==t['legacy'] and not t['engine']
                    x['resident_metadata_bytes']=t['resident'];x['legacy_metadata_bytes']=t['legacy']
                    data=b['metadata'];x['guard_prepare_ms']=ms(data[0]['prepare_ns']+data[2]['prepare_ns'])
                    x['stamp_prepare_ms']=ms(data[1]['prepare_ns']);x['all_prepare_ms']=ms(sum(m['prepare_ns']for m in data))
                    x['scope_ms']=ms(b['scope_ns']);x['stamp_apply_ms']=ms(data[1]['apply_ns'])
                    x['data_unchanged_call_ms']=ms(b['data_ns']);x['guard_apply_ms']=ms(data[0]['apply_ns']+data[2]['apply_ns'])
                    x['bound_init_ms']=ms(t['init_ns'] if m==NEW else r['compiled']['init_ns']+r['raw_stamp']['init_ns']+r['bound']['init_ns'])
                arms[m].append(x)
        assert all({p['order'].index(m)for p in pairs}=={0,1,2} for m in modes)
        out[case]=dict(arms={m:{k:stats([x[k]for x in values])for k in values[0]}for m,values in arms.items()},paired=pairs)
    return out
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('matrix',type=Path);p.add_argument('--group',type=int,required=True,choices=(1,4));a=p.parse_args()
    print(json.dumps(summary(json.loads(a.matrix.read_text()),a.group),indent=2))
