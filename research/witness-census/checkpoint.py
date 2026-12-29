#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Sanitized complete rows, with exact comparable census scope and explicit completion."""
import argparse,collections,json,statistics
from pathlib import Path
def clean(r):
    mode=r['mode'];stock=mode=='ntfs3';candidate=mode in ('census','census_shadow')
    assert mode in ('wave','census','census_shadow','ntfs3')
    assert r['native_readonly'] and r['exact_image']==(not stock)
    assert r['source_bytes']==1048576 and len(r['pwrite_ns'])==len(r['fsync_ns'])==64
    assert r['cold_flush']==(65 if stock else 73)
    if stock:assert r['cold_write_sectors']>=2048
    else:
        assert r['cold_write_sectors']==3200 and r['warm_read_sectors']>=512
        assert [int(x)for x in r['atomic'][0][:2]]==[0,0]
        a,b,c,z=r['reuse'];assert a==b==62 and c>=60 and z==(mode=='census_shadow')
        w=r['wave'];assert w['mode']==1 and w['reads']==256 and w['groups']==64 and w['decisions']==64
        assert w['fences']==r['warm_flush']
        d=r['census'];assert d['mode']==candidate and d['shadow']==(mode=='census_shadow')
        assert d['calls']==d['hits']==64 and d['full']==0 and d['bytes']>0 and d['native_blocks']>0
        assert d['hot']+d['fallback']==d['pages']
        if candidate:assert d['pages']==d['native_blocks'] and d['spans'] and d['batches']
        else:assert not(d['spans'] or d['pages'] or d['batches'])
    ms=lambda x:round(x/1e6,3)
    return dict(case=r['case'],trial=r['trial'],mode=mode,order=r['order'],
      warm_ms=ms(r['warm_ns']),warm_cpu_ms=ms(r['cpu']['warm_ns']),mount_open_ms=ms(r['mount_ns']),
      mount_cpu_ms=ms(r['cpu']['mount_ns']),cold_ms=ms(r['cold_ns']),drain_ms=ms(r['drain_ns']),
      pwrite_sum_ms=ms(sum(r['pwrite_ns'])),fsync_sum_ms=ms(sum(r['fsync_ns'])),fsync_p50_ms=ms(statistics.median(r['fsync_ns'])),
      warm_read_KiB=r['warm_read_sectors']/2,cold_write_KiB=r['cold_write_sectors']/2,cold_flush=r['cold_flush'],
      block_service_ms=r['block_ms'],census=r.get('census'),wave=r.get('wave'),reuse=r.get('reuse'),
      seed_sha256=r['seed_sha256'],module_sha256=r['module_sha256'],native_readonly=True,exact_image=r['exact_image'])
def snapshot(path):
    if not path.exists():return {'complete':False,'rows':[]}
    log=path.read_text();rows=[]
    for line in log.splitlines():
        if line.startswith('WITNESS_ROW '):
            try:r=json.loads(line[12:])
            except json.JSONDecodeError:
                if line==log.splitlines()[-1]:break
                raise
            rows.append(clean(r))
    complete=log.rstrip().endswith(f'WITNESS_CLEAN_PASS rows={len(rows)}')
    if complete:
        assert log.count('SWAP_NTFS3_READONLY=PASS')==len(rows)
        assert log.count('WITNESS_CLEAN_REOPEN=PASS')==sum(r['mode']!='ntfs3'for r in rows)
    assert len({(r['case'],r['trial'],r['mode'])for r in rows})==len(rows)
    return dict(complete=complete,rows=rows)
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--paired',type=Path,required=True);a.add_argument('--shadow',type=Path,required=True)
    arg=a.parse_args();d={'paired':snapshot(arg.paired),'shadow':snapshot(arg.shadow)}
    if d['paired']['complete']:
        groups=collections.defaultdict(list)
        for r in d['paired']['rows']:groups[r['case'],r['trial']].append(r)
        for g in groups.values():
            assert len(g)==3 and {r['mode']for r in g}=={'wave','census','ntfs3'}
            assert len({r['seed_sha256']for r in g})==1
            q={r['mode']:r for r in g};assert q['wave']['module_sha256']==q['census']['module_sha256']
            for f in ('bytes','native_blocks','calls','hits','full'):assert q['wave']['census'][f]==q['census']['census'][f]
    print(json.dumps(d,separators=(',',':')))
