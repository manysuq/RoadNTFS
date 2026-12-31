#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Parallel module option exclusions, actual no-write mount and raw/native proof."""
import argparse,fcntl,hashlib,importlib.util,json,os,subprocess,sys,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
sp=importlib.util.spec_from_file_location('std_fault_original',H.parent/'standard-session-fast'/'fault_fast.py')
orig=importlib.util.module_from_spec(sp);sp.loader.exec_module(orig)
sm,rg,nt,B=orig.sm,orig.rg,orig.nt,orig.B
sys.path.insert(0,str(H.parent/'standard-large-folio-chunks'))
from chunk_native_console import attach as attach_native_console
attach_native_console(rg.base)
a=argparse.ArgumentParser(description=__doc__);a.add_argument('--module',type=Path,required=True)
a.add_argument('--density',choices=['sparse','dense'],nargs='+',default=['sparse','dense']);modes=['valid','serial','nomount','nomodule','nodirect','small','nogroup','single1'];a.add_argument('--mode',choices=modes,nargs='+',default=modes);a=a.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
sha=lambda b:hashlib.sha256(b).hexdigest()
with tempfile.TemporaryDirectory(prefix='rntfs-parallel-admission-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1'
 subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',str(H/'admission_guest.c'),'-o',str(exe)],check=True)
 for density in a.density:
    d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
    seed=f['image'].read_bytes();assert len(seed)==128<<20
    records=sm.native_records(seed,f['ids']);bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap');logfile=nt.cli('ntfscat',str(f['image']),'/$LogFile')
    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
    for mode in a.mode:
      w=d/mode;w.mkdir();im=w/'disk.img';im.write_bytes(seed)
      rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries+[(mode,0o100400,b'1',0,0)]))
      with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
        fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
      assert 'WARNING:' not in log and 'BUG:' not in log
      rc=0 if mode in ('valid','serial')else 95 if mode=='nomodule'else 22;res=orig.fields(log,'PARALLEL_ADMISSION')
      assert res==dict(rc=-int(bool(rc)),errno=rc,expected=rc),res
      row=dict(density=density,mode=mode,admission=res,module_sha256=sha(ko),seed_sha256=sha(seed))
      if mode=='valid':
        pr=orig.fields(log,'STANDARD_PARALLEL_READ');assert pr['leases']==pr['released']==pr['submits']==pr['completed']==pr['inflight']==pr['active']==pr['peak']==pr['admit_entries']==pr['publish_entries']==0,pr
        assert pr['close_entries']==1 and pr['writer_checks']==sum(pr[k+'_entries']for k in ('admit','publish','fsync','close')),pr;row['gate']=pr
      else:assert 'STANDARD_PARALLEL_READ ' not in log
      if not rc:
        sv=orig.fields(log,'STANDARD_FAST_SUMMARY');assert sv['acknowledgements']==sv['maps']==sv['full_census']==sv['pending']==0,sv;row['session']=sv
        row['validation']=orig.fields(log,'STANDARD_VALIDATION')
        native_rd=rg.typed.native_init(w,k,native,[v,r]);ro=rg.base.runvm(k,im,native_rd,readonly=True);assert 'WARNING:' not in ro and 'BUG:' not in ro
        row['native_readonly']=True
      else:assert 'STANDARD_MOUNT native_initial=1' not in log and 'STANDARD_FAST_SUMMARY ' not in log
      assert im.read_bytes()==seed and sm.native_records(seed,f['ids'])==records
      for name,val in [('stream.bin',v),('lab-reserved.bin',r),('$Bitmap',bitmap),('$LogFile',logfile)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
      row['whole_fixture_unchanged']=True;print('PARALLEL_ADMISSION_ROW '+json.dumps(row),flush=True);im.unlink()
print('PARALLEL_ADMISSION_PASS',flush=True)
