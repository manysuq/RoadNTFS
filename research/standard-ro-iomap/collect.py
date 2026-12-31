#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Preserve every qualified read-only row and summarize matched contracts separately."""
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args();sha=lambda b:hashlib.sha256(b).hexdigest();module=sha((a.lab/'ro-iomap-stage-v2'/'rust_ntfs.ko').read_bytes());assert module=='710afcca83face02c200e4c2eafda423e2852a137367c2893a970a104b76e3b3';stock=set();logs={}
specs=[('ro-iomap-negative-smoke.log','RO_IOMAP',1),('ro-iomap-compare-smoke.log','RO_IOMAP',3),('ro-iomap-matrix.log','RO_IOMAP',36),('ro-iomap-negative-dense.log','RO_IOMAP',1),('ro-iomap-fault.log','RO_IOMAP_FAULT',2)]
for f,tag,n in specs:
 data=(a.lab/f).read_bytes();ls=data.decode(errors='replace').splitlines();rows=[json.loads(l.split(' ',1)[1])for l in ls if l.startswith(tag+'_ROW ')];assert len(rows)==n and tag+f'_PASS rows={n}'in ls,(f,len(rows))
 out=[]
 for r in rows:
  assert r['image_unchanged'] and r['physically_readonly']
  if tag=='RO_IOMAP_FAULT':assert r['module_sha256']==module and r['stock_native_readonly'] and r['fault']['read_errno']==r['fault']['next_errno']==5 and r['direct']['completed']==r['direct']['errors']==r['direct']['declined']==1
  else:
   assert r['exact_read'] and r['open']['write_sectors']==r['open']['flushes']==0
   ncall=128 if r['workload']=='seq' else 256;nbytes=(16<<20 if r['workload']=='seq'else 1<<20)
   if r['mode']=='ntfs3-direct':stock.add(r['module_sha256'])
   else:assert r['module_sha256']==module and r['stock_native_readonly'] and r['cohort']['sha']==r['bundle_sha256']
   if r.get('negatives'):assert r['direct']['errors']==1 and r['direct']['declined']==5
   for y in r['phases']:
    assert y['calls']==ncall and y['bytes']==nbytes and y['write_sectors']==y['flushes']==0 and len(y['call_ns'])==ncall
    if r['mode']=='road-direct':assert y['read_sectors']==nbytes//512
    elif r['mode']=='ntfs3-direct':assert y['read_sectors']>=nbytes//512
    y['call_median_ns']=st.median(y['call_ns']);y['call_max_ns']=max(y['call_ns']);y.pop('call_ns')
  out.append(r)
 logs[f]=dict(raw_sha256=sha(data),rows=out)
assert len(stock)==1
rows=logs['ro-iomap-matrix.log']['rows'];modes=['road-direct','road-buffered','ntfs3-direct'];stats={};paired=[0,0];total=0
for density in ['sparse','dense']:
 stats[density]={}
 for workload in ['seq','random']:
  x=[r for r in rows if r['density']==density and r['workload']==workload];assert len(x)==9 and len({r['seed_sha256']for r in x})==1
  for trial in (1,2,3):
   q=[r for r in x if r['trial']==trial];rot=(trial-1+(density=='dense')+(workload=='random'))%3;order=modes[rot:]+modes[:rot];assert [r['mode']for r in q]==order and all(r['order']==order for r in q)
  ss={};
  for mode in modes:
   q=[r for r in x if r['mode']==mode];assert len(q)==3
   ss[mode]=dict(mount_open_ns=st.median(r['open']['ns']for r in q),phases=[{k:st.median(r['phases'][phase][k]for r in q)for k in ('ns','cpu_ns','read_sectors','call_median_ns','call_max_ns')}for phase in (0,1)])
  for phase in (0,1):
   wins=sum(next(r['phases'][phase]['ns']for r in x if r['trial']==i and r['mode']=='road-direct')<next(r['phases'][phase]['ns']for r in x if r['trial']==i and r['mode']=='ntfs3-direct') for i in (1,2,3));paired[phase]+=wins;ss[f'direct_wins_phase_{phase}']=wins
  total+=3;stats[density][workload]=ss
print(json.dumps(dict(status='physically RO cohort only, same-contract direct comparisons; buffered arm contextual; no write authority',module_sha256=module,stock_sha256=next(iter(stock)),rows=sum(len(l['rows'])for l in logs.values()),paired_matrix_rows=36,direct_paired_wins=paired,direct_pairs_per_phase=total,stats=stats,logs=logs),separators=(',',':')))
