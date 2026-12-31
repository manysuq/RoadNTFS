#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Matched synthetic O_DIRECT grouped pwrite/fsync; full vs bounded vs stock.
All arms same workload, exact group cadence, counterbalanced fresh seed."""
import argparse,fcntl,hashlib,importlib.util,json,os,re,subprocess,tempfile,sys
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-session-fast'/'fault_fast.py';sp=importlib.util.spec_from_file_location('std_fault_original',P);old=importlib.util.module_from_spec(sp);sp.loader.exec_module(old)
sm,rg,nt,B=old.sm,old.rg,old.nt,old.B
sys.path.insert(0,str(H.parent/'standard-large-folio-chunks'))
from chunk_native_console import attach as attach_native_console
attach_native_console(rg.base)
sha=lambda b:hashlib.sha256(b).hexdigest();F=old.fields
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);p.add_argument('--density',nargs='+',choices=['sparse','dense'],default=['sparse','dense']);p.add_argument('--workload',nargs='+',choices=['sequential','random'],default=['sequential','random']);p.add_argument('--group',nargs='+',type=int,choices=[1,4,128],default=[4,128]);p.add_argument('--trials',type=int,default=3);a=p.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink() and a.trials>0
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();assert sha(ko)=='52eb13a610a35a757862383da4b17895308e2a81c50209cb79aaa3702f909f2a'
vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
native_modules=[(Path(rel).name[:-4],0o100400,subprocess.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst')]
with tempfile.TemporaryDirectory(prefix='rntfs-direct-group-bench-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=sm.cc(z,'direct-group-bench',(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\n'+(H/'bench_guest.c').read_text())
 for density in a.density:
  d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0);seed=f['image'].read_bytes();assert len(seed)==128<<20
  records=sm.native_records(seed,f['ids']);runs=records[0][0];pages={vcn+j:l+j for vcn,l,n in runs for j in range(n)};assert len(pages)==len(set(pages.values()))==4096 and set(pages)==set(range(4096))
  mft_at=nt.get(seed,48,'Q')*B;mr=nt.rec_decode(seed[mft_at:mft_at+1024],512);mft_runs=nt.data(mr)[3];native_groups=len({nt.mapstart(mft_runs,(ino//4)*B,B,B)for ino in f['ids'][:2]});assert native_groups in (1,2)
  prior={name:nt.cli('ntfscat',str(f['image']),'/'+name)for name in ('stream.bin','lab-reserved.bin','lab-control.bin','$Bitmap','$LogFile')};assert prior['stream.bin']==v and prior['lab-reserved.bin']==r
  for workload in a.workload:
   rand=workload=='random';calls=256 if rand else 128;width=B if rand else 32*B
   expected=bytearray(seed);target=bytearray(v);changes=set()
   for e in range(calls):
    page=(17+31*e)%4096 if rand else e*32
    for i in range(width//B):
     q=page+i;assert q not in changes;changes.add(q)
     value=bytes(((e+1)*57+i*29+j*5)&255 for j in range(256))*16
     off=pages[q]*B;expected[off:off+B]=value;target[q*B:(q+1)*B]=value
   for step in a.group:
    groups=calls//step;assert calls%step==0
    for trial in range(a.trials):
     order=['road-full','road-bounded','ntfs3-direct'];rot=(trial+(density=='dense')+rand+(step==128))%3;order=order[rot:]+order[:rot]
     for mode in order:
      w=d/f'{workload}-{step}-{trial}-{mode}';w.mkdir();im=w/'disk.img'
      with im.open('xb')as fp:fp.write(seed);fp.flush();os.fsync(fp.fileno())
      entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0)]
      entries+=native_modules if mode=='ntfs3-direct'else [('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
      if rand:entries.append(('random',0o100400,b'1',0,0))
      if step!=4:entries.append((f'group{step}',0o100400,b'1',0,0))
      if mode=='road-bounded':entries.append(('bounded',0o100400,b'1',0,0))
      rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries))
      with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
      assert 'WARNING:'not in log and 'BUG:'not in log
      io=F(log,'DIRECT_GROUP_BENCH');assert io['calls']==calls and io['bytes']==calls*width and io['step']==step and io['groups']==groups and io['pwrite_ns']>0 and io['fsync_ns']>0 and io['work_ns']>=io['pwrite_ns']+io['fsync_ns'],io
      pw=[tuple(map(int,m))for m in re.findall(r'^DIRECT_GROUP_CALL (\d+) (\d+)',log,re.M)];fs=[tuple(map(int,m))for m in re.findall(r'^DIRECT_GROUP_FS (\d+) (\d+)',log,re.M)]
      assert [i for i,_ in pw]==list(range(calls))and [i for i,_ in fs]==list(range(groups))and sum(t for _,t in pw)==io['pwrite_ns']and sum(t for _,t in fs)==io['fsync_ns']and all(t>0 for _,t in pw+fs)
      raw=im.read_bytes();now=sm.native_records(raw,f['ids']);assert now[0][0]==records[0][0] and now[1]==records[1] and tuple(now[0][1][1:3])==(io['mt'],io['ct']),now
      for name,val in prior.items():
       if name=='$LogFile' and mode=='ntfs3-direct':continue
       assert nt.cli('ntfscat',str(im),'/'+name)==(target if name=='stream.bin'else val),name
      row=dict(density=density,workload=workload,trial=trial+1,mode=mode,order=order,source_bytes=calls*width,fsync_group=step,acknowledged_groups=groups,seed_sha256=sha(seed),raw_sha256=sha(raw),module_sha256=sha(ko if mode!='ntfs3-direct'else native_modules[-1][2]),guest_sha256=sha(exe),pwrite_samples=[t for _,t in pw],fsync_samples=[t for _,t in fs],io=io)
      if mode!='ntfs3-direct':
       assert raw==expected and now==records and io['work_write_sectors']==io['final_write_sectors']==calls*width//512 and io['work_flush']==io['final_flush']==groups,io
       s=F(log,'DIRECT_G1_SUMMARY');b=F(log,'DIRECT_G1_BIO');g=F(log,'DIRECT_GROUP');l=F(log,'DIRECT_G1_LIVE');bounded=mode=='road-bounded'
       assert s==dict(completed=calls,bytes=calls*width,seq=calls,durable=calls,pending=0,flush_attempts=groups,fences=groups,acks=groups,implicit=0,full=3*groups if bounded else 2*calls+2*groups,cache_pre=calls,cache_post=calls,errors=0),s
       assert g==dict(bounded=int(bounded),started=groups,serial=groups,durable_serial=groups,active=0,pending_requests=0,pending_pages=0,pending_touched=0,cap_rejects=0,peak_requests=step,peak_pages=step*width//B,peak_touched=step*width//B,bounded_home=2*calls-groups if bounded else 0,fence_maps=2*groups,fence_pages=2*len(changes),fence_cache_pre=groups,fence_cache_post=groups,fence_probe_rejects=0,fence_range_rejects=0),g
       assert b['submitted']==b['callbacks'] and calls<=b['submitted']<=len(changes) and b['pages']==len(changes) and b['post']==calls and all(b[n]==0 for n in ('errors','rejected','protocol','user_partial','cancelled','wait_anomaly')),b
       assert l['attempts']==l['success']==2*calls+2*groups and l['pages']==2*len(changes)+2*groups and l['reads']==l['attempts']*native_groups and l['bytes']==l['reads']*B and l['fail']==l['poison']==0,l
       row.update(summary=s,group=g,bio=b,live=l,exact_whole_image=True)
      else:
       assert io['work_write_sectors']>=calls*width//512;row['exact_whole_image']=False
      nrd=rg.typed.native_init(w,k,native,[bytes(target),r]);ro=rg.base.runvm(k,im,nrd,readonly=True);assert 'WARNING:'not in ro and 'BUG:'not in ro and im.read_bytes()==raw
      row['stock_native_readonly']=True
      print('DIRECT_GROUP_BENCH_ROW '+json.dumps(row),flush=True);im.unlink()
print('DIRECT_GROUP_BENCH_PASS',flush=True)
