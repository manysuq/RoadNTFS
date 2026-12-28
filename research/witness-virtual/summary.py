#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Summarize non-sensitive counters from a completed clean compare.py stdout log."""
import hashlib,json,sys,statistics as st
from collections import defaultdict
from pathlib import Path
lines=Path(sys.argv[1]).read_text().splitlines();rows=[json.loads(l[12:])for l in lines if l.startswith('WITNESS_ROW ')]
if not rows or lines[-1]!=f'WITNESS_CLEAN_PASS rows={len(rows)}':raise ValueError('incomplete matrix')
seen=set();groups=defaultdict(list)
for r in rows:
    key=(r['case'],r['trial'],r['mode']); assert key not in seen;seen.add(key)
    assert r['native_readonly'] and r['exact_image']==(r['mode']!='ntfs3')
    assert len(r['fsync_ns'])==len(r['pwrite_ns'])==64
    groups[r['case'],r['trial']].append(r)
for group in groups.values():
    assert len(group)==4 and len({r['seed_sha256'] for r in group})==1
    assert {r['mode']for r in group}=={'witness','strict','split','ntfs3'}
print(json.dumps([{'fixture':r['case'],'trial':r['trial'],'mode':r['mode'],'order':r['order'].index(r['mode'])+1,
    'warm_ms':round(r['warm_ns']/1e6,3),'cold_ms':round(r['cold_ns']/1e6,3),'drain_ms':round(r['drain_ns']/1e6,3),
    'fsync_p50_ms':round(st.median(r['fsync_ns'])/1e6,3),'warm_read_KiB':r['warm_read_sectors']/2,'cold_read_KiB':r['cold_read_sectors']/2,
    'cold_write_KiB':r['cold_write_sectors']/2,'warm_flush':r['warm_flush'],'cold_flush':r['cold_flush'],
    'reported_atomic_minmax':list(map(int,r['atomic'][0][:2])) if r['atomic']else None,'module_sha256':r['module_sha256'],
    'seed_sha256':r['seed_sha256']}for r in rows],indent=2))
