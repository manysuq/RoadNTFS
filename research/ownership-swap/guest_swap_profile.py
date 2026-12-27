#!/usr/bin/env python3
"""Fresh two-overwrite experimental guest profile, separate from timings.
Collect nested function durations as recorded by Linux tracefs, if available.
Do not add them, treat them as exact untraced latencies, or accept a real device.
"""
from pathlib import Path
import tempfile,random,subprocess as sp,shutil,os,hashlib
import guest_swap_gate as g
def main():
 assert __debug__ and os.geteuid()!=0
 k=Path(os.environ['RK_SWAP_MODULES']).resolve();v=[random.Random(seed).randbytes(g.N) for seed in (3102,8673,404)];reserved=random.Random(91).randbytes(g.N)
 with tempfile.TemporaryDirectory(prefix='rntfs-plug-profile-') as name:
  t=Path(name);image,head,groups,b,r,cookie=g.generate(t,True,v,reserved);seed=image.read_bytes();bmp=g.nt.cli('ntfscat',str(image),'/$Bitmap')
  g.instrument(t/'src',head);ko=g.build(t/'src',k)
  src=(g.HERE/'guest_swap_timing.c').read_text()
  for a,h in [('int main(void){','#include "guest_swap_profile.h"\nint main(void){'),('for(int i=0;i<2;i++){struct counters sa=stats();','prof_on();for(int i=0;i<2;i++){struct counters sa=stats();'),('/* Do not read target / fsync again','prof_off();/* Do not read target / fsync again')]:
   assert src.count(a)==1;src=src.replace(a,h)
  (t/'pid1.c').write_text(src);exe=t/'pid1';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-I',str(g.HERE),t/'pid1.c','-o',exe],check=True)
  rd=t/'init.gz';rd.write_bytes(g.newc([('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs_bulk.ko',0o100400,ko,0,0),('mode',0o100400,b'b',0,0)]+[(f'value{i}',0o100400,z,0,0) for i,z in enumerate(v[1:])]))
  img=t/'profile.img';shutil.copyfile(image,img);log=g.runvm(k,img,rd)
  stats=[x for x in log.splitlines() if x.startswith('SWAP_TRACE_CPU')]
  assert len(stats)>=3 and 'rntfs_write_disk' in ''.join(stats)
  g.exact_raw(img,seed,groups,b,r,2,v,bmp);assert image.read_bytes()==seed
  print('TRACE_BEGIN');print('\n'.join(stats));print('TRACE_END verified independently, buckets nested; not comparable as timings')
if __name__=='__main__':main()
