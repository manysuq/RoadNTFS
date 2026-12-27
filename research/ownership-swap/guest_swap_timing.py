#!/usr/bin/env python3
"""Paired actual guest pwrite+fsync timing of the qualified whole-file prototype.
No external image / block device / mount point accepted. Take the whole program's
stdout as your raw log; all benchmark images are temporary and source-only.
"""
import argparse,hashlib,os,random,re,shutil,statistics,subprocess as sp,tempfile
from pathlib import Path
import guest_swap_gate as g
def main():
 p=argparse.ArgumentParser();p.add_argument('--control',choices=('serial','plug'),default='serial');p.add_argument('--triples',action='store_true',help='rotate native, immutable pinned per-block original, and plugged candidate');p.add_argument('--pairs',type=int,default=6,choices=range(1,13));args=p.parse_args()
 assert __debug__ and os.geteuid()!=0
 k=Path(os.environ['RK_SWAP_MODULES']).resolve(); vals=[random.Random(seed).randbytes(g.N) for seed in (3102,8673,404)]
 reserved=random.Random(91).randbytes(g.N)
 with tempfile.TemporaryDirectory(prefix='rntfs-whole-paired-') as name:
  tmp=Path(name);d,header,groups,base,ranges,_=g.generate(tmp,True,vals,reserved)
  se=d.read_bytes();sha=hashlib.sha256(se).hexdigest();bitmap=g.nt.cli('ntfscat',str(d),'/$Bitmap')
  g.instrument(tmp/'src',header);ko=g.build(tmp/'src',k);exe=tmp/'pid1'
  if args.triples:
   # Same compiled header/fixture, VFS and Rust sources. Restore exactly
   # the reviewable, pinned original per-4KiB control in PRIVATE build B.
   rev='df22fc18dc3bc2810969f7c706661fb2960eee70' if args.control=='serial' else '0699b0eb98a58f311e37bc84756482f7af24b40e'
   old=sp.run(['git','-C',str(g.SRC),'show',rev+':research/ownership-swap/guest_swap_kernel.h'],check=True,stdout=sp.PIPE).stdout
   assert hashlib.sha256(old).hexdigest()==('4eb10ea87fe9e5978876f73e827c86cb5618bbcd2959897bc238c4e90d0987ce' if args.control=='serial' else '590df224d6db7a97fba7412ea989146f46f1eb7128a7d945125a0c2f527690df')
   g.instrument(tmp/'serial',header);(tmp/'serial'/'guest_swap_kernel.h').write_bytes(old)
   serial=g.build(tmp/'serial',k)
  else:serial=ko
  sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',g.HERE/'guest_swap_timing.c','-o',exe],check=True)
  def native(path):return sp.run(['zstd','-dc',k/'kernel'/path],check=True,stdout=sp.PIPE).stdout
  assets=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,serial,0,0),('rust_ntfs_bulk.ko',0o100400,ko,0,0),('ntfs3.ko',0o100400,native('fs/ntfs3/ntfs3.ko.zst'),0,0),('nls_utf8.ko',0o100400,native('fs/nls/nls_utf8.ko.zst'),0,0)]+[(f'value{i}',0o100400,z,0,0) for i,z in enumerate(vals[1:])]
  rds={}
  for mode in ('nsb' if args.triples else 'ns'):
   rds[mode]=tmp/f'{mode}.gz';rds[mode].write_bytes(g.newc(assets+[('mode',0o100400,mode.encode(),0,0)]))
  print('PAIR_SEED_SHA256',sha,flush=True);ratios=[]
  for i in range(args.pairs):
   pair={}
   for mode in (('nsb','sbn','bns','nbs','bsn','snb')[i%6] if args.triples else ('ns' if i%2==0 else 'sn')):
    img=tmp/f'{i}-{mode}.img';shutil.copyfile(d,img);assert hashlib.sha256(img.read_bytes()).hexdigest()==sha
    t=g.runvm(k,img,rds[mode]);ep=[tuple(map(int,m)) for m in re.findall(rf'PAIR_EPOCH mode={mode} index=(\d+) write_ns=(\d+) fsync_ns=(\d+) sectors=(\d+) requests=(\d+) flushes=(\d+)',t)]
    dm=re.findall(rf'PAIR_DRAIN mode={mode} drain_ns=(\d+) sectors=(\d+) requests=(\d+) flushes=(\d+)',t);assert [v[0] for v in ep]==[1,2] and len(dm)==1
    drain,sd,rd,fd=map(int,dm[0]);post=reserved if mode=='n' else vals[1]
    assert g.nt.cli('ntfscat',str(img),'/stream.bin')==vals[2] and g.nt.cli('ntfscat',str(img),'/lab-reserved.bin')==post and g.nt.cli('ntfscat',str(img),'/$Bitmap')==bitmap
    if mode!='n':g.exact_raw(img,se,groups,base,ranges,2,vals,bitmap)
    assert hashlib.sha256(d.read_bytes()).hexdigest()==sha
    a,b,w,req,fl=[[v[j] for v in ep] for j in (1,2,3,4,5)];pair[mode]=(a[0]+b[0],a[1]+b[1],sum(a)+sum(b)+drain)
    print(f'PAIR_ROW pair={i+1} mode={mode} write1={a[0]} fsync1={b[0]} write2={a[1]} fsync2={b[1]} drain={drain} sectors1={w[0]} sectors2={w[1]} sectors_drain={sd} req1={req[0]} req2={req[1]} req_drain={rd} flush1={fl[0]} flush2={fl[1]} flush_drain={fd} raw_postimages=PASS',flush=True)
    img.unlink()
   if args.triples:
    ratios.append([s/n for s,n in zip(pair['b'],pair['n'])]+[s/n for s,n in zip(pair['b'],pair['s'])])
   else:ratios.append([s/n for s,n in zip(pair['s'],pair['n'])])
  print('PAIR_MEDIAN (candidate/native: durable1,durable2,total; triples also candidate/serial: durable1,durable2,total)',*[round(statistics.median(col),5) for col in zip(*ratios)],flush=True)
if __name__=='__main__':main()
