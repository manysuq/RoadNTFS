#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Clean, complete two-fixture/paired-mode scorecard, with strict evidence counts."""
import collections,json,statistics,sys
from pathlib import Path
def load(path):
    log=Path(path).read_text();rows=[json.loads(l[12:])for l in log.splitlines()if l.startswith('WITNESS_ROW ')]
    assert rows and log.rstrip().endswith(f'WITNESS_CLEAN_PASS rows={len(rows)}')
    assert log.count('SWAP_NTFS3_READONLY=PASS')==len(rows)
    assert log.count('WITNESS_CLEAN_REOPEN=PASS')==sum(r['mode'] in ('witness','fast','shadow')for r in rows)
    return rows
def compact(rows):
    out=[]
    for r in rows:
        mode=r['mode'];stock=mode=='ntfs3';ws=mode in ('witness','fast','shadow')
        assert len(r['pwrite_ns'])==len(r['fsync_ns'])==64
        assert r['native_readonly'] and r['exact_image']==(not stock)
        assert r['cold_flush']==(65 if stock else 73 if ws else 137)
        assert r['cold_write_sectors']>=2048 if stock else r['cold_write_sectors']==3200
        if ws:assert [int(x)for x in r['atomic'][0][:2]]==[0,0]
        if mode in ('fast','shadow'):
            a,b,c,z=r['reuse'];assert a==b==62 and c>=60 and z==(mode=='shadow')
        ms=lambda n:round(n/1e6,3)
        out.append(dict(fixture=r['case'],trial=r['trial'],mode=mode,order=r['order'].index(mode)+1,
            mount_open_ms=ms(r['mount_ns']),warm_ms=ms(r['warm_ns']),cold_ms=ms(r['cold_ns']),drain_ms=ms(r['drain_ns']),
            pwrite_sum_ms=ms(sum(r['pwrite_ns'])),fsync_sum_ms=ms(sum(r['fsync_ns'])),fsync_p50_ms=ms(statistics.median(r['fsync_ns'])),
            mount_cpu_ms=ms(r['cpu']['mount_ns']),warm_cpu_ms=ms(r['cpu']['warm_ns']),drain_cpu_ms=ms(r['cpu']['drain_ns']),
            warm_read_KiB=r['warm_read_sectors']/2,cold_read_KiB=r['cold_read_sectors']/2,cold_write_KiB=r['cold_write_sectors']/2,
            warm_flush=r['warm_flush'],cold_flush=r['cold_flush'],disk_service_ms=r['block_ms'],
            reuse=r.get('reuse'),module_sha256=r['module_sha256'],seed_sha256=r['seed_sha256']))
    return out
if __name__=='__main__':
    paired=load(sys.argv[1]);shadow=load(sys.argv[2])
    groups=collections.defaultdict(list)
    for r in paired:groups[r['case'],r['trial']].append(r)
    assert set(r['case']for r in paired)=={'sparse','dense'} and set(r['case']for r in shadow)=={'sparse','dense'}
    for g in groups.values():
        assert len(g)==4 and {r['mode']for r in g}=={'strict','witness','fast','ntfs3'}
        assert len({r['seed_sha256']for r in g})==1
    assert len(shadow)==2 and all(r['mode']=='shadow'for r in shadow)
    data={'paired':compact(paired),'shadow':compact(shadow)}
    print(json.dumps(data,separators=(',',':')))
