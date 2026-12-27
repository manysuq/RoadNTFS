#!/usr/bin/env python3
"""Measure Linux guest block counters beyond guest NTFS mount start; not physical SSD telemetry."""
import argparse,os,pathlib,re,subprocess,sys,tempfile
import run as vm
p=argparse.ArgumentParser();p.add_argument('seed',type=pathlib.Path);a=p.parse_args()
img=vm.regular(a.seed.resolve());d=pathlib.Path(tempfile.mkdtemp(prefix='budget-',dir=vm.TMP))
print('RESULTS',d,flush=True)
for variant in ('native','copied','owned'):
 dest=d/(variant+'.txt');env=dict(os.environ,RNTFS_ARENA_OWNED=str(int(variant=='owned')),RNTFS_ARENA_VARIANT='sliced',RNTFS_ARENA_TRACE='0',RNTFS_ARENA_BUDGET='1')
 with dest.open('x') as out: subprocess.run([sys.executable,str(vm.ROOT/'scripts/arena-cloud-probe.py'),'--mode','native' if variant=='native' else 'clean',str(img)],env=env,stdout=out,stderr=subprocess.STDOUT,check=True)
 log=dest.read_text()
 phases=re.findall(r'^ARENA_DISK phase=(\w+) read_sectors=(\d+) completed_writes=(\d+) write_sectors=(\d+) flushes=(\d+)',log,re.M)
 assert len(phases)==2 and phases[0][0]=='through_ack' and phases[1][0]=='drain' and 'ARENA_CLOUD_EXACT' in log
 print(variant,phases,flush=True)
