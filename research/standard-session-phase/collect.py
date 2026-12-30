#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Retain every diagnostic row, validate paired cohorts and summarize times."""
import argparse,hashlib,json
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
for name in ('smoke','g1','g4'):
    p.add_argument('--'+name,required=True,type=Path)
p.add_argument('--eio',type=Path)
a=p.parse_args()
def extract(path,tag,expected,pass_tag):
    raw=path.read_bytes()
    lines=raw.decode(errors='replace').splitlines()
    assert sum(line==pass_tag for line in lines)==1,(path,pass_tag)
    rows=[json.loads(line[len(tag)+1:]) for line in lines if line.startswith(tag+' ')]
    assert len(rows)==expected,(path,len(rows),expected)
    return rows,hashlib.sha256(raw).hexdigest()
files={}
rows={}
for name,n in [('smoke',2),('g1',8),('g4',8)]:
    rows[name],files[name]=extract(getattr(a,name),'STD_PROFILE_ROW',n,'STD_PROFILE_MATRIX_PASS rows='+str(n))
if a.eio:
    rows['eio'],files['eio']=extract(a.eio,'GROUP_FAULT_ROW',10,'GROUP_FAULT_PASS')
    assert all(r['only_intended_data'] and r['native_readonly'] for r in rows['eio'])
    assert len({(r['density'],r['mode'],r['qualified'])for r in rows['eio']})==10
modules={}
def check(r):
    assert r['exact_image'] and r['native_readonly'] and r['standard_reopen']
    assert modules.setdefault(r['mode'],r['module_sha256'])==r['module_sha256']
    n=64//r['fsync_group']
    assert r['warm_flush']==r['cold_flush']==r['acknowledged_groups']==r['counters']['batches']==n
    assert r['source_bytes']==1048576 and r['warm_write_sectors']==2048
    assert r['counters']['errors']==0 and r['validation']['calls']==(1 if r['mode']=='fast' else n)
    if r['mode']=='fast':
        s=r['session']
        assert s['acknowledgements']==s['member_compares']==n and s['full_census']==1 and s['omitted_census']==n-1
        assert s['assumes_no_raw_metadata_writers']==1 and s['strict_terminal']==0 and s['live_home_control']==1
pairs=[]
for name,cs,trials in [('smoke',('sparse',),1),('g1',('sparse','dense'),2),('g4',('sparse','dense'),2)]:
    rr=rows[name]
    for r in rr:check(r)
    for c in cs:
        for i in range(1,trials+1):
            b,f=sorted((r for r in rr if r['case']==c and r['trial']==i),key=lambda r:r['mode'])
            assert b['mode']=='baseline' and f['mode']=='fast'
            assert b['seed_sha256']==f['seed_sha256'] and b['guest_sha256']==f['guest_sha256']
            order=['baseline','fast'] if (i-1+(c=='dense'))%2==0 else ['fast','baseline']
            assert b['order']==f['order']==order
            pairs.append(dict(set=name,case=c,trial=i,warm_ns=[b['warm_ns'],f['warm_ns']],mount_ns=[b['mount_ns'],f['mount_ns']]))
if a.eio:assert all(r['module_sha256']==modules['fast']for r in rows['eio'])
print(json.dumps(dict(log_sha256=files,module_sha256=modules,pairs=pairs,rows=rows),separators=(',',':'),sort_keys=True))
