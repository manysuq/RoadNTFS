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
def run():
 k=Path(os.environ['RK_SWAP_MODULES']).resolve();route=[[0,1],[2,3],[4,5],[0,4],[1,3],[2,5],[1,4],[2,3]]
 with tempfile.TemporaryDirectory(prefix='rntfs-f-six-inodes-')as tmp:
  d=Path(tmp);src=d/'src';many.setup(src);ko=g.build(src,k)
  renderer=(D.parent/'ownership-range/range_bench_init.c').read_text().split('int main(void)')[0]
  guest=compile_(d,'rotate-app',renderer+(D/'rolling.c').read_text().replace('GEN_FLAGS',sf.bas.base.FLAGS))
  rd={m:c.init(d,k,guest,ko,m)for m in ('prepare','first','more')}
  val=[random.Random(seed).randbytes(c.N)for seed in (3102,8673,404)];sec=random.Random(93).randbytes(c.N);f=t.generate(d,True,val,sec);img=f['image']
  def add(n,x):
   tmp=d/n;tmp.write_bytes(x);nt.cli('ntfscp','-q',str(img),str(tmp),'/'+n)
   return int(re.search(r'Dumping Inode (\d+)',nt.cli('ntfsinfo','-F','/'+n,str(img)).decode())[1])
  files=[bytearray(random.Random(100+i).randbytes(512*1024)) for i in range(6)]
  ids=[add(f'lane{i}.bin',b)for i,b in enumerate(files)]
  for i in range(4):add('padding'+str(i),b'small')
  journal=add('.rustntfs-journal',bytes(4120*B));bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
  g.runvm(k,img,rd['prepare']);expected=bytearray(img.read_bytes());target={};offctl,ctl,_,_=sf.counts(expected,journal);j=nt.data(ctl)[3];assert len(j)==1 and j[0][2]==4120;jstart=j[0][1]*B
  for i in ids:
   off,rec,_,_=sf.counts(expected,i);runs=nt.data(rec)[3];target[i]=runs;assert sum(r[2]for r in runs)*B==512*1024 and off//B!=offctl//B
  latest={};prev={}
  for mode,base in [('first',0),('more',8)]:
   log=g.runvm(k,img,rd[mode]);rows=[tuple(map(int,m))for m in re.findall(r'ROTATE_ACK round=(\d+) k=(\d+) ticks=(\d+)',log)]
   assert [(i,who)for i,who,_ in rows]==[(base+e,k)for e,pr in enumerate(route)for k in pr];pairs=re.search(r'MULTI_COHORT pairs=(\d+) solo=(\d+)',log);assert pairs and int(pairs[1])>=1
   for e,i,ticks in rows:
    ino=ids[i];latest[ino]=ticks;start=(4+(e%4)*2+i)*B;files[i][start:start+4*B]=bytes((i*71+e*33+j*7)&255 for j in range(4*B))
    off,rec,at,prior=sf.counts(expected,ino);prev[ino]=(off,bytes(expected[off:off+1024]));struct.pack_into('<2Q',rec,at+8,ticks,ticks);expected[off:off+1024]=nt.rec_encode(rec,512)
   for i,ino in enumerate(ids):
    for vcn,lcn,n in target[ino]:expected[lcn*B:(lcn+n)*B]=files[i][vcn*B:(vcn+n)*B]
   actual=img.read_bytes();arena=nt.cli('ntfscat',str(img),'/.rustntfs-journal');expected[jstart:jstart+len(arena)]=arena;assert actual==expected
   prior=c.wire(arena,actual,latest,2,prev);assert nt.cli('ntfscat',str(img),'/$Bitmap')==bitmap
   for i in range(6):assert nt.cli('ntfscat',str(img),f'/lane{i}.bin')==files[i]
   sk=(D.parent/'ownership-swap/guest_native_init.c').read_text().replace('#include <errno.h>','#include <errno.h>\n#include <stdint.h>')
   sk=sk.replace('st.st_size==16777216','st.st_size==524288').replace('j<256;j++','j<8;j++')
   i=sk.index('  same("/mnt/stream.bin"');j=sk.index('  check(!umount(',i)
   lines=[]
   for n,ino in enumerate(ids):
    lines.append('  same("/mnt/lane%d.bin","/goal%d");{struct stat s;check(!stat("/mnt/lane%d.bin",&s)&&((uint64_t)s.st_mtim.tv_sec+11644473600ULL)*10000000ULL+s.st_mtim.tv_nsec/100==%dULL&&s.st_ctim.tv_sec==s.st_mtim.tv_sec&&s.st_ctim.tv_nsec==s.st_mtim.tv_nsec,"native content time");}'%(n,n,n,latest[ino]))
   ap=compile_(d,'stock-rot',sk[:i]+'\n'.join(lines)+'\n'+sk[j:]);es=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('init',0o100755,ap,0,0)]
   for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):es.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
   es += [('goal'+str(i),0o100444,bytes(v),0,0)for i,v in enumerate(files)];r=d/'stock.gz';r.write_bytes(t.newc(es));stock=g.runvm(k,img,r,readonly=True);assert 'SWAP_NTFS3_READONLY=PASS' in stock and img.read_bytes()==actual
   print('ROTATE_ORDINARY',json.dumps(dict(mode=mode,owners=ids,pair=[int(pairs[i])for i in [1,2]],ack=rows,latest_bank=prior,raw_image=len(actual),sha=[hashlib.sha256(v).hexdigest()for v in files],stock='PASS')),flush=True)
if __name__=='__main__':run()
