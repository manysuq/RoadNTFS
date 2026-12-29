#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Sanitize observed clean writer rows for incremental checkpointing on the source host.

The runner emits a row only after its full independent oracle/readback.
An absent terminal marker remains incomplete. This script never accepts
arbitrary image paths, executes a workload or reads a storage device.
"""
import argparse,json,statistics,collections
from pathlib import Path
def clean_row(r):
    mode=r['mode'];stock=mode=='ntfs3';ws=mode in ('fast','wave','wave_shadow')
    assert mode in ('witness','fast','wave','wave_shadow','ntfs3')
    assert r['native_readonly'] and r['exact_image']==(not stock)
    assert len(r['pwrite_ns'])==len(r['fsync_ns'])==64
    assert r['source_bytes']==1048576 and r['cold_flush']==(65 if stock else 73)
    if stock:assert r['cold_write_sectors']>=2048
    else:
        assert r['cold_write_sectors']==3200 and r['warm_read_sectors']>=512
        assert [int(x)for x in r['atomic'][0][:2]]==[0,0]
    if ws:
        a,b,c,z=r['reuse'];assert a==b==62 and c>=60 and z==(mode=='wave_shadow')
        w=r['wave'];assert w['mode']==(mode!='fast')
        assert w['reads']==256 and w['groups']==(256 if mode=='fast' else 64)
        assert w['decisions']==64 and w['fences']==r['warm_flush']
    ms=lambda x:round(x/1e6,3)
    return dict(case=r['case'],trial=r['trial'],mode=mode,order=r['order'],
        warm_ms=ms(r['warm_ns']),mount_open_ms=ms(r['mount_ns']),cold_ms=ms(r['cold_ns']),
        drain_ms=ms(r['drain_ns']),warm_cpu_ms=ms(r['cpu']['warm_ns']),
        mount_cpu_ms=ms(r['cpu']['mount_ns']),drain_cpu_ms=ms(r['cpu']['drain_ns']),
        pwrite_sum_ms=ms(sum(r['pwrite_ns'])),fsync_sum_ms=ms(sum(r['fsync_ns'])),
        fsync_p50_ms=ms(statistics.median(r['fsync_ns'])),
        cold_write_KiB=r['cold_write_sectors']/2,warm_read_KiB=r['warm_read_sectors']/2,
        cold_read_KiB=r['cold_read_sectors']/2,cold_flush=r['cold_flush'],warm_flush=r['warm_flush'],
        block_service_ms=r['block_ms'],atomic_minmax=[int(x)for x in r['atomic'][0][:2]]if not stock else None,
        reuse=r.get('reuse'),wave=r.get('wave'),module_sha256=r['module_sha256'],seed_sha256=r['seed_sha256'],
        native_readonly=True,exact_image=r['exact_image'])
def snapshot(path):
    if not path.exists():return {'complete':False,'rows':[]}
    log=path.read_text();rows=[]
    for line in log.splitlines():
        # A concurrent reader may see the final partial JSON line. Do not
        # promote that line into an observed result.
        if line.startswith('WITNESS_ROW '):
            try:r=json.loads(line[12:])
            except json.JSONDecodeError:
                if line==log.splitlines()[-1]:break
                raise
            rows.append(clean_row(r))
    complete=log.rstrip().endswith(f'WITNESS_CLEAN_PASS rows={len(rows)}')
    if complete:
        assert log.count('SWAP_NTFS3_READONLY=PASS')==len(rows)
        assert log.count('WITNESS_CLEAN_REOPEN=PASS')==sum(r['mode']!='ntfs3'for r in rows)
    keys={(r['case'],r['trial'],r['mode'])for r in rows}
    assert len(keys)==len(rows)
    return {'complete':complete,'rows':rows}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--paired',type=Path,required=True);p.add_argument('--shadow',type=Path,required=True)
    a=p.parse_args();d={'paired':snapshot(a.paired),'shadow':snapshot(a.shadow)}
    if d['paired']['complete']:
        groups=collections.defaultdict(list)
        for r in d['paired']['rows']:groups[r['case'],r['trial']].append(r)
        for group in groups.values():
            assert len(group)==4 and {r['mode']for r in group}=={'witness','fast','wave','ntfs3'}
            assert len({r['seed_sha256']for r in group})==1
            q={r['mode']:r for r in group}
            assert q['fast']['module_sha256']==q['wave']['module_sha256']
    print(json.dumps(d,separators=(',',':')))
