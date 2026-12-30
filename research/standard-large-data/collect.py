#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Retain every 16MiB matched capacity/workload and separately profiled row."""
import argparse,hashlib,json
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
for name in ('smoke-g8','smoke-g128','g8','g128','profile-g8','profile-g128'):
    p.add_argument('--'+name,required=True,type=Path)
p.add_argument('--trials',type=int,default=3);p.add_argument('--profile-trials',type=int,default=2);a=p.parse_args()
def extract(path,tag,expected,pass_tag):
    raw=path.read_bytes();lines=raw.decode(errors='replace').splitlines()
    assert sum(line==pass_tag for line in lines)==1,(path,pass_tag)
    rows=[json.loads(line[len(tag)+1:])for line in lines if line.startswith(tag+' ')]
    assert len(rows)==expected,(path,len(rows),expected)
    return rows,hashlib.sha256(raw).hexdigest()
rows={};files={}
for name,n in [('smoke-g8',3),('smoke-g128',3),('g8',6*a.trials),('g128',6*a.trials),
               ('profile-g8',2*a.profile_trials),('profile-g128',2*a.profile_trials)]:
    tag='LARGE_PROFILE'if name.startswith('profile-')else 'LARGE_DATA'
    rows[name],files[name]=extract(getattr(a,name.replace('-','_')),tag+'_ROW',n,tag+'_MATRIX_PASS rows='+str(n))
modules={}
for name,rr in rows.items():
    group=128 if name.endswith('128')else 8
    for r in rr:
        assert r['native_readonly'] and r['source_bytes']==16<<20 and r['fsync_group']==group
        assert r['acknowledged_groups']==128//group and len(r['pwrite_ns'])==128 and len(r['fsync_ns'])==128//group
        mode=r['mode']
        arm='profile'if name.startswith('profile-')else mode
        assert modules.setdefault(arm,r['module_sha256'])==r['module_sha256']
        if mode=='ntfs3':
            assert not r['exact_image'] and not r['standard_reopen'];continue
        assert r['exact_image'] and r['standard_reopen'] and r['counters']['pages']==4096 and r['counters']['errors']==0
        assert r['warm_write_sectors']==32768
        calls=r['counters']['batches'];assert r['warm_flush']==r['cold_flush']==calls==len(r['actual_batches'])
        expected=([256]*16 if group==8 else [2048]*2)
        assert [x['pages']for x in r['actual_batches']]==expected
        assert sum(x['pages']for x in r['actual_batches'])==4096 and all(0<x['members']<=128 for x in r['actual_batches'])
        if mode=='fast':
            s=r['session'];assert s['acknowledgements']==s['member_compares']==calls and s['full_census']==1 and s['omitted_census']==calls-1
            assert s['assumes_no_raw_metadata_writers']==1 and s['strict_terminal']==0 and s['live_home_control']==1
            assert r['reopen_session']['maps']==r['reopen_session']['acknowledgements']==0
            assert r['validation']['calls']==1 and r['cold_capture']['mode']==r['reopen_cold_capture']['mode']==1
        else: assert r['validation']['calls']==calls
        if arm=='profile':
            w=r['warm_sink'];assert mode=='fast' and w['calls']==w['fence_calls']==w['fence_ok']==calls and w['pages']==4096
            assert r['warm_front']['pw_calls']==128 and r['warm_front']['fs_calls']==128//group
assert set(modules)=={'baseline','fast','ntfs3','profile'} and len(set(modules.values()))==4
pairs=[]
for name,group in [('g8',8),('g128',128)]:
    rr=rows[name]
    for c in ('sparse','dense'):
        for i in range(1,a.trials+1):
            order=['baseline','fast','ntfs3'];rotation=(i-1+(c=='dense'))%3
            want=order[rotation:]+order[:rotation]
            xx={r['mode']:r for r in rr if r['case']==c and r['trial']==i}
            assert set(xx)==set(order) and all(r['order']==want for r in xx.values())
            assert len({r['seed_sha256']for r in xx.values()})==1 and len({r['guest_sha256']for r in xx.values()})==1
            pairs.append(dict(set=name,case=c,trial=i,order=want,
                warm_ns={m:xx[m]['warm_ns']for m in order},
                mount_ns={m:xx[m]['mount_ns']for m in order},
                flushes={m:xx[m]['warm_flush']for m in order}))
print(json.dumps(dict(log_sha256=files,module_sha256=modules,pairs=pairs,rows=rows),separators=(',',':'),sort_keys=True))
