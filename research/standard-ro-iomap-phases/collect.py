#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args();sha=lambda b:hashlib.sha256(b).hexdigest();module=sha((a.lab/'ro-iomap-phase-stage'/'rust_ntfs.ko').read_bytes());assert module=='244b2ca3891d3e6f72352447ceb01af8c70054b91072de9ccd877d1be12d1650';logs={}
for f,n in [('ro-iomap-phase-smoke.log',1),('ro-iomap-phase-matrix.log',12)]:
 data=(a.lab/f).read_bytes();ls=data.decode(errors='replace').splitlines();rows=[json.loads(l.split(' ',1)[1])for l in ls if l.startswith('RO_IOMAP_PHASE_ROW ')];assert len(rows)==n and f'RO_IOMAP_PHASE_PASS rows={n}'in ls
 for r in rows:
  assert r['mode']=='road-direct' and r['module_sha256']==module and r['image_unchanged'] and r['physically_readonly'] and r['exact_read'] and r['stock_native_readonly'] and r['cohort']['sha']==r['bundle_sha256']
  b=16<<20 if r['workload']=='seq' else 1<<20;ncall=128 if r['workload']=='seq'else 256
  d=r['direct'];assert d['calls']==d['completed']==ncall*2 and d['bytes']==b*2 and d['pages']==b*2//4096 and d['errors']==d['declined']==0
  assert len(r['phases'])==2 and all(q['bytes']==b and q['calls']==ncall and q['read_sectors']==b//512 and q['write_sectors']==q['flushes']==0 for q in r['phases'])
  t=r['phase_profile'];r['total_ns']=sum(q['ns']for q in r['phases']);r['cpu_ns']=sum(q['cpu_ns']for q in r['phases']);assert set(t)=={'alloc_ns','pre_lock_ns','pre_prove_ns','io_ns','post_lock_ns','post_prove_ns'} and all(v>0 for v in t.values()) and sum(t.values())<=r['total_ns']
  r['prove_ns']=t['pre_prove_ns']+t['post_prove_ns'];r['unattributed_ns']=r['total_ns']-sum(t.values())
  for q in r['phases']:q['call_median_ns']=st.median(q.pop('call_ns'))
 logs[f]=dict(raw_sha256=sha(data),rows=rows)
stats={}
for d in ['sparse','dense']:
 stats[d]={}
 for w in ['seq','random']:
  x=[r for r in logs['ro-iomap-phase-matrix.log']['rows'] if r['density']==d and r['workload']==w];assert len(x)==3 and {r['trial']for r in x}=={1,2,3} and len({r['seed_sha256']for r in x})==1
  m=lambda k:st.median(r[k] for r in x)
  stats[d][w]=dict(total_ns=m('total_ns'),cpu_ns=m('cpu_ns'),prove_ns=m('prove_ns'),unattributed_ns=m('unattributed_ns'),phases={k:st.median(r['phase_profile'][k] for r in x)for k in x[0]['phase_profile']},prove_pct=st.median(100*r['prove_ns']/r['total_ns']for r in x),io_pct=st.median(100*r['phase_profile']['io_ns']/r['total_ns']for r in x))
print(json.dumps(dict(status='diagnostic wall attribution; not exact CPU attribution, no writable qualification',module_sha256=module,rows=13,stats=stats,logs=logs),separators=(',',':')))
