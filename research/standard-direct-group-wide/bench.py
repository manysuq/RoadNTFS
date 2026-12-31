#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""After completed qualification: width-only matched 16MiB direct comparison.
Road and stock both tested with 128KiB and 1MiB pwrite; byte order, data,
4/16MiB fsync cadence identical across the fresh same-seed quartet.
Permuted 1MiB blocks are not 4KiB random IO.
"""
import argparse,fcntl,hashlib,importlib.util,json,os,re,subprocess,tempfile,sys
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-session-fast'/'fault_fast.py';sp=importlib.util.spec_from_file_location('std_fault_original',P);old=importlib.util.module_from_spec(sp);sp.loader.exec_module(old)
sm,rg,nt,B=old.sm,old.rg,old.nt,old.B
sys.path.insert(0,str(H.parent/'standard-large-folio-chunks'))
from chunk_native_console import attach as attach_native_console
attach_native_console(rg.base)
sha=lambda b:hashlib.sha256(b).hexdigest();F=old.fields
MODES=('road-narrow','road-wide','stock-narrow','stock-wide')
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);p.add_argument('--module-sha',required=True)
p.add_argument('--qualification',type=Path,required=True);p.add_argument('--qualification-sha',required=True)
p.add_argument('--density',nargs='+',choices=['sparse','dense'],default=['sparse','dense'])
p.add_argument('--workload',nargs='+',choices=['sequential','permuted-1m'],default=['sequential','permuted-1m'])
p.add_argument('--group-mib',nargs='+',type=int,choices=[4,16],default=[4,16]);p.add_argument('--trials',type=int,choices=[1,4],default=4);a=p.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()and re.fullmatch('[0-9a-f]{64}',a.module_sha)
assert a.qualification.is_file()and not a.qualification.is_symlink()and sha(a.qualification.read_bytes())==a.qualification_sha
qual=json.loads(a.qualification.read_text())['summary']
assert qual['benchmark_eligible'] is True and qual['module_sha256']==a.module_sha and qual['ordinary_rows']==72 and qual['special_rows']==26 and qual['paired_rows']==16 and qual['home_mode']=='exact'
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();assert sha(ko)==a.module_sha
vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
native_modules=[(Path(rel).name[:-4],0o100400,subprocess.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst')]
def runvm(im,rd,readonly=False):
 assert im.is_file()and not im.is_symlink()and im.stat().st_nlink==1 and im.stat().st_size==128<<20
 with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:fcntl.flock(lk,fcntl.LOCK_EX);return rg.base.runvm(k,im,rd,readonly=readonly)
# Williams balanced order, four trials only in the full matrix.
ORDERS=((0,1,3,2),(1,2,0,3),(2,3,1,0),(3,0,2,1))
with tempfile.TemporaryDirectory(prefix='rntfs-direct-wide-bench-')as tmp:
 z=Path(tmp);native=sm.stock_init(z)
 exe=sm.cc(z,'direct-wide-bench',(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\n'+(H/'bench_guest.c').read_text())
 for density in a.density:
  d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
  seed=f['image'].read_bytes();assert len(seed)==128<<20
  records=sm.native_records(seed,f['ids']);runs=records[0][0];pages={vcn+j:l+j for vcn,l,n in runs for j in range(n)}
  assert len(pages)==len(set(pages.values()))==4096 and set(pages)==set(range(4096))
  mft_at=nt.get(seed,48,'Q')*B;mr=nt.rec_decode(seed[mft_at:mft_at+1024],512);mft_runs=nt.data(mr)[3]
  native_groups=len({nt.mapstart(mft_runs,(ino//4)*B,B,B)for ino in f['ids'][:2]});assert native_groups in (1,2)
  prior={name:nt.cli('ntfscat',str(f['image']),'/'+name)for name in ('stream.bin','lab-reserved.bin','lab-control.bin','$Bitmap','$LogFile')}
  assert prior['stream.bin']==v and prior['lab-reserved.bin']==r and prior['$LogFile']==bytes([255])*512*B
  expected=bytearray(seed);target=bytearray(v)
  for q in range(4096):
   value=bytes(((q+1)*57+j*5)&255 for j in range(256))*16
   off=pages[q]*B;expected[off:off+B]=value;target[q*B:(q+1)*B]=value
  for workload in a.workload:
   perm=workload=='permuted-1m';block_order=[(5+7*i)%16 if perm else i for i in range(16)]
   assert len(set(block_order))==16
   for group_mib in a.group_mib:
    group_bytes=group_mib<<20;groups=16//group_mib
    fence_order=[block_order[i:i+group_mib]for i in range(0,16,group_mib)]
    for trial in range(a.trials):
     order=[MODES[i]for i in ORDERS[(trial+int(density=='dense')+int(perm)+int(group_mib==16))%4]]
     for mode in order:
      stock=mode.startswith('stock-');wide=mode.endswith('-wide');width=(1<<20)if wide else (128<<10)
      calls=(16<<20)//width;step=group_bytes//width;assert calls//step==groups and calls%step==0
      w=d/f'{workload}-{group_mib}-{trial}-{mode}';w.mkdir();im=w/'disk.img'
      with im.open('xb')as fp:fp.write(seed);fp.flush();os.fsync(fp.fileno())
      entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0)]
      entries+=native_modules if stock else [('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('home-exact',0o100400,b'1',0,0)]
      if wide:entries.append(('wide',0o100400,b'1',0,0))
      if perm:entries.append(('permuted',0o100400,b'1',0,0))
      if group_mib==16:entries.append(('group16m',0o100400,b'1',0,0))
      rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries))
      log=runvm(im,rd);assert 'WARNING:'not in log and 'BUG:'not in log
      flags=F(log,'DIRECT_GROUP_WIDE_BENCH_MODE')
      assert flags==dict(stock=int(stock),wide=int(wide),exact=int(not stock),width=width,group_bytes=group_bytes,permuted=int(perm)),flags
      io=F(log,'DIRECT_GROUP_BENCH');assert io['calls']==calls and io['bytes']==16<<20 and io['step']==step and io['groups']==groups and io['pwrite_ns']>0 and io['fsync_ns']>0 and io['work_ns']>=io['pwrite_ns']+io['fsync_ns'],io
      pw=[tuple(map(int,m))for m in re.findall(r'^DIRECT_GROUP_CALL (\d+) (\d+)',log,re.M)];fs=[tuple(map(int,m))for m in re.findall(r'^DIRECT_GROUP_FS (\d+) (\d+)',log,re.M)]
      assert [i for i,_ in pw]==list(range(calls))and [i for i,_ in fs]==list(range(groups))and sum(t for _,t in pw)==io['pwrite_ns']and sum(t for _,t in fs)==io['fsync_ns']and all(t>0 for _,t in pw+fs)
      raw=im.read_bytes();now=sm.native_records(raw,f['ids']);assert now[0][0]==records[0][0] and now[1]==records[1] and tuple(now[0][1][1:3])==(io['mt'],io['ct']),now
      for name,val in prior.items():
       if name=='$LogFile' and stock:continue
       assert nt.cli('ntfscat',str(im),'/'+name)==(target if name=='stream.bin'else val),name
      row=dict(density=density,workload=workload,trial=trial+1,mode=mode,order=order,source_bytes=16<<20,request_bytes=width,group_mib=group_mib,group_bytes=group_bytes,acknowledged_groups=groups,
       block_order=block_order,fence_order=fence_order,payload_sha256=sha(target),seed_sha256=sha(seed),raw_sha256=sha(raw),module_sha256=sha(ko if not stock else native_modules[-1][2]),guest_sha256=sha(exe),pwrite_samples=[t for _,t in pw],fsync_samples=[t for _,t in fs],io=io,loaded_validation=flags)
      if not stock:
       assert raw==expected and now==records and io['work_write_sectors']==io['final_write_sectors']==(16<<20)//512 and io['work_flush']==io['final_flush']==groups,io
       s=F(log,'DIRECT_G1_SUMMARY');b=F(log,'DIRECT_G1_BIO');g=F(log,'DIRECT_GROUP');l=F(log,'DIRECT_G1_LIVE');hm=F(log,'DIRECT_GROUP_HOME');wd=F(log,'DIRECT_GROUP_WIDE')
       assert s==dict(completed=calls,bytes=16<<20,seq=calls,durable=calls,pending=0,flush_attempts=groups,fences=groups,acks=groups,implicit=0,full=3*groups,cache_pre=calls,cache_post=calls,errors=0),s
       assert g==dict(bounded=1,started=groups,serial=groups,durable_serial=groups,active=0,pending_requests=0,pending_pages=0,pending_touched=0,cap_rejects=0,peak_requests=step,peak_pages=group_bytes//B,peak_touched=group_bytes//B,bounded_home=2*calls-groups,fence_maps=2*groups,fence_pages=8192,fence_cache_pre=groups,fence_cache_post=groups,fence_probe_rejects=0,fence_range_rejects=0),g
       assert b['submitted']==b['callbacks'] and calls<=b['submitted']<=4096 and b['pages']==4096 and b['post']==calls and all(b[n]==0 for n in ('errors','rejected','protocol','user_partial','cancelled','wait_anomaly')),b
       assert l['attempts']==l['success']==2*calls+2*groups and l['pages']==8192+2*groups and l['reads']==l['attempts']*native_groups and l['bytes']==l['reads']*B and l['fail']==l['poison']==0,l
       passes=2*calls+2*groups
       assert hm['exact']==1 and hm['shadow']==hm['shadow_calls']==hm['poison']==0 and hm['calls']==hm['success']==passes and hm['blocks']==hm['hits']==passes*(4+native_groups)and hm['bytes']==passes*(512+(3+native_groups)*B),hm
       assert wd['wide']==int(wide) and wd['cap_pages']==width//B and wd['max_request']==width//B and 0<wd['max_parent']<=width//B and wd['high_parent']<=b['submitted'] and wd['cross_word']<=wd['high_parent'],wd
       if wide:assert wd['high_parent']>0
       else:assert wd['cross_word']==wd['high_parent']==0
       row.update(summary=s,group=g,bio=b,live=l,home=hm,wide_stats=wd,exact_whole_image=True)
      else:
       assert io['work_write_sectors']>=(16<<20)//512;row['exact_whole_image']=False
      nrd=rg.typed.native_init(w,k,native,[bytes(target),r]);ro=runvm(im,nrd,True);assert 'WARNING:'not in ro and 'BUG:'not in ro and im.read_bytes()==raw
      row['stock_native_readonly']=True
      print('DIRECT_GROUP_WIDE_BENCH_ROW '+json.dumps(row),flush=True);im.unlink()
print('DIRECT_GROUP_WIDE_BENCH_PASS',flush=True)
