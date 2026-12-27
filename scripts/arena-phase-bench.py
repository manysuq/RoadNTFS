#!/usr/bin/env python3
"""Alternating, equal-seed arena comparisons. Only purpose-built private QEMU clones."""
import argparse,json,os,pathlib,re,statistics,subprocess,sys,tempfile
import run as vm
p=argparse.ArgumentParser();p.add_argument('seed',type=pathlib.Path);p.add_argument('--pairs',type=int,default=5,choices=range(3,10));p.add_argument('--snapshot',action='store_true');a=p.parse_args()
seed=vm.regular(a.seed.resolve());out=pathlib.Path(tempfile.mkdtemp(prefix='phase-matrix-',dir=vm.TMP))
print('RESULTS',out,flush=True)
rows=[];cases=('native','sliced','owned') if a.snapshot else ('native','baseline','io')
for i in range(a.pairs):
 for case in cases[i%3:]+cases[:i%3]:
  env=dict(os.environ,RNTFS_ARENA_TRACE='0',RNTFS_ARENA_OWNED=str(int(case=='owned')),RNTFS_ARENA_VARIANT='baseline' if case=='native' else 'sliced' if case=='owned' else case)
  log=out/f'{i}-{case}.txt'
  with log.open('x') as f:subprocess.run([sys.executable,str(vm.ROOT/'scripts/arena-cloud-probe.py'),'--mode','native' if case=='native' else 'clean',str(seed)],stdout=f,stderr=subprocess.STDOUT,env=env,check=True)
  text=log.read_text();assert 'ARENA_CLOUD_EXACT' in text and 'ARENA_CLOUD_GUEST=PASS' in text
  if case!='native':
   if a.snapshot:assert ('ARENA_SNAPSHOT owned=1 handoffs=1' if case=='owned' else 'ARENA_SNAPSHOT owned=0 handoffs=0') in text
   m=re.search(r'RNTFS_ARENA_BULK enabled=(\d+) kernel_crc=(\d+) wal_pages=(\d+) home_pages=(\d+)',text)
   assert m and tuple(map(int,m.groups()))==((0,0,0,0) if case=='baseline' else (1,0,4096,4096)),case
  m=re.search(r'^ARENA_TIME acceptance_ns=(\d+) fsync_ns=(\d+) drain_ns=(\d+) total_ns=(\d+)',text,re.M);assert m
  row={'i':i,'case':case,'ns':list(map(int,m.groups()))};rows.append(row);print(row,flush=True)
(out/'times.json').write_text(json.dumps(rows,indent=2))
for case in cases:
 print('medians ms',case,[round(statistics.median(r['ns'][k] for r in rows if r['case']==case)/1e6,3) for k in range(4)])
for a,b in ((cases[2],cases[1]),(cases[2],cases[0])):
 print('median paired elapsed ratios',a,'/',b,[round(statistics.median(next(r['ns'][k] for r in rows if r['i']==i and r['case']==a)/next(r['ns'][k] for r in rows if r['i']==i and r['case']==b) for i in range(len(rows)//3)),3) for k in range(4)])
