#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from pathlib import Path
import os,json,re,random,subprocess as sp,struct,tempfile,hashlib
import many
from many import D,v4
import check_v4 as c
B=c.B;sf=c.sf;t,nt,g=c.t,c.nt,c.g
def compile_(d,name,body):
 q=d/(name+'.c');q.write_text(body);out=d/name;sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Wno-misleading-indentation','-Werror',q,'-o',out],check=True);return out.read_bytes()
def run(*,setup=None,sizes=None,far=False,prebuilt=None,cert=False,cert_fallback=False):
 sizes=tuple(sizes) if sizes else (512*1024,)*6
 assert len(sizes)==6 and all(n>=512*1024 and n%65536==0 for n in sizes)
 def offset(e,i):return (sizes[i]-128*1024 if far and i<2 and e%2 else 0)+(4+(e%4)*2+i)*B
 k=Path(os.environ['RK_SWAP_MODULES']).resolve();route=[[0,1],[2,3],[4,5],[0,4],[1,3],[2,5],[1,4],[2,3]]
 with tempfile.TemporaryDirectory(prefix='rntfs-f-six-inodes-')as tmp:
  d=Path(tmp);src=d/'src'
  if prebuilt is None:(setup or many.setup)(src);ko=g.build(src,k)
  else:
   if setup is not None or not prebuilt.is_file()or prebuilt.is_symlink():raise ValueError('expected prebuilt ordinary fixture module')
   ko=prebuilt.read_bytes()
  renderer=(D.parent/'ownership-range/range_bench_init.c').read_text().split('int main(void)')[0]
  body=(D/'rolling.c').read_text().replace('GEN_FLAGS',sf.bas.base.FLAGS)
  if cert or cert_fallback:
   assert prebuilt is not None and body.count('cohort_ms=20 wal_pipeline=1')==1
   body=body.replace('cohort_ms=20 wal_pipeline=1','cohort_ms=20 wal_pipeline=1 fixed_owner_cert=1'+(' fixed_owner_budget=1' if cert_fallback else ''))
  if far:
   tag='off_t off=(4+(round%4)*2+k)*4096;';assert body.count(tag)==2;body=body.replace(tag,'off_t off=(4+(round%4)*2+k)*4096; if(k<2&&round%2){struct stat st;ck(!fstat(fd[k],&st),"high EOF");off+=st.st_size-131072;}')
  guest=compile_(d,'rotate-app',renderer+body)
  rd={m:c.init(d,k,guest,ko,m)for m in ('prepare','first','more')}
  val=[random.Random(seed).randbytes(c.N)for seed in (3102,8673,404)];sec=random.Random(93).randbytes(c.N);f=t.generate(d,True,val,sec);img=f['image']
  def add(n,x):
   tmp=d/n;tmp.write_bytes(x);nt.cli('ntfscp','-q',str(img),str(tmp),'/'+n)
   return int(re.search(r'Dumping Inode (\d+)',nt.cli('ntfsinfo','-F','/'+n,str(img)).decode())[1])
  if far:
   # The lab v4 private journal is required to BE contiguous; create it before
   # the larger ordinary files and check its actual native mapping, not a hint.
   journal=add('.rustntfs-journal',bytes(4120*B));raw0=img.read_bytes()
   assert len(nt.data(sf.counts(raw0,journal)[1])[3])==1
   for i in range(4):add('control-isolation'+str(i),b'regular resident bystander')
  files=[bytearray(random.Random(100+i).randbytes(sizes[i])) for i in range(6)]
  ids=[add(f'lane{i}.bin',b)for i,b in enumerate(files)]
  for i in range(4):add('padding'+str(i),b'small')
  if not far:journal=add('.rustntfs-journal',bytes(4120*B))
  bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
  g.runvm(k,img,rd['prepare']);expected=bytearray(img.read_bytes());target={};offctl,ctl,_,_=sf.counts(expected,journal);j=nt.data(ctl)[3];assert len(j)==1 and j[0][2]==4120;jstart=j[0][1]*B
  for lane,i in enumerate(ids):
   off,rec,_,_=sf.counts(expected,i);runs=nt.data(rec)[3];target[i]=runs;assert sum(r[2]for r in runs)*B==sizes[lane] and off//B!=offctl//B
  latest={};prev={}
  for mode,base in [('first',0),('more',8)]:
   log=g.runvm(k,img,rd[mode]);rows=[tuple(map(int,m))for m in re.findall(r'ROTATE_ACK round=(\d+) k=(\d+) ticks=(\d+)',log)]
   assert [(i,who)for i,who,_ in rows]==[(base+e,k)for e,pr in enumerate(route)for k in pr];pairs=re.search(r'MULTI_COHORT pairs=(\d+) solo=(\d+)',log);assert pairs and int(pairs[1])>=1
   if cert_fallback:assert 'FIXED_OWNER attempted=1 rc=-7 certified=0 scalar=6' in log
   elif cert:assert 'FIXED_OWNER attempted=1 rc=0 certified=6 scalar=0' in log
   for e,i,ticks in rows:
    ino=ids[i];latest[ino]=ticks;start=offset(e,i);files[i][start:start+4*B]=bytes((i*71+e*33+j*7)&255 for j in range(4*B))
    off,rec,at,prior=sf.counts(expected,ino);prev[ino]=(off,bytes(expected[off:off+1024]));struct.pack_into('<2Q',rec,at+8,ticks,ticks);expected[off:off+1024]=nt.rec_encode(rec,512)
   for i,ino in enumerate(ids):
    for vcn,lcn,n in target[ino]:expected[lcn*B:(lcn+n)*B]=files[i][vcn*B:(vcn+n)*B]
   actual=img.read_bytes();arena=nt.cli('ntfscat',str(img),'/.rustntfs-journal');expected[jstart:jstart+len(arena)]=arena;assert actual==expected
   ng=len({sf.counts(expected,ids[n])[0]//B for n in route[-1]});prior=c.wire(arena,actual,latest,ng,prev);assert nt.cli('ntfscat',str(img),'/$Bitmap')==bitmap
   for i in range(6):assert nt.cli('ntfscat',str(img),f'/lane{i}.bin')==files[i]
   sk=(D.parent/'ownership-swap/guest_native_init.c').read_text().replace('#include <errno.h>','#include <errno.h>\n#include <stdint.h>')
   sk=sk.replace('st.st_size==16777216&&','st.st_size>0&&').replace('for(int j=0;j<256;j++)','for(off_t j=0;j<st.st_size;j+=sizeof(a))')
   i=sk.index('  same("/mnt/stream.bin"');j=sk.index('  check(!umount(',i)
   lines=[]
   for n,ino in enumerate(ids):
    lines.append('  same("/mnt/lane%d.bin","/goal%d");{struct stat s;check(!stat("/mnt/lane%d.bin",&s)&&((uint64_t)s.st_mtim.tv_sec+11644473600ULL)*10000000ULL+s.st_mtim.tv_nsec/100==%dULL&&s.st_ctim.tv_sec==s.st_mtim.tv_sec&&s.st_ctim.tv_nsec==s.st_mtim.tv_nsec,"native content time");}'%(n,n,n,latest[ino]))
   ap=compile_(d,'stock-rot',sk[:i]+'\n'.join(lines)+'\n'+sk[j:]);es=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('init',0o100755,ap,0,0)]
   for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):es.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
   es += [('goal'+str(i),0o100444,bytes(v),0,0)for i,v in enumerate(files)];r=d/'stock.gz';r.write_bytes(t.newc(es));stock=g.runvm(k,img,r,readonly=True);assert 'SWAP_NTFS3_READONLY=PASS' in stock and img.read_bytes()==actual
   print('ROTATE_ORDINARY',json.dumps(dict(mode=mode,owners=ids,sizes=sizes,far=far,pair=[int(pairs[i])for i in [1,2]],ack=rows,latest_bank=prior,raw_image=len(actual),sha=[hashlib.sha256(v).hexdigest()for v in files],stock='PASS')),flush=True)
if __name__=='__main__':
 import argparse
 ap=argparse.ArgumentParser(description='Ordinary fresh regular-file NTFS images in QEMU only');ap.add_argument('--module',type=Path)
 opts=ap.add_mutually_exclusive_group();opts.add_argument('--cert',action='store_true');opts.add_argument('--cert-fallback',action='store_true');args=ap.parse_args();run(prebuilt=args.module,cert=args.cert,cert_fallback=args.cert_fallback)
