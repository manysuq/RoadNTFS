#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual synthetic cold admission and error controls; whole images unchanged."""
import argparse,fcntl,hashlib,json,os,re,subprocess,sys,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
sys.path.insert(0,str(H.parent/'standard-data-only'))
import compare as c
sm,rg,nt,B=c.sm,c.rg,c.nt,c.B
def fields(log,tag):
    found=re.findall(r'^'+tag+r' ([^\r\n]+)',log,re.M);assert len(found)==1,(tag,found)
    return {k:int(v)for k,v in re.findall(r'(\w+)=(-?\d+)',found[0])}
def fault_read(k,img,rd,sector,w):
    assert img.is_file()and not img.is_symlink()and img.stat().st_nlink==1 and img.stat().st_size==128<<20
    cfg=w/'fault.conf';cfg.write_text(f'[inject-error]\nevent = "read_aio"\niotype = "read"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{sector}"\n')
    extra=[]
    for env,option in [('RK_SWAP_BIOS','-bios'),('RK_SWAP_QEMU_L','-L')]:
        if env in os.environ:extra += [option,os.environ[env]]
    cmd=['qemu-system-x86_64','-machine','pc,accel=tcg','-cpu','max','-smp','2','-m','512','-nodefaults','-display','none','-serial','stdio','-monitor','none','-nic','none','-no-reboot',*extra,'-kernel',k/'vmlinuz','-initrd',rd,
      '-append','console=ttyS0 rdinit=/init panic=3 loglevel=7','-drive',f'if=none,id=rd0,file=blkdebug:{cfg}:{img},format=raw,cache=none','-device','virtio-blk-pci,drive=rd0,logical_block_size=512,physical_block_size=4096']
    with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
        fcntl.flock(lk,fcntl.LOCK_EX);p=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240)
    log=p.stdout.decode(errors='replace');print(log[-10000:],flush=True)
    assert p.returncode==0 and 'SWAP_GUEST=PASS' in log and '=FAIL' not in log and 'I/O error' in log and 'COLD_MFT_CAPTURE_FAIL rc=-5' in log
    return log
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);a=p.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
with tempfile.TemporaryDirectory(prefix='rntfs-cold-admission-') as tmp:
 z=Path(tmp);exe=sm.cc(z,'admission',(H/'admission_guest.c').read_text())
 for density in ('sparse','dense'):
  d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
  seed=f['image'].read_bytes();assert len(seed)==128<<20
  for mode in ('scalar','wave','shadow','poison','bad','nofast')+(('readfault',)if density=='dense'else ()):
   w=d/mode;w.mkdir();im=w/'disk.img';im.write_bytes(seed);assert im.read_bytes()==seed
   e=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),
      ('init',0o100755,exe,0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),(mode,0o100400,b'1',0,0)]
   rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(e))
   sector=None
   if mode=='readfault':
    # Independent host mapping of an interior ordinary bystander MFT
    # page, far from the system, target, reserve and control records.
    mft_at=nt.get(seed,48,'Q')*B;mr=nt.rec_decode(seed[mft_at:mft_at+1024],512)
    at,_,_,runs=nt.data(mr);records=nt.get(mr,at+48,'Q')//1024
    n=512;assert records>n+4 and all(abs(n-id)>32 for id in f['ids'])
    sector=nt.mapstart(runs,n*1024,B,B)//512
    log=fault_read(k,im,rd,sector,w)
   else:
    with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
     fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
   assert 'WARNING:' not in log and 'BUG:' not in log
   result=fields(log,'COLD_ADMISSION');assert im.read_bytes()==seed
   if mode in ('scalar','wave','shadow'):
    assert result==dict(rc=0,errno=0,expected=0)
    detail=fields(log,'COLD_MFT_CAPTURE');sv=fields(log,'STANDARD_FAST_SUMMARY')
    assert detail['mode']=={'scalar':0,'wave':1,'shadow':2}[mode] and detail['phases']==7
    assert sv['maps']==sv['map_pages']==sv['acknowledgements']==sv['full_census']==sv['omitted_census']==sv['pending']==sv['observed_error']==0
    assert detail['shadow_compares']==int(mode=='shadow')
   else:
    detail=None;assert result['rc']==-1 and result['errno']==result['expected']=={'poison':117,'bad':22,'nofast':22,'readfault':5}[mode]
    assert 'STANDARD_MOUNT native_initial=1' not in log and 'STANDARD_SESSION_FAST ' not in log
    if mode=='poison':assert 'COLD_MFT_SHADOW_MISMATCH' in log
    if mode=='readfault': assert 'COLD_MFT_CAPTURE_FAIL rc=-5' in log
   print('COLD_ADMISSION_ROW '+json.dumps(dict(density=density,mode=mode,sector=sector,result=result,detail=detail,whole_128MiB_unchanged=True,seed_sha256=hashlib.sha256(seed).hexdigest(),module_sha256=hashlib.sha256(ko).hexdigest())),flush=True)
   im.unlink()
print('COLD_ADMISSION_PASS')
