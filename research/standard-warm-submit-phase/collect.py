#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Retain every paired warm diagnostic row and exact contextual stock."""
import argparse,hashlib,json
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
for name in ('admission','smoke','g1','g4','eio'):p.add_argument('--'+name,required=True,type=Path)
p.add_argument('--trials',type=int,default=3);a=p.parse_args()
def extract(path,tag,expected,pass_tag):
    raw=path.read_bytes();lines=raw.decode(errors='replace').splitlines()
    assert sum(line==pass_tag for line in lines)==1,(path,pass_tag)
    rows=[json.loads(line[len(tag)+1:])for line in lines if line.startswith(tag+' ')]
    assert len(rows)==expected,(path,len(rows),expected)
    return rows,hashlib.sha256(raw).hexdigest()
rows={};files={}
for name,tag,n,end in [('admission','COLD_ADMISSION_ROW',13,'COLD_ADMISSION_PASS'),
    ('smoke','WARM_SUBMIT_ROW',6,'WARM_SUBMIT_MATRIX_PASS rows=6'),
    ('g1','WARM_SUBMIT_ROW',6*a.trials,'WARM_SUBMIT_MATRIX_PASS rows='+str(6*a.trials)),
    ('g4','WARM_SUBMIT_ROW',6*a.trials,'WARM_SUBMIT_MATRIX_PASS rows='+str(6*a.trials)),
    ('eio','GROUP_FAULT_ROW',10,'GROUP_FAULT_PASS')]:
    rows[name],files[name]=extract(getattr(a,name),tag,n,end)
assert all(r['whole_128MiB_unchanged']for r in rows['admission'])
assert len({(r['density'],r['mode'])for r in rows['admission']})==13
assert all(r['only_intended_data']and r['native_readonly'] for r in rows['eio'])
assert len({(r['density'],r['mode'],r['qualified'])for r in rows['eio']})==10
road={r['module_sha256']for rr in rows.values()for r in rr if r.get('mode')!='ntfs3'};assert len(road)==1
stock={r['module_sha256']for rr in rows.values()for r in rr if r.get('mode')=='ntfs3'};assert len(stock)==1 and road!=stock
for name in ('smoke','g1','g4'):
    for r in rows[name]:
        assert r['native_readonly'] and r['source_bytes']==1048576
        n=64//r['fsync_group'];assert r['acknowledged_groups']==n
        if r['mode']=='ntfs3':
            assert not r['exact_image'] and not r['standard_reopen']
            assert 'warm_sink' not in r and 'session' not in r
            continue
        assert r['exact_image'] and r['standard_reopen']
        assert r['warm_flush']==r['cold_flush']==r['counters']['batches']==n
        assert r['warm_write_sectors']==2048 and r['validation']['calls']==1 and r['counters']['errors']==0
        s=r['session'];assert s['acknowledgements']==s['member_compares']==n and s['full_census']==1 and s['omitted_census']==n-1
        assert s['assumes_no_raw_metadata_writers']==1 and s['strict_terminal']==0 and s['live_home_control']==1
        assert r['reopen_session']['maps']==r['reopen_session']['acknowledgements']==0
        w=r['warm_sink'];assert w['calls']==w['fence_calls']==w['fence_ok']==w['pub_calls']==n
        assert w['trace_calls']==(n if r['mode']=='trace'else 0)
        assert w['quiet']==int(r['mode']=='quiet')
        assert r['cold_capture']['mode']==r['reopen_cold_capture']['mode']==1
pairs=[]
for name,group in [('g1',1),('g4',4)]:
    rr=rows[name]
    for c in ('sparse','dense'):
        for i in range(1,a.trials+1):
            order=['trace','quiet','ntfs3'];rotation=(i-1+(c=='dense'))%3
            want=order[rotation:]+order[:rotation]
            xx={r['mode']:r for r in rr if r['case']==c and r['trial']==i}
            assert set(xx)==set(order) and all(r['order']==want and r['fsync_group']==group for r in xx.values())
            assert len({r['seed_sha256'] for r in xx.values()})==1 and len({r['guest_sha256']for r in xx.values()})==1
            pairs.append(dict(set=name,case=c,trial=i,order=want,
                warm_ns={m:xx[m]['warm_ns']for m in order},
                mount_ns={m:xx[m]['mount_ns']for m in order},
                flushes={m:xx[m]['warm_flush']for m in order}))
print(json.dumps(dict(log_sha256=files,road_sha256=road.pop(),stock_sha256=stock.pop(),pairs=pairs,rows=rows),separators=(',',':'),sort_keys=True))
