#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Matched synthetic g1 O_DIRECT pwrite+fsync: V5 exact-shadow versus stock ntfs3.
No performance interpretation without all paired full raw/native checks."""
import argparse,fcntl,hashlib,importlib.util,json,os,re,subprocess,tempfile,sys
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-session-fast'/'fault_fast.py';sp=importlib.util.spec_from_file_location('std_fault_original',P);old=importlib.util.module_from_spec(sp);sp.loader.exec_module(old)
sm,rg,nt,B=old.sm,old.rg,old.nt,old.B
sys.path.insert(0,str(H.parent/'standard-large-folio-chunks'))
from chunk_native_console import attach as attach_native_console
attach_native_console(rg.base)
sha=lambda b:hashlib.sha256(b).hexdigest();F=old.fields
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);p.add_argument('--density',nargs='+',choices=['sparse','dense'],default=['sparse','dense']);p.add_argument('--workload',nargs='+',choices=['sequential','random'],default=['sequential','random']);p.add_argument('--trials',type=int,default=3);a=p.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink() and a.trials>0
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();assert sha(ko)=='22893957b9783711bce51dc78c0d0d33abc6cb81f3bd23fa8fba2f05ae84f29b'
vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
native_modules=[(Path(rel).name[:-4],0o100400,subprocess.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst')]
with tempfile.TemporaryDirectory(prefix='rntfs-direct-g1-bench-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=sm.cc(z,'direct-g1-bench',(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\n'+(H/'bench_guest.c').read_text())
 for density in a.density:
  d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0);seed=f['image'].read_bytes();assert len(seed)==128<<20
  records=sm.native_records(seed,f['ids']);runs=records[0][0];pages={vcn+j:l+j for vcn,l,n in runs for j in range(n)};assert len(pages)==len(set(pages.values()))==4096 and set(pages)==set(range(4096))
  prior={name:nt.cli('ntfscat',str(f['image']),'/'+name)for name in ('stream.bin','lab-reserved.bin','lab-control.bin','$Bitmap','$LogFile')}
  assert prior['stream.bin']==v and prior['lab-reserved.bin']==r
  for workload in a.workload:
   rand=workload=='random';calls=256 if rand else 128;width=B if rand else 32*B
   expected=bytearray(seed);target=bytearray(v);changes=set()
   for e in range(calls):
    page=(17+31*e)%4096 if rand else e*32
    for i in range(width//B):
     q=page+i;assert q not in changes;changes.add(q)
     value=bytes(((e+1)*57+i*29+j*5)&255 for j in range(256))*16
     off=pages[q]*B;expected[off:off+B]=value;target[q*B:(q+1)*B]=value
   for trial in range(a.trials):
    order=['road-direct-g1','ntfs3-direct'];rot=(trial+(density=='dense')+rand)%2;order=order[rot:]+order[:rot]
    for mode in order:
     w=d/f'{workload}-{trial}-{mode}';w.mkdir();im=w/'disk.img'
     with im.open('xb')as fp:fp.write(seed);fp.flush();os.fsync(fp.fileno())
     entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0)]
     entries+=native_modules if mode=='ntfs3-direct'else [('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
     if rand:entries.append(('random',0o100400,b'1',0,0))
     rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries))
     with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
     assert 'WARNING:'not in log and 'BUG:'not in log
     io=F(log,'DIRECT_G1_BENCH');assert io['calls']==calls and io['bytes']==calls*width and io['pwrite_ns']>0 and io['fsync_ns']>0 and io['work_ns']>=io['pwrite_ns']+io['fsync_ns'],io
     ts=[tuple(map(int,m))for m in re.findall(r'^DIRECT_G1_CALL (\d+) (\d+) (\d+)',log,re.M)]
     assert [i for i,_,_ in ts]==list(range(calls)) and sum(p for _,p,_ in ts)==io['pwrite_ns'] and sum(f for _,_,f in ts)==io['fsync_ns'] and all(p>0 and f>0 for _,p,f in ts)
     raw=im.read_bytes();now=sm.native_records(raw,f['ids'])
     assert now[0][0]==records[0][0] and now[1]==records[1] and tuple(now[0][1][1:3])==(io['mt'],io['ct']),now
     for name,val in prior.items():
      if name=='$LogFile' and mode=='ntfs3-direct':continue
      assert nt.cli('ntfscat',str(im),'/'+name)==(target if name=='stream.bin'else val),name
     row=dict(density=density,workload=workload,trial=trial+1,mode=mode,order=order,source_bytes=calls*width,acknowledged_groups=calls,seed_sha256=sha(seed),raw_sha256=sha(raw),module_sha256=sha(ko if mode=='road-direct-g1'else native_modules[-1][2]),guest_sha256=sha(exe),pwrite_samples=[p for _,p,_ in ts],fsync_samples=[f for _,_,f in ts],io=io)
     if mode=='road-direct-g1':
      assert raw==expected and now==records and io['work_write_sectors']==io['final_write_sectors']==calls*width//512 and io['work_flush']==io['final_flush']==calls,io
      s=F(log,'DIRECT_G1_SUMMARY');b=F(log,'DIRECT_G1_BIO')
      assert s==dict(completed=calls,bytes=calls*width,seq=calls,durable=calls,pending=0,flush_attempts=calls,fences=calls,acks=calls,implicit=0,full=4*calls,cache_pre=calls,cache_post=calls,errors=0),s
      assert b['submitted']==b['callbacks'] and calls<=b['submitted']<=len(changes) and b['pages']==len(changes) and b['post']==calls and all(b[n]==0 for n in ('errors','rejected','protocol','user_partial','cancelled','wait_anomaly')),b
      row.update(summary=s,bio=b,exact_whole_image=True)
     else:assert io['work_write_sectors']>=calls*width//512;row['exact_whole_image']=False
     nrd=rg.typed.native_init(w,k,native,[bytes(target),r]);ro=rg.base.runvm(k,im,nrd,readonly=True);assert 'WARNING:'not in ro and 'BUG:'not in ro and im.read_bytes()==raw
     row['stock_native_readonly']=True
     print('DIRECT_G1_BENCH_ROW '+json.dumps(row),flush=True);im.unlink()
print('DIRECT_G1_BENCH_PASS',flush=True)
