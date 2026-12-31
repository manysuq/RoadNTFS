#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args();sha=lambda b:hashlib.sha256(b).hexdigest();module=sha((a.lab/'ro-iomap-hook-stage-v2'/'rust_ntfs.ko').read_bytes());poison=sha((a.lab/'ro-iomap-hook-poison-stage'/'rust_ntfs.ko').read_bytes());assert module=='965a949dc02c59682537fe2a03ccaa17bf660d978ea1a8424d201b8bd3014360' and poison=='bac4ecd2cfad5d195829411672e00746ac75fc69d791a24464a6e6a3a845721c';logs={};allrows=[]
for f,tag,n,md in [('ro-iomap-hook-negative-smoke.log','RO_IOMAP_HOOK',1,module),('ro-iomap-hook-partial.log','RO_IOMAP_HOOK_PARTIAL',2,module),('ro-iomap-hook-eio.log','RO_IOMAP_HOOK_FAULT',2,module),('ro-iomap-hook-matrix.log','RO_IOMAP_HOOK',8,module),('ro-iomap-hook-poison.log','RO_IOMAP_HOOK_FAULT',2,poison),('ro-iomap-hook-concurrent.log','RO_IOMAP_HOOK_CONCURRENT',2,module)]:
 data=(a.lab/f).read_bytes();ls=data.decode(errors='replace').splitlines();rows=[json.loads(l.split(' ',1)[1])for l in ls if l.startswith(tag+'_ROW ')];assert len(rows)==n and tag+f'_PASS rows={n}'in ls,(f,len(rows))
 for r in rows:
  assert r['module_sha256']==md and r['physically_readonly'] and r['image_unchanged'] and r['stock_native_readonly'] and r['cohort']['sha']==r['bundle_sha256'];h=r['hook'];assert h['submitted']==h['callbacks'] and h['wait_anomaly']==h['cancelled']==0
  if md==poison:assert r['scratch_mismatch'] and r['fault']['read_errno']==117 and r['fault']['read_sectors']==r['fault']['next_sectors']==0 and h['rejected']==h['protocol']==1 and h['submitted']==1
  elif tag=='RO_IOMAP_HOOK_FAULT':assert not r['scratch_mismatch'] and h['errors']==1 and h['rejected']==h['protocol']==0 and r['fault']['read_errno']==r['fault']['next_errno']==5 and r['fault']['next_sectors']==0
  else:
   assert h['errors']==h['rejected']==h['protocol']==0
   if tag.endswith('PARTIAL'):assert r['partial_fault']['sectors']==8 and r['partial_fault']['errno']==14 and h['user_partial']==2
   if tag.endswith('CONCURRENT'):assert all(q['overlapping_calls']==4 and q['read_sectors']==2048 for q in r['phases']) and h['submitted']==h['pages']==h['callbacks']==512
  for q in r.get('phases',[]):
   assert q['write_sectors']==q['flushes']==0
   if 'call_ns'in q:q['call_median_ns']=st.median(q.pop('call_ns'))
  allrows.append(r)
 logs[f]=dict(raw_sha256=sha(data),rows=rows)
print(json.dumps(dict(status='actual physically RO READ-only iomap parent callback proof; no write authority',module_sha256=module,poison_sha256=poison,rows=len(allrows),hook_totals={k:sum(r['hook'][k] for r in allrows)for k in allrows[0]['hook']},logs=logs),separators=(',',':')))
