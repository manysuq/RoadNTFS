#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Retrospective pin feasibility budget, not simulated/new speed samples."""
import argparse,hashlib,json,runpy,statistics
from pathlib import Path
BASE=Path(__file__).resolve().parent.parent/'standard-native-cohort-lease'
VALIDATE=runpy.run_path(str(BASE/'report.py'))['summary']
OLD='ordinary-scatter-compiled-wave'
ROAD=(OLD,OLD+'-typed',OLD+'-typed-owned')
STOCK='ntfs3'
MODULE='a8d2d76dc2ac480a8d08f25e1947ca06e3c56c2b1115cc014220426e7aac10c2'
INPUTS={1:'e7ae5d01ed3bd54b12440ce078062227ad2f974ae9087c0bb0f7c3c52aa112a4',
        4:'8c483dd8a686cd0b68511d31106edc6ab09b5d1484c84dd44144412ff95cfd6d'}

def one(r,stock,n):
    assert r['mode'] in ROAD and stock['mode']==STOCK
    assert r['seed_sha256']==stock['seed_sha256'] and r['guest_sha256']==stock['guest_sha256']
    assert r['module_sha256']==MODULE
    assert r['warm_read_sectors']==stock['warm_read_sectors']==0
    assert r['source_bytes']==stock['source_bytes']==1048576
    assert r['ordinary']['independent']
    ob=r['ordinary']['bind']; sc=r['ordinary']['summary']
    assert sc['calls']==n+1 and sc['fallback']==sc['shadow_calls']==0
    assert sc['pages']==sc['hot']==(n+1)*ob['pages']
    assert sc['bytes']==(n+1)*ob['bytes']
    assert ob['pages']==(81 if r['case']=='sparse' else 82)
    w=r['wave']; p=r['phase_budget']; m=p['metadata']; t=m[1]
    assert p['epochs']==n and len(m)==3
    assert w['attempts']==w['completed']==n and w['submits']==w['waits']==2*n
    assert w['fallbacks']==w['errors']==0
    assert r['counters']['metadata_pages']==2*(n+2)
    assert r['counters']['checked_flushes']==n+2 and r['counters']['guard_transitions']==2
    assert r['warm_flush']==n+2 and stock['warm_flush']==n+1
    assert r['warm_write_sectors']==(256+2*(n+2))*8
    for q in m:
        assert sum(q[k] for k in ('pre_ns','transport_ns','flush_ns','post_ns'))<=q['apply_ns']
    assert w['pin_ns']<=t['transport_ns']
    assert sum(q['apply_ns'] for q in m)+sc['ns']<=r['warm_ns']
    # Inclusive timer content deliberately overcounts removable work.
    times=t['pre_ns']+t['post_ns']+w['pin_ns']
    broad=times+sum(m[i]['pre_ns']+m[i]['post_ns'] for i in (0,2))
    fantasy=broad+sc['ns'] # NOT proposed: includes all actual scope checks
    assert 0<times<=broad<=fantasy<r['warm_ns']
    return dict(case=r['case'],trial=r['trial'],mode=r['mode'],order=r['order'],
        warm_ns=r['warm_ns'],stock_warm_ns=stock['warm_ns'],times_envelope_ns=times,
        broad_envelope_ns=broad,scope_fantasy_envelope_ns=fantasy,actual_scope_ns=sc['ns'],
        adjusted_times_ns=r['warm_ns']-times,adjusted_broad_ns=r['warm_ns']-broad,
        adjusted_scope_fantasy_ns=r['warm_ns']-fantasy,
        broad_percent=round(100*broad/r['warm_ns'],6),
        metadata_transport_ns=sum(q['transport_ns'] for q in m),
        metadata_flush_ns=sum(q['flush_ns'] for q in m),
        wave_pin_ns=w['pin_ns'],wave_join_ns=w['join_ns'],wave_submit_ns=w['submit_ns'],
        recurrence_pre_ns=t['pre_ns'],recurrence_post_ns=t['post_ns'],
        guard_transport_ns=m[0]['transport_ns']+m[2]['transport_ns'],
        actual_data_call_ns=p['data_ns'],mount_ns=r['mount_ns'],stock_mount_ns=stock['mount_ns'],
        warm_read_sectors=r['warm_read_sectors'],scope_pages=sc['pages'],scope_hot=sc['hot'],
        scope_fallback=sc['fallback'],metadata_pages=r['counters']['metadata_pages'],
        checked_flushes=r['counters']['checked_flushes'],stock_flushes=stock['warm_flush'],
        # Source-derived apply-path call counts, not instrumented counts.
        times_sb_bread_old=6*n,times_sb_bread_candidate=2*n,
        apply_sb_bread_old=6*(n+2),apply_sb_bread_candidate=2*n+12,
        times_compare_bytes=8*4096*n)

def summarize(rows):
    assert len(rows)==4
    stats={}
    for k in rows[0]:
        if k.endswith('_ns'):
            v=[a[k] for a in rows]
            stats[k[:-3]+'_ms']={s:round(f(v)/1e6,5) for s,f in
                [('median',statistics.median),('min',min),('max',max)]}
    stats['broad_percent_median']=round(statistics.median(x['broad_percent'] for x in rows),4)
    for k in ('warm_ns','adjusted_times_ns','adjusted_broad_ns','adjusted_scope_fantasy_ns'):
        stats[k+'_faster_than_stock']=sum(x[k]<x['stock_warm_ns'] for x in rows)
    stats['pairs']=rows
    return stats

def generate():
    out={'evidence':{'source_commit':'ea82786a4415c87b7b7e58e99b4ad26e8c8e60f3',
        'module_sha256':MODULE,'existing_road_arms':48,'existing_stock_arms':16,
        'new_timing_arms':0,'timers':'inclusive counterfactual arithmetic, not speed prediction'},'cases':{}}
    for group in (1,4):
        n=64//group; raw=(BASE/'results'/f'matrix-g{group}.json').read_bytes()
        digest=hashlib.sha256(raw).hexdigest(); assert digest==INPUTS[group]
        out['evidence'][f'g{group}_sha256']=digest
        rows=json.loads(raw); VALIDATE(rows,group)
        for case in ('sparse','dense'):
            a=[r for r in rows if r['case']==case]; arms={mode:[] for mode in ROAD}
            for trial in range(1,5):
                p={r['mode']:r for r in a if r['trial']==trial}
                for mode in ROAD: arms[mode].append(one(p[mode],p[STOCK],n))
            entries={mode:summarize(arm) for mode,arm in arms.items()}
            out['cases'][f'g{group}-{case}']={
                'stock_warm_ms':entries[OLD]['stock_warm_ms'],
                'best_observed_median_mode':min(ROAD,key=lambda v:entries[v]['warm_ms']['median']),
                'best_counterfactual_broad_median_mode':min(ROAD,key=lambda v:entries[v]['adjusted_broad_ms']['median']),
                'arms':entries}
    return out

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--verify',type=Path,help='compare generated report byte-for-byte to saved JSON')
    args=p.parse_args(); rendered=json.dumps(generate(),indent=2)+'\n'
    if args.verify:
        assert args.verify.read_text()==rendered, 'saved report differs'
        print('64 checked matched arms; exact feasibility report matches')
    else: print(rendered,end='')
