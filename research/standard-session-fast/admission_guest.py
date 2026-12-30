#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Synthetic regular-file QEMU only; no device input or writes in guest."""
from pathlib import Path
import argparse,fcntl,hashlib,json,os,re,sys,tempfile
H=Path(__file__).resolve().parent
sys.path.insert(0,str(H.parent/'standard-data-only'))
import compare as c
sm,rg,B=c.sm,c.rg,c.B
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);a=p.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
with tempfile.TemporaryDirectory(prefix='rntfs-fast-admission-') as tmp:
 z=Path(tmp);d=z/'sparse';d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0);seed=f['image'].read_bytes();assert len(seed)==128<<20
 exe=sm.cc(z,'admission',(H/'admission_guest.c').read_text())
 for enabled in (0,1):
  w=z/str(enabled);w.mkdir();im=w/'disk.img';im.write_bytes(seed);assert im.read_bytes()==seed
  e=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('mnt2',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
  if enabled:e.append(('enable-fast',0o100400,b'1',0,0))
  rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(e))
  with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
   fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
  assert f'ADMISSION_PASS enabled={enabled}' in log and 'WARNING:' not in log and 'BUG:' not in log
  assert im.read_bytes()==seed
  denied=[(tag,int(rc),int(e),int(want))for tag,rc,e,want in re.findall(r'ADMISSION_DENY ([\w-]+) rc=(-?\d+) errno=(\d+) expected=(\d+)',log)]
  assert all(rc==-1 and e==want for tag,rc,e,want in denied)and len(denied)==(10 if enabled else 7),denied
  found=re.findall(r'^STANDARD_FAST_SUMMARY ([^\r\n]+)',log,re.M) # guest klogctl echo, not duplicate printk console line
  if enabled:
   assert len(found)==1
   val={k:int(v)for k,v in re.findall(r'(\w+)=(\d+)',found[0])};assert val==dict(normal_fast=1,assumes_no_raw_metadata_writers=1,strict_terminal=0,live_home_control=1,maps=0,map_pages=0,prospective=0,member_compares=0,full_census=0,omitted_census=0,acknowledgements=0,mismatches=0,oracle_rejects=0,pending=0,observed_error=0),val
  else:assert not found
  print('ADMISSION_ROW '+json.dumps(dict(enabled=enabled,denials=denied,fast_summary=found,whole_128MiB_unchanged=True,seed_sha256=hashlib.sha256(seed).hexdigest(),module_sha256=hashlib.sha256(ko).hexdigest())),flush=True)
print('ADMISSION_MATRIX_PASS')
