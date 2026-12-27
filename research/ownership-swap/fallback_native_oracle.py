#!/usr/bin/env python3
"""Real disposable NTFS image: show precisely which FILE a stale address
changes after ownership exchange. Native ntfscat after both alternatives.
Separate from the abstract coordinator and a kernel integration or WAL test.
"""
from pathlib import Path
import tempfile,random,os,shutil,zlib
from on_image_decision import create,Media,nt
B=4096
def main():
 assert __debug__ and os.geteuid()!=0
 with tempfile.TemporaryDirectory(prefix='rntfs-fallback-oracle-') as name:
  t=Path(name);size=16<<20;old=random.Random(301).randbytes(size);new=random.Random(302).randbytes(size)
  patch=random.Random(303).randbytes(B);pos=123*B;im,root=create(name,size,old)
  def read(p,file):return nt.cli('ntfscat',str(p),'/'+file)
  def physical(media):
   live=nt.rec_decode(media.home()[0],512);runs=nt.data(live)[3]
   assert len(runs)==1 and runs[0][0]==0 and runs[0][2]*B==size
   return runs[0][1]*B
  bmp=read(im,'$Bitmap')
  with Media(im,root) as m:
   before=physical(m);m.mark_active(m.stage(new));assert m.recover()=='replayed' and m.checked_clean()==2;after=physical(m)
  assert before==root.ranges[0] and after==root.ranges[1] and before!=after
  assert read(im,'stream.bin')==new and read(im,'lab-reserved.bin')==old
  for stale in (True,False):
   d=t/('stale-negative.img' if stale else 'replanned-positive.img');shutil.copyfile(im,d)
   with Media(d,root) as m:
    assert m.checked_clean()==2;off=before if stale else physical(m);m.wr(off+pos,patch);m.fence()
   target=new if stale else new[:pos]+patch+new[pos+B:]
   scratch=old[:pos]+patch+old[pos+B:] if stale else old
   assert read(d,'stream.bin')==target and read(d,'lab-reserved.bin')==scratch and read(d,'$Bitmap')==bmp
   # Deliberately model the over-strict cross-protocol checker, not a call
   # to a mixed kernel. Last transfer's payload hash is correct at CLEAN,
   # but a subsequent legitimate fixed write does not advance map epoch.
   with Media(d,root) as reopened:
    assert reopened.checked_clean()==2 and physical(reopened)==after
   assert (zlib.crc32(target)==zlib.crc32(new))==stale
   if not stale:print('RETIRED_DIGEST_NEGATIVE: valid replanned fixed write changed user digest; clean layout unchanged. Stale CLEAN payload checker would false-refuse.')
   base=bytearray(im.read_bytes());base[off+pos:off+pos+B]=patch;assert d.read_bytes()==base
  print('NATIVE_STALE_PLAN_PASS: old LCN silently changes reserved file, current LCN changes intended target; full streams, bitmap, every image byte checked on both clones. Not a mixed kernel gate.')
if __name__=='__main__':main()
