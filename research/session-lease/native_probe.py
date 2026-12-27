#!/usr/bin/env python3
"""Empirically qualify normal stock ntfs3 admission/default dirty flags on *new regular* synthetic media."""
from pathlib import Path
import tempfile,subprocess as sp,sys,os,shutil,re
H=Path(__file__).resolve().parent;sys.path.insert(0,str(H.parent/'ownership-swap'))
import guest_swap_gate as g,ownership_swap_fixture as nt
from guest_native_read import newc
B=4096
def vinfo(raw):
 z=nt.rec_decode(raw[3072:],512);a=[p for k,p,n in nt.attrs(z) if k==0x70];assert len(a)==1
 o=a[0]+nt.get(z,a[0]+20,'H');assert z[o+8:o+10]==b'\x03\x01'
 return z,o+10
def bit(raw):
 z,o=vinfo(raw);return nt.get(z,o,'H')
def mark(raw):
 z,o=vinfo(raw);assert nt.get(z,o,'H')==0;nt.p16(z,o,1)
 return raw[:3072]+nt.rec_encode(z,512)
def run():
 assert __debug__ and os.geteuid()!=0
 k=Path(os.environ['RK_SWAP_MODULES']).resolve()
 with tempfile.TemporaryDirectory(prefix='rntfs-open-probe-') as name:
  root=Path(name);exe=root/'pid1'
  sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',H/'native_guard.c','-o',exe],check=True)
  def mod(rel):
   return sp.run(['zstd','-dc',k/'kernel'/rel],check=True,stdout=sp.PIPE).stdout
  entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),
   ('init',0o100755,exe.read_bytes(),0,0),('ntfs3.ko',0o100400,mod('fs/ntfs3/ntfs3.ko.zst'),0,0),('nls_utf8.ko',0o100400,mod('fs/nls/nls_utf8.ko.zst'),0,0)]
  seed=root/'seed.img'
  with seed.open('xb') as f:f.truncate(g.V)
  nt.cli('mkntfs','-F','-q','-Q','-s','512','-c','4096','-L','LEASEQUAL',str(seed))
  user=root/'payload';user.write_bytes(bytes(B));nt.cli('ntfscp','-q',str(seed),str(user),'/foreign.bin')
  initial=seed.read_bytes();p,m=[nt.get(initial,o,'Q')*B for o in (48,56)]
  assert p!=m and bit(initial[p:p+B])==bit(initial[m:m+B])==0
  info=nt.cli('ntfsinfo','-F','/foreign.bin',str(seed)).decode()
  n=int(re.search(r'Dumping Inode (\d+)',info)[1]);mft=nt.data(nt.rec_decode(initial[p:p+1024],512))[3]
  rec=nt.mapstart(mft,n*1024,1024,B);file_runs=nt.data(nt.rec_decode(initial[rec:rec+1024],512))[3]
  payload=nt.mapstart(file_runs,0,B,B);assert initial[payload:payload+B]==bytes(B)
  for a,b,mode in ((0,0,'r'),(0,0,'w'),(1,0,'r'),(0,1,'r'),(0,1,'w'),(1,1,'r')):
   img=root/'guest.img';shutil.copyfile(seed,img)
   with img.open('r+b',buffering=0) as f:
    for x,present in ((p,a),(m,b)):
     if present:f.seek(x);f.write(mark(initial[x:x+B]))
    os.fsync(f.fileno())
   before=img.read_bytes()
   rd=root/'init.cpio.gz';rd.write_bytes(newc(entries+[('mode',0o100400,mode.encode(),0,0)]))
   log=g.runvm(k,img,rd,77)
   admitted='NATIVE_LEASE_NORMAL_RW_ADMITTED=1' in log
   assert admitted!=('NATIVE_LEASE_NORMAL_LOCATION_REFUSED=' in log)
   assert ('NATIVE_LEASE_FILE_FSYNC_ACK=1' in log)==(admitted and mode=='w')
   after=img.read_bytes();assert seed.read_bytes()==initial
   post=(bit(after[p:p+B]),bit(after[m:m+B]))
   # Verify only observable facts; do not assume refusal cannot alter log housekeeping.
   expectation=bytes((13+i*11)%256 for i in range(B)) if admitted and mode=='w' else bytes(B)
   assert after[payload:payload+B]==expectation
   native=sp.run(['ntfscat',str(img),'/foreign.bin'],stdout=sp.PIPE,stderr=sp.PIPE)
   if native.returncode==0:assert native.stdout==expectation
   else:assert a or b, 'native reader unexpectedly rejected initially clean media'
   # Native tool conservatively refusing an inconsistent/dirtied image is
   # not an oracle of its DATA contents: compare the independently mapped page.
   print('NATIVE_GUARD_CASE main/mirror=',a,b,'mode=',mode,'normal_rw=',admitted,'after=',post,'full_image_unchanged=',before==after,'ntfscat=',native.returncode,flush=True)
   img.unlink()
if __name__=='__main__':run()
