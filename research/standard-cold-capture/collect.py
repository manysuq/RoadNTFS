#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Retain every raw diagnostic row and exact counterbalanced pair."""
import argparse,hashlib,json,statistics
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
for name in ('admission','smoke','g1','g4','eio'):p.add_argument('--'+name,required=True,type=Path)
p.add_argument('--trials',type=int,default=4);a=p.parse_args()
def extract(path,tag,expected,pass_tag):
    raw=path.read_bytes();lines=raw.decode(errors='replace').splitlines()
    assert sum(line==pass_tag for line in lines)==1,(path,pass_tag)
    rows=[json.loads(line[len(tag)+1:])for line in lines if line.startswith(tag+' ')]
    assert len(rows)==expected,(path,len(rows),expected)
    return rows,hashlib.sha256(raw).hexdigest()
rows={};files={}
for name,tag,n,end in [('admission','COLD_ADMISSION_ROW',13,'COLD_ADMISSION_PASS'),
    ('smoke','COLD_CAPTURE_ROW',6,'COLD_CAPTURE_MATRIX_PASS rows=6'),
    ('g1','COLD_CAPTURE_ROW',4*a.trials,'COLD_CAPTURE_MATRIX_PASS rows='+str(4*a.trials)),
    ('g4','COLD_CAPTURE_ROW',4*a.trials,'COLD_CAPTURE_MATRIX_PASS rows='+str(4*a.trials)),
    ('eio','GROUP_FAULT_ROW',10,'GROUP_FAULT_PASS')]:
    rows[name],files[name]=extract(getattr(a,name),tag,n,end)
assert all(r['whole_128MiB_unchanged']for r in rows['admission'])
assert len({(r['density'],r['mode'])for r in rows['admission']})==13
assert all(r['only_intended_data']and r['native_readonly'] for r in rows['eio'])
assert len({(r['density'],r['mode'],r['qualified'])for r in rows['eio']})==10
modules={r['module_sha256']for rr in rows.values()for r in rr};assert len(modules)==1
for name in ('smoke','g1','g4'):
    for r in rows[name]:
        assert r['exact_image'] and r['native_readonly'] and r['standard_reopen']
        n=64//r['fsync_group']
        assert r['warm_flush']==r['cold_flush']==r['acknowledged_groups']==r['counters']['batches']==n
        assert r['source_bytes']==1048576 and r['warm_write_sectors']==2048
        assert r['validation']['calls']==1 and r['counters']['errors']==0
        s=r['session'];assert s['acknowledgements']==s['member_compares']==n and s['full_census']==1 and s['omitted_census']==n-1
        assert s['assumes_no_raw_metadata_writers']==1 and s['strict_terminal']==0 and s['live_home_control']==1
        assert r['reopen_session']['maps']==r['reopen_session']['acknowledgements']==0
        for cold in (r['cold_capture'],r['reopen_cold_capture']):
            assert cold['raw_bytes']==1024*r['census_plan']['records'] and cold['phases']==7
            assert cold['mode']=={'scalar':0,'wave':1,'wave_shadow':2}[r['mode']]
            if r['mode']=='wave_shadow':assert cold['shadow_compares']==1 and cold['shadow_bytes']==cold['raw_bytes']
        assert r['cold_capture']['native_groups']==r['reopen_cold_capture']['native_groups']
pairs=[]
for name,group in [('g1',1),('g4',4)]:
    rr=rows[name]
    for c in ('sparse','dense'):
        for i in range(1,a.trials+1):
            b,f=sorted((r for r in rr if r['case']==c and r['trial']==i),key=lambda r:r['mode'])
            assert b['mode']=='scalar' and f['mode']=='wave' and b['fsync_group']==f['fsync_group']==group
            assert b['seed_sha256']==f['seed_sha256'] and b['guest_sha256']==f['guest_sha256']
            order=['scalar','wave'] if (i-1+(c=='dense'))%2==0 else ['wave','scalar']
            assert b['order']==f['order']==order
            assert b['cold_capture']['native_groups']==f['cold_capture']['wave_pages']
            row=dict(set=name,case=c,trial=i,warm_ns=[b['warm_ns'],f['warm_ns']],mount_ns=[b['mount_ns'],f['mount_ns']],
                cold_ns=[b['cold_ns'],f['cold_ns']],capture_ns=[b['cold_capture']['capture'],f['cold_capture']['capture']])
            pairs.append(row)
print(json.dumps(dict(log_sha256=files,module_sha256=modules.pop(),pairs=pairs,rows=rows),separators=(',',':'),sort_keys=True))
