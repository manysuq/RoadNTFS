#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary read EIO on a physically read-only synthetic image, no cutoff/write."""
import argparse,fcntl,hashlib,importlib.util,json,os,re,subprocess,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-direct-capture'/'test.py'
spec=importlib.util.spec_from_file_location('cohort',P);co=importlib.util.module_from_spec(spec);spec.loader.exec_module(co)
sm,rg,nt,B=co.sm,co.rg,co.nt,co.B
sha=lambda x:hashlib.sha256(x).hexdigest()
def fields(log,tag):
 m=re.findall(r'^'+tag+r' ([^\r\n]+)',log,re.M);assert len(m)==1,(tag,m);return dict(re.findall(r'(\w+)=(\w+)',m[0]))
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);p.add_argument('--density',nargs='+',choices=['sparse','dense'],default=['sparse','dense']);a=p.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
with tempfile.TemporaryDirectory(prefix='rntfs-ro-iomap-fault-') as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=sm.cc(z,'fault-guest',(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\n'+(H/'fault_guest.c').read_text());nr=0
 for density in a.density:
  d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0);im=f['image'];seed=im.read_bytes();assert im.is_file()and not im.is_symlink()and im.stat().st_nlink==1 and len(seed)==128<<20
  initial=sm.native_records(seed,f['ids']);runs=initial[0][0];pages=[l+j for vv,l,n in runs for j in range(n)];assert len(pages)==4096 and len(set(pages))==4096
  sector=pages[1500]*B//512;assert 0<sector<128*(1<<20)//512
  serial,counters,_,_=co.bundle(im,f['ids']);digest=hashlib.sha256(serial).digest();bitmap=nt.cli('ntfscat',str(im),'/$Bitmap')
  entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),('expected',0o100400,v[:B],0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('roadntfs-direct-pin',0o100400,digest,0,0),('roadntfs-direct-seed',0o100400,serial,0,0)]
  rd=d/'guest.gz';rd.write_bytes(rg.typed.newc(entries));cfg=d/'fault.conf';cfg.write_text(f'[inject-error]\nevent = "read_aio"\niotype = "read"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{sector}"\n')
  extra=[]
  for env,opt in [('RK_SWAP_BIOS','-bios'),('RK_SWAP_QEMU_L','-L')]:
   if env in os.environ:extra += [opt,os.environ[env]]
  cmd=['qemu-system-x86_64','-machine','pc,accel=tcg','-cpu','max','-smp','2','-m','512','-nodefaults','-display','none','-serial','stdio','-monitor','none','-nic','none','-no-reboot',*extra,'-kernel',k/'vmlinuz','-initrd',rd,'-append','console=ttyS0 rdinit=/init panic=3 loglevel=7','-drive',f'if=none,id=rd0,file=blkdebug:{cfg}:{im},format=raw,cache=none,readonly=on','-device','virtio-blk-pci,drive=rd0,logical_block_size=512,physical_block_size=4096']
  with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
   fcntl.flock(lk,fcntl.LOCK_EX);q=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240);log=q.stdout.decode(errors='replace');print(log[-6500:],flush=True);assert q.returncode==0 and 'SWAP_GUEST=PASS' in log and '=FAIL'not in log and 'BUG:'not in log and 'WARNING:'not in log and f'RO_IOMAP_BACKEND I/O error, dev vda, sector {sector}' in log
   fault={k:int(v)for k,v in fields(log,'RO_IOMAP_FAULT').items()};assert fault['read_errno']==fault['next_errno']==5 and fault['next_sectors']==fault['written_sectors']==fault['flushes']==0,fault
   zc={k:int(v)for k,v in fields(log,'RO_IOMAP').items()};assert zc==dict(calls=3,pages=2,maps=2,errors=1,declined=1,completed=1,bytes=B),zc
   cc=fields(log,'DIRECT_COHORT');names=['initialized','allocated','streams','physical','sparse','protected','clusters','comparisons','keys','index'];assert tuple(int(cc[n])for n in names)==counters and cc['sha']==digest.hex() and int(cc['initial'])==1 and int(cc['bytes'])==len(serial)
   assert im.read_bytes()==seed and sm.native_records(seed,f['ids'])==initial
   for name,val in [('stream.bin',v),('lab-reserved.bin',r),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
   nrd=rg.typed.native_init(d,k,native,[v,r]);nlog=rg.base.runvm(k,im,nrd,readonly=True);assert 'WARNING:'not in nlog and 'BUG:'not in nlog and im.read_bytes()==seed
  print('RO_IOMAP_FAULT_ROW '+json.dumps(dict(density=density,sector=sector,seed_sha256=sha(seed),bundle_sha256=digest.hex(),module_sha256=sha(ko),guest_sha256=sha(exe),fault=fault,direct=zc,cohort=cc,image_unchanged=True,physically_readonly=True,stock_native_readonly=True)),flush=True);nr+=1
print(f'RO_IOMAP_FAULT_PASS rows={nr}',flush=True)
