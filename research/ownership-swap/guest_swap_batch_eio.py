#!/usr/bin/env python3
"""Real QEMU failed-submission gate for the strictly qualified scratch DATA plug.
No block device, disk path or address inputs. Compare target, controls, metadata,
bitmap, neighboring bytes; touched scratch is explicitly allowed to be partial.
"""
from pathlib import Path
import tempfile,random,subprocess as sp,shutil,os
import guest_swap_gate as g
def main():
 assert __debug__ and os.geteuid()!=0
 k=Path(os.environ['RK_SWAP_MODULES']).resolve();v=[random.Random(seed).randbytes(g.N) for seed in (3102,8673,404)];reserved=random.Random(91).randbytes(g.N)
 with tempfile.TemporaryDirectory(prefix='rntfs-data-plug-eio-') as name:
  t=Path(name);image,head,groups,b,r,cookie=g.generate(t,True,v,reserved);seed=image.read_bytes()
  bmp=g.nt.cli('ntfscat',str(image),'/$Bitmap');g.instrument(t/'src',head);ko=g.build(t/'src',k)
  exe=t/'pid1';sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror',g.HERE/'guest_swap_init.c','-o',exe],check=True)
  rd=g.mkinit(t,v,ko,exe.read_bytes(),3,0,0);rr=g.mkinit(t,v,ko,exe.read_bytes(),1,0,0)
  img=t/'fault.img';shutil.copyfile(image,img);fault=t/'middata.conf'
  sector=(r[1]+g.N//2)//512
  fault.write_text(f'[inject-error]\nevent = "write_aio"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{sector}"\n')
  log=g.runvm(k,img,rd,private_fault=fault)
  assert 'SX_POST_SUBMIT_EIO window=2 bios=4 joined=4' in log
  assert 'SWAP_DATA_EIO amount=-1 errno=5 no-ACK' in log and 'SWAP_GUEST_ACK=' not in log and 'OWNERSHIP_KERNEL_COMMIT' not in log
  found=img.read_bytes();p=r[1];assert found[:p]==seed[:p] and found[p+g.N:]==seed[p+g.N:]
  assert found[p:p+4096]==v[1][:4096] and found[p+g.N-4096:p+g.N]==reserved[-4096:]
  assert found[p+g.N//2:p+g.N//2+512]==reserved[g.N//2:g.N//2+512]
  g.runvm(k,img,rr);assert img.read_bytes()==found;g.exact_raw(img,seed,groups,b,r,0,v,bmp)
  warm=t/'warm.img';shutil.copyfile(image,warm)
  wr=g.mkinit(t,v,ko,exe.read_bytes(),4,0,0);logs=g.runvm(k,warm,wr)
  assert 'SWAP_GUEST_ACK=2' in logs and logs.count('OWNERSHIP_EXTENT windows=0 fallback=4 bytes=16777216')==2
  g.exact_raw(warm,seed,groups,b,r,2,v,bmp)
  print('SX_VALID_CACHE_FALLBACK_PASS warm actual bdev pagecache -> no direct submission; bounded BH fallback, both epochs exact')
  assert image.read_bytes()==seed
  print('DATA_PLUG_INJECTED_EIO_PASS no ACK, original target/generation intact, only disposable scratch partially changed, fresh recovery exact')
if __name__=='__main__':main()
