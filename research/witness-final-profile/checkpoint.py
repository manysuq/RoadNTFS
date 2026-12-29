#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Retain completed clean profile cohorts, not guest console logs or images."""
import argparse,collections,json,sys
from pathlib import Path
here=Path(__file__).resolve().parent
from stage import METRICS
sys.path.insert(0,str(here.parent/'witness-census'))
from checkpoint import clean

def getrow(r):
    mode=r['mode'];assert mode in ('census','census_profile','ntfs3')
    q=clean(dict(r,mode='census' if mode=='census_profile' else mode));q['mode']=mode
    if mode=='census_profile':
        fp=r['profile'];fields={m+'_'+k for m in METRICS for k in ('ns','calls')}
        split_fields={m+'_'+k for m in ('open_first','open_active') for k in ('ns','calls')}
        assert set(fp) in (fields,fields-split_fields)
        if 'open_first_calls' in fp:assert fp['open_first_calls']==1 and fp['open_active_calls']==63
        assert all(isinstance(v,int) and v>=0 for v in fp.values())
        for m in ('publish','alloc','plan','expected','admit','cursor','parser','proof','source','open','data','data_wait','decision','d_wait','pwrite','fsync','commit'):
            assert fp[m+'_calls']==64,(m,fp[m+'_calls'])
        for m in ('home','drain','close','writepages'):
            assert fp[m+'_calls']>0
        q['profile']=fp
    else:assert 'profile' not in r
    import statistics
    f=r['fsync_ns'];q.update(first_sync_ms=round(f[0]/1e6,3),after_first_sync_sum_ms=round(sum(f[1:])/1e6,3),
       after_first_sync_p50_ms=round(statistics.median(f[1:])/1e6,3),sync_33_ms=round(f[32]/1e6,3))
    return q

def snapshot(path):
    if not path.exists():return {'complete':False,'rows':[],'groups':[]}
    lines=path.read_text().splitlines();rows=[]
    for i,line in enumerate(lines):
        if line.startswith('WITNESS_ROW '):
            try:r=json.loads(line[12:])
            except json.JSONDecodeError:
                if i==len(lines)-1:break
                raise
            rows.append(getrow(r))
    assert len({(r['case'],r['trial'],r['mode'])for r in rows})==len(rows)
    groups=collections.defaultdict(list)
    for r in rows:groups[r['case'],r['trial']].append(r)
    done=[]
    for (case,trial),group in groups.items():
        if len(group)!=3:continue
        q={r['mode']:r for r in group};assert set(q)=={'census','census_profile','ntfs3'}
        a,b=q['census'],q['census_profile']
        assert len({r['seed_sha256']for r in group})==1 and a['module_sha256']==b['module_sha256']
        for field in ('bytes','native_blocks','calls','hits','full','hot','fallback','pages','spans','batches'):
            assert a['census'][field]==b['census'][field],field
        assert a['cold_write_KiB']==b['cold_write_KiB'] and a['cold_flush']==b['cold_flush']
        done.append(dict(case=case,trial=trial,rows=group))
    complete=bool(lines and lines[-1]==f'WITNESS_CLEAN_PASS rows={len(rows)}')
    if complete:
        assert len(done)*3==len(rows)
        assert lines.count('SWAP_NTFS3_READONLY=PASS')<=len(rows) # serial prefix/newline varies
        assert sum('SWAP_NTFS3_READONLY=PASS' in l for l in lines)==len(rows)
        assert sum('WITNESS_CLEAN_REOPEN=PASS' in l for l in lines)==sum(r['mode']!='ntfs3'for r in rows)
    return dict(complete=complete,rows=rows,groups=done)
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('log',type=Path);print(json.dumps(snapshot(a.parse_args().log),separators=(',',':')))
