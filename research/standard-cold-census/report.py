#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Summarize only a complete counterbalanced, verified QEMU proof matrix."""
import argparse, json, statistics as st

from pathlib import Path
def summarize(rows, scatter=False, window=False):
    assert not (scatter and window)
    candidate='ordinary-scatter-compiled-wave' if scatter else 'ordinary-scatter-window' if window else 'ordinary-scatter-cold'
    modes=('ordinary-scatter',candidate,'ntfs3')
    syncs=16 if scatter else 4
    assert len(rows)==18, 'incomplete 2-density × 3-arm × 3-trial matrix'
    out={}
    for case in ('sparse','dense'):
        r=[x for x in rows if x['case']==case]
        assert len(r)==9
        assert {x['status'] for x in r}=={'verified'}
        assert len({x['guest_sha256'] for x in r})==1
        assert len({x['seed_sha256'] for x in r})==1
        assert len({x['module_sha256'] for x in r if x['mode']!='ntfs3'})==1
        assert all(x['calls']==64 and x['fsync_calls']==syncs and x['scatter_workload'] and x['native_readonly'] for x in r)
        for t in (1,2,3):
            run=[x for x in r if x['trial']==t]
            assert [x['mode'] for x in run]==run[0]['order'] and set(run[0]['order'])==set(modes)
        arms={}
        for m in modes:
            a=[x for x in r if x['mode']==m]
            assert len(a)==3 and {x['order'].index(m) for x in a}=={0,1,2}
            def ms(f): return [round(f(x)/1e6,3) for x in a]
            vals={'mount_ms':ms(lambda x:x['mount_ns']),'warm_write_sync_ms':ms(lambda x:x['warm_ns']),
                  'cold_until_last_sync_ms':ms(lambda x:x['cold_ns']),'read_sectors':[x['mount_read_sectors'] for x in a]}
            if m!='ntfs3':
                assert all(x['exact_image'] and x['direct_reopen'] for x in a)
                enable=int(m.endswith('-cold'))
                for x in a:
                    assert (x['cold_gate']['cold_policy'],x['cold_gate']['cold_match'])==(enable,enable)
                    assert (x['reopen_cold']['cold_policy'],x['reopen_cold']['cold_match'])==(enable,0)
                vals['initial_capture_ms']=ms(lambda x:x['cold_gate']['capture_ns'])
                vals['changed_reopen_capture_ms']=ms(lambda x:x['reopen_cold']['capture_ns'])
                if window:
                    on=(m==candidate)
                    assert all(bool(x['read_window']['windows'])==on and x['read_window']==x['reopen_window'] for x in a)
                    vals['guest_mount_cpu_ms']=ms(lambda x:x['cpu']['mount_ns'])
                    vals['native_windows']=[x['read_window']['windows'] for x in a]
                    vals['window_pages']=[x['read_window']['pages'] for x in a]
                if scatter:
                    expected=int(m==candidate)
                    assert all(x['compiled']['enabled']==expected and x['wave']['enabled']==expected
                               and x['counters']['checked_flushes']==syncs+2 for x in a)
                    vals['metadata_apply_ms']=ms(lambda x:x['counters']['metadata_ns'])
                    vals['prepare_ms']=ms(lambda x:x['counters']['prepare_ns'])
            arms[m]={'samples':vals,'medians':{k:st.median(v) for k,v in vals.items()}}
        o=arms[modes[0]]['medians'];n=arms[modes[1]]['medians'];stock=arms[modes[2]]['medians']
        out[case]={'arms':arms,'mount_change_percent':round((n['mount_ms']/o['mount_ms']-1)*100,2),
                   'warm_write_sync_change_percent':round((n['warm_write_sync_ms']/o['warm_write_sync_ms']-1)*100,2),
                   'warm_write_sync_over_stock':round(n['warm_write_sync_ms']/stock['warm_write_sync_ms'],3)}
    return out
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('matrix',type=Path);g=p.add_mutually_exclusive_group();g.add_argument('--scatter',action='store_true');g.add_argument('--window',action='store_true');args=p.parse_args()
    print(json.dumps(summarize(json.loads(args.matrix.read_text()),args.scatter,args.window),indent=2))
