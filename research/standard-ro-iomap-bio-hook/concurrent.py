#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Concurrent direct READ hook qualification, physically RO synthetic fixtures."""
import argparse,fcntl,hashlib,importlib.util,json,os,re,subprocess,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-direct-capture'/'test.py'
spec=importlib.util.spec_from_file_location('cohort',P);co=importlib.util.module_from_spec(spec);spec.loader.exec_module(co);sm,rg,nt,B=co.sm,co.rg,co.nt,co.B
sha=lambda x:hashlib.sha256(x).hexdigest();p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);p.add_argument('--density',nargs='+',choices=['sparse','dense'],default=['sparse','dense']);a=p.parse_args();assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
s=(H.parent/'standard-concurrent-read'/'guest.c').read_bytes();assert sha(s)=='91b51f7b2bb2f24582bed981ca30a5e8ce86ac3f848bffef76c732c9e05acee3';s=s.decode()
def sub(a,b):
 global s
 assert s.count(a)==1,(a[:120],s.count(a));s=s.replace(a,b)
sub('#include <pthread.h>','#include <pthread.h>\n#include <stdatomic.h>\n#include <sys/ioctl.h>\n#include <linux/fs.h>')
sub('static unsigned char expected[FULL],result[2][CALLS][B];','static unsigned char expected[FULL],result[2][CALLS][B] __attribute__((aligned(4096)));\nstatic _Atomic unsigned active[2],peak[2];')
sub('uint64_t a=ns();ssize_t n=pread(w->fd,result[phase][i],B,(off_t)off_at(i));times[phase][i]=ns()-a;', 'unsigned live=atomic_fetch_add(&active[phase],1)+1,prev=atomic_load(&peak[phase]);while(live>prev&&!atomic_compare_exchange_weak(&peak[phase],&prev,live)){}uint64_t a=ns();ssize_t n=pread(w->fd,result[phase][i],B,(off_t)off_at(i));times[phase][i]=ns()-a;atomic_fetch_sub(&active[phase],1);')
sub('ctl("/proc/sys/kernel/printk","3\\n");','int dev=open("/dev/vda",O_RDONLY),ro=0;ck(dev>=0&&!ioctl(dev,BLKROGET,&ro)&&ro==1&&!close(dev),"physically read-only guest");ctl("/proc/sys/kernel/printk","3\\n");')
sub('"standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1 standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_single_read_phase=1"','"standard_native_audit=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 standard_grouped=1 standard_log_batch=1 ro_iomap=1"')
sub('stock?"ntfs3":"rntfsstdlab",MS_NOSUID|MS_NODEV|MS_NOATIME,stock?"iocharset=utf8":"standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers"','stock?"ntfs3":"rntfsroiodio",MS_RDONLY|MS_NOSUID|MS_NODEV|MS_NOATIME,stock?"iocharset=utf8":"standard_native_audit"')
sub('w[i].fd=open("/mnt/stream.bin",O_RDONLY);','w[i].fd=open("/mnt/stream.bin",O_RDONLY|O_DIRECT);')
sub('workers=%u ns=%llu cpu_ns=','workers=%u overlapping_calls=%u ns=%llu cpu_ns=')
sub('phase,CALLS,CALLS*B,workers,(unsigned long long)(end-t)','phase,CALLS,CALLS*B,workers,atomic_load(&peak[phase]),(unsigned long long)(end-t)')
sub('"STANDARD_SUMMARY ","STANDARD_FAST_SUMMARY ","STANDARD_LARGE_SINGLE_READ ","STANDARD_SINGLE_PHASE ","STANDARD_LARGE_READ_WAVE "','"DIRECT_COHORT ","DIRECT_RO_MOUNT ","RO_IOMAP ","RO_IOMAP_BIO "')
sub('ck(!umount("/mnt"),"ordinary close");','ck(!umount("/mnt"),"ordinary close");struct io final=used();ck(final.wr==boot.wr&&final.fl==boot.fl,"whole mount zero writes/flushes");')
def fields(log,tag):
 found=re.findall(r'^'+tag+r' ([^\r\n]+)',log,re.M);assert len(found)==1,(tag,found);return dict(re.findall(r'(\w+)=(\w+)',found[0]))
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
with tempfile.TemporaryDirectory(prefix='rntfs-ro-hook-concurrent-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);src=z/'threaded.c';exe=z/'threaded';src.write_text((rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\n'+s);subprocess.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror',str(src),'-o',str(exe)],check=True);nr=0
 for density in a.density:
  d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0);im=f['image'];seed=im.read_bytes();assert len(seed)==128<<20;before=sm.native_records(seed,f['ids']);serial,counters,_,_=co.bundle(im,f['ids']);digest=hashlib.sha256(serial).digest();bitmap=nt.cli('ntfscat',str(im),'/$Bitmap')
  entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('workers4',0o100400,b'1',0,0),('expected',0o100400,v,0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('roadntfs-direct-pin',0o100400,digest,0,0),('roadntfs-direct-seed',0o100400,serial,0,0)]
  rd=d/'guest.gz';rd.write_bytes(rg.typed.newc(entries))
  with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
   fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd,readonly=True);assert 'WARNING:'not in log and 'BUG:'not in log and 'CONCURRENT_READ_EXACT=PASS' in log
   opened={k:int(v)for k,v in fields(log,'CONCURRENT_OPEN').items()};assert opened['write_sectors']==opened['flushes']==0;phases=[]
   for phase in (0,1):
    ph={k:int(v)for k,v in fields(log,f'CONCURRENT_PHASE phase={phase}').items()};assert ph['calls']==256 and ph['bytes']==1<<20 and ph['workers']==4 and 2<=ph['overlapping_calls']<=4 and ph['read_sectors']==2048 and ph['write_sectors']==ph['flushes']==0,ph
    calls=[(int(idx),int(t))for idx,t in re.findall(rf'^CONCURRENT_CALL {phase} (\d+) (\d+)',log,re.M)];assert [idx for idx,_ in calls]==list(range(256)) and all(t>0 for _,t in calls);ph['call_ns']=[t for _,t in calls];phases.append(ph)
   zc={k:int(v)for k,v in fields(log,'RO_IOMAP').items()};assert zc==dict(calls=512,pages=512,maps=512,errors=0,declined=0,completed=512,bytes=2<<20),zc
   hook={k:int(v)for k,v in fields(log,'RO_IOMAP_BIO').items()};assert hook==dict(submitted=512,pages=512,callbacks=512,errors=0,rejected=0,protocol=0,post=512,user_partial=0,cancelled=0,wait_anomaly=0),hook
   cc=fields(log,'DIRECT_COHORT');names=['initialized','allocated','streams','physical','sparse','protected','clusters','comparisons','keys','index'];assert tuple(int(cc[n])for n in names)==counters and cc['sha']==digest.hex() and int(cc['initial'])==1 and int(cc['bytes'])==len(serial)
   assert im.read_bytes()==seed and sm.native_records(seed,f['ids'])==before
   for name,val in [('stream.bin',v),('lab-reserved.bin',r),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
   nrd=rg.typed.native_init(d,k,native,[v,r]);nlog=rg.base.runvm(k,im,nrd,readonly=True);assert 'WARNING:'not in nlog and 'BUG:'not in nlog and im.read_bytes()==seed
  print('RO_IOMAP_HOOK_CONCURRENT_ROW '+json.dumps(dict(density=density,workers=4,seed_sha256=sha(seed),bundle_sha256=digest.hex(),module_sha256=sha(ko),guest_sha256=sha(exe.read_bytes()),open=opened,phases=phases,direct=zc,hook=hook,cohort=cc,image_unchanged=True,physically_readonly=True,stock_native_readonly=True)),flush=True);nr+=1
print(f'RO_IOMAP_HOOK_CONCURRENT_PASS rows={nr}',flush=True)
