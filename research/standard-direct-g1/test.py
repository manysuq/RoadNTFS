#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate synthetic direct g1 writer qualification; no real disks.
Host independent native FILE map, exact RAW whole-image oracle, native RO reopen."""
import argparse,fcntl,hashlib,importlib.util,json,os,re,subprocess,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-session-fast'/'fault_fast.py'
sp=importlib.util.spec_from_file_location('std_fault_original',P);old=importlib.util.module_from_spec(sp);sp.loader.exec_module(old)
sm,rg,nt,B=old.sm,old.rg,old.nt,old.B
import sys
sys.path.insert(0,str(H.parent/'standard-large-folio-chunks'))
from chunk_native_console import attach as attach_native_console
attach_native_console(rg.base)
sha=lambda b:hashlib.sha256(b).hexdigest()
F=old.fields
MODES=['open-only','disabled','physical-ro','good','write-fault','flush-fault','partial','openers','poison']
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);p.add_argument('--density',nargs='+',choices=['sparse','dense'],default=['sparse','dense']);p.add_argument('--mode',nargs='+',choices=MODES,default=MODES[:-1]);p.add_argument('--direct-reopen',action='store_true');a=p.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
def fault(k,img,rd,sector,w):
 assert img.is_file()and not img.is_symlink()and img.stat().st_nlink==1 and img.stat().st_size==128<<20
 cfg=w/'fault.conf'
 rule=('[set-state]\nevent = "flush_to_disk"\nstate = "1"\nnew_state = "2"\n\n[inject-error]\nevent = "flush_to_disk"\niotype = "flush"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nstate = "2"\n'
       if sector is None else f'[inject-error]\nevent = "write_aio"\niotype = "write"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{sector}"\n')
 cfg.write_text(rule);extra=[]
 for env,option in [('RK_SWAP_BIOS','-bios'),('RK_SWAP_QEMU_L','-L')]:
  if env in os.environ:extra += [option,os.environ[env]]
 cmd=['qemu-system-x86_64','-machine','pc,accel=tcg','-cpu','max','-smp','2','-m','512','-nodefaults','-display','none','-serial','stdio','-monitor','none','-nic','none','-no-reboot',*extra,'-kernel',k/'vmlinuz','-initrd',rd,
      '-append','console=ttyS0 rdinit=/init panic=3 loglevel=7','-drive',f'if=none,id=rd0,file=blkdebug:{cfg}:{img},format=raw,cache=none','-device','virtio-blk-pci,drive=rd0,logical_block_size=512,physical_block_size=4096']
 with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
  fcntl.flock(lk,fcntl.LOCK_EX);q=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240)
 log=q.stdout.decode(errors='replace');print(log[-20000:],flush=True)
 assert q.returncode==0 and 'SWAP_GUEST=PASS' in log and '=FAIL'not in log and 'BUG:'not in log and 'WARNING:'not in log
 # A failed FLUSH can be reported only at driver/guest errno; fail closed if no actual evidence.
 assert 'I/O error' in log and 'DIRECT_G1_FAIL rc=-5' in log
 return log
with tempfile.TemporaryDirectory(prefix='rntfs-direct-g1-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1'
 subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',str(H/'guest.c'),'-o',str(exe)],check=True)
 for density in a.density:
  d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0);seed=f['image'].read_bytes();assert len(seed)==128<<20
  records=sm.native_records(seed,f['ids']);runs=records[0][0];pages={vcn+j:l+j for vcn,l,n in runs for j in range(n)};assert len(pages)==len(set(pages.values()))==4096 and set(pages)==set(range(4096))
  boundaries=[r1[0]+r1[2]-1 for r1,r2 in zip(runs,runs[1:]) if r1[0]+r1[2]==r2[0] and r1[1]+r1[2]!=r2[1]];assert boundaries
  partialpage=boundaries[0]
  prior={name:nt.cli('ntfscat',str(f['image']),'/'+name) for name in ('stream.bin','lab-reserved.bin','lab-control.bin','$Bitmap','$LogFile')}
  assert prior['stream.bin']==v and prior['lab-reserved.bin']==r and prior['$LogFile']==bytes([255])*512*B
  entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('partial-offset',0o100400,(partialpage*B).to_bytes(8,'little'),0,0)]
  for mode in a.mode:
   w=d/mode;w.mkdir();im=w/'disk.img'
   with im.open('xb') as fp:fp.write(seed);fp.flush();os.fsync(fp.fileno())
   rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries+[(mode,0o100400,b'1',0,0)]))
   if mode in ('write-fault','flush-fault'):
    sector=pages[1500]*B//512 if mode=='write-fault'else None;log=fault(k,im,rd,sector,w)
   else:
    sector=None
    try:
     with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd,readonly=mode=='physical-ro')
    except Exception:
     raw=im.read_bytes();print('DIRECT_G1_EXCLUDED '+json.dumps(dict(mode=mode,density=density,seed_sha256=sha(seed),raw_sha256=sha(raw),whole_unchanged=raw==seed)),flush=True);raise
   assert 'WARNING:'not in log and 'BUG:'not in log
   changed={}
   if mode in ('good','write-fault','flush-fault','poison'):changed[1200]=0x39
   if mode=='good':changed.update({q:0x9d for q in range(64,96)})
   if mode=='flush-fault':changed[1500]=0x6a
   if mode=='partial':changed[partialpage]=0x7b
   expected=bytearray(seed);target=bytearray(v)
   for page,byte in changed.items():
    off=pages[page]*B;expected[off:off+B]=bytes([byte])*B;target[page*B:(page+1)*B]=bytes([byte])*B
   raw=im.read_bytes();assert raw==expected and sm.native_records(raw,f['ids'])==records,('whole raw exact failed',mode)
   for name,val in prior.items():
    assert nt.cli('ntfscat',str(im),'/'+name)==(target if name=='stream.bin'else val),name
   row=dict(density=density,mode=mode,module_sha256=sha(ko),guest_sha256=sha(exe.read_bytes()),seed_sha256=sha(seed),raw_sha256=sha(raw),fault_sector=sector,changed=sorted(changed),exact_raw=True,native_records=True,control_log_bitmap_reserve_unchanged=True)
   if mode in ('disabled','physical-ro'):
    assert 'DIRECT_G1_DENIED=PASS' in log and 'STANDARD_MOUNT native_initial=1' not in log
   else:
    assert 'STANDARD_MOUNT native_initial=1 log_empty=1 metadata_immutable=1' in log
    s=F(log,'DIRECT_G1_SUMMARY');b=F(log,'DIRECT_G1_BIO');io=F(log,'DIRECT_G1_IO')
    assert b['submitted']==b['callbacks'] and b['wait_anomaly']==0 and s['implicit']==0,(s,b)
    count=2 if mode in ('good','flush-fault')else 1 if mode in ('write-fault','poison')else 0
    ack=2 if mode=='good'else 1 if mode in ('write-fault','flush-fault','poison')else 0
    assert (s['completed'],s['seq'],s['durable'],s['acks'],s['fences'],s['pending'])==(count,count,ack,ack,ack,int(mode=='flush-fault')),s
    assert s['flush_attempts']==ack+int(mode=='flush-fault') and s['errors']==int(mode not in ('good','open-only')),s
    assert s['bytes']==(33*B if mode=='good'else 2*B if mode=='flush-fault'else B if mode in ('write-fault','poison')else 0),s
    assert s['full']==8 if mode=='good' else s['full']>=2*count+2*ack,s
    assert b['errors']==int(mode=='write-fault') and b['rejected']==b['protocol']==int(mode=='poison') and b['user_partial']==int(mode=='partial'),b
    assert b['pages']==len(changed)+int(mode=='write-fault') and b['cancelled']==0,b
    if mode=='open-only':assert io['write_sectors']==io['flushes']==0 and all(val==0 for val in s.values()) and all(val==0 for val in b.values()) and 'DIRECT_G1_NEGATIVES=PASS' in log,(s,b,io)
    if mode in ('good','partial','openers','poison'):assert io['write_sectors']==len(changed)*B//512 and io['flushes']==ack,io
    if mode=='good':assert s['cache_pre']==s['cache_post']==2
    if mode=='partial':assert F(log,'DIRECT_G1_PARTIAL')==dict(offset=partialpage*B,sectors=B//512)
    row.update(summary=s,bio=b,io=io)
   nrd=rg.typed.native_init(w,k,native,[bytes(target),r]);ro=rg.base.runvm(k,im,nrd,readonly=True);assert 'WARNING:'not in ro and 'BUG:'not in ro and im.read_bytes()==raw
   row['stock_native_readonly']=True
   if a.direct_reopen and mode in ('good','write-fault','flush-fault','partial','poison','openers'):
    reopen=w/'direct-reopen.gz';reopen.write_bytes(rg.typed.newc(entries+[('open-only',0o100400,b'1',0,0)]))
    with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:fcntl.flock(lk,fcntl.LOCK_EX);relog=rg.base.runvm(k,im,reopen)
    assert 'DIRECT_G1_NEGATIVES=PASS' in relog and 'STANDARD_MOUNT native_initial=1 log_empty=1 metadata_immutable=1' in relog and 'WARNING:'not in relog and 'BUG:'not in relog
    assert all(v==0 for v in F(relog,'DIRECT_G1_SUMMARY').values()) and all(v==0 for v in F(relog,'DIRECT_G1_BIO').values()) and F(relog,'DIRECT_G1_IO')['write_sectors']==F(relog,'DIRECT_G1_IO')['flushes']==0
    assert im.read_bytes()==raw
    row['fresh_direct_no_write_admission']=True
   print('DIRECT_G1_ROW '+json.dumps(row),flush=True);im.unlink()
print('DIRECT_G1_PASS',flush=True)
