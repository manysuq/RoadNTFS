#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual synthetic normal VFS mutation refusals after qualification."""
import argparse,fcntl,hashlib,json,os,re,sys,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
from compare_fast import fields,zero,sm,rg,nt,B,s
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);a=p.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
with tempfile.TemporaryDirectory(prefix='rntfs-fast-mutators-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=sm.cc(z,'mutators',(H/'mutator_guest.c').read_text())
 for density in ('sparse','dense'):
  d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
  seed=f['image'].read_bytes();assert len(seed)==128<<20
  before=sm.native_records(seed,f['ids']);im=d/'mutators.img';im.write_bytes(seed)
  bitmap=nt.cli('ntfscat',str(im),'/$Bitmap');logfile=nt.cli('ntfscat',str(im),'/$LogFile')
  truth=bytearray(v);truth[61*B:65*B]=bytes([0x9d])*4*B;truth[320*B:324*B]=bytes([0x6a])*4*B
  expected=s.exact_image(seed,before[0][0],truth)
  e=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
  rd=d/'guest.gz';rd.write_bytes(rg.typed.newc(e))
  with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
   fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
  assert 'MUTATOR_PASS' in log and 'WARNING:' not in log and 'BUG:' not in log
  denied=[(tag,int(rc),int(err))for tag,rc,err in re.findall(r'MUTATOR_DENY ([\w-]+) rc=(-?\d+) errno=(\d+)',log)]
  assert len(denied)==15 and all(rc==-1 for _,rc,_ in denied),denied
  ss=fields(log,'STANDARD_SUMMARY');assert ss['rc']==ss['errors']==0 and ss['batches']==2 and ss['pages']==8
  sv=fields(log,'STANDARD_FAST_SUMMARY');assert sv==zero('fast',2),sv
  vd=fields(log,'STANDARD_VALIDATION');assert vd['calls']==vd['hits']==1 and vd['full']==0
  cd=fields(log,'STANDARD_CONTROL');assert cd['calls']==2 and cd['bytes']==2*38*B
  raw=im.read_bytes();assert raw==expected and sm.native_records(raw,f['ids'])==before
  for name,val in [('stream.bin',truth),('lab-reserved.bin',r),('$Bitmap',bitmap),('$LogFile',logfile)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
  native_rd=rg.typed.native_init(d,k,native,[bytes(truth),r]);ro=rg.base.runvm(k,im,native_rd,readonly=True)
  assert 'WARNING:' not in ro and 'BUG:' not in ro and im.read_bytes()==raw
  print('MUTATOR_ROW '+json.dumps(dict(density=density,denials=denied,summary=ss,session=sv,validation=vd,control=cd,whole_image_expected=True,native_readonly=True,seed_sha256=hashlib.sha256(seed).hexdigest(),module_sha256=hashlib.sha256(ko).hexdigest())),flush=True)
print('MUTATOR_MATRIX_PASS')
