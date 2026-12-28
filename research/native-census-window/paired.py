#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from pathlib import Path
import tempfile,sys,os,re,subprocess as sp,random,json,shutil
import census
from many import v4
import importlib.util
_spec=importlib.util.spec_from_file_location("rotating_gate",census.D.parent/"mount-owner-clocks/positive.py");positive=importlib.util.module_from_spec(_spec);_spec.loader.exec_module(positive)
import check_v4 as c
D=census.D;B=c.B;sf=c.sf;t,nt,g=c.t,c.nt,c.g
def run(cert_module=None):
 k=Path(os.environ['RK_SWAP_MODULES']).resolve();nby=int(os.getenv('ROAD_NORMAL_BYSTANDERS','192'));order=[('scalar','window','ntfs3'),('window','ntfs3','scalar'),('ntfs3','scalar','window')]
 if cert_module is not None:
  cert_module=Path(cert_module)
  if not cert_module.is_file() or cert_module.is_symlink(): raise ValueError("expected prebuilt ordinary module")
  order=[tuple("cert" if name=="window" else name for name in row) for row in order]
 with tempfile.TemporaryDirectory(prefix='rntfs-f-census-time-')as tmp:
  d=Path(tmp);src=d/'src'
  if cert_module is None:census.setup(src);ko=g.build(src,k)
  else:ko=cert_module.read_bytes()
  renderer=(D.parent/'ownership-range/range_bench_init.c').read_text().split('int main(void)')[0];body=renderer+(D/'ordinary_bench.c').read_text().replace('GEN_FLAGS',sf.bas.base.FLAGS)
  if cert_module is not None:
   needle="mft_window=";assert body.count(needle)==2;body=body.replace(needle,"fixed_owner_cert=")
  app=positive.compile_(d,'bench',body)
  def init(mode):
   es=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,app,0,0)]
   if mode=='ntfs3':
    for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):es.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
   else:
    es.append(('rust_ntfs.ko',0o100400,ko,0,0))
    if mode in ('window','cert'):es.append(('wide',0o100444,b'1',0,0))
    if mode=='prepare':es.append(('prepare',0o100444,b'1',0,0))
   dst=d/(mode+'.gz');dst.write_bytes(t.newc(es));return dst
  rd={m:init(m)for m in ('prepare','scalar','cert' if cert_module is not None else 'window','ntfs3')}
  val=[random.Random(seed).randbytes(c.N)for seed in (3102,8673,404)];sec=random.Random(93).randbytes(c.N);f=t.generate(d,True,val,sec);img=f['image']
  def add(n,x):p=d/'lane-temp';p.write_bytes(x);nt.cli('ntfscp','-q',str(img),str(p),'/'+n)
  for i in range(nby):add('existing-%03d'%i,bytes([(i+41)&255])*183)
  files=[bytearray(random.Random(100+i).randbytes(512*1024))for i in range(6)]
  for i,v in enumerate(files):add('lane%d.bin'%i,v)
  for i in range(4):add('sep'+str(i),b'ordinary')
  add('.rustntfs-journal',bytes(4120*B));ids=[int(re.search(r'Dumping Inode (\d+)',nt.cli('ntfsinfo','-F','/lane%d.bin'%i,str(img)).decode())[1])for i in range(6)]
  bit=nt.cli('ntfscat',str(img),'/$Bitmap');g.runvm(k,img,rd['prepare']);raw=img.read_bytes();mt=nt.rec_decode(raw[nt.get(raw,48,'Q')*B:nt.get(raw,48,'Q')*B+1024],512);nrec=nt.get(mt,nt.data(mt)[0]+56,"Q")//1024;assert nrec>=nby+6
  baseline=[sf.counts(raw,o)[3]for o in ids]
  for e in range(12):start=(3+e)*B;files[e%6][start:start+4*B]=bytes((e*73+j*13+(j//B)*11)&255 for j in range(4*B))
  for trial,group in enumerate(order,1):
   for mode in group:
    cp=d/'case.img';shutil.copyfile(img,cp);out=g.runvm(k,cp,rd[mode]);one=re.search(r'CENSUS_TIME ([^\r\n]+)',out);assert one
    times={a:int(b)for a,b in re.findall(r'(\w+)=(\d+)',one[1])};calls=[tuple(map(int,m))for m in re.findall(r'CENSUS_CALL seq=(\d+) pwrite=(\d+) ack=(\d+)',out)];obs=[tuple(map(int,m))for m in re.findall(r'CENSUS_SI k=(\d+) ticks=(\d+)',out)];assert len(calls)==12 and len(obs)==6
    raw=cp.read_bytes();assert nt.cli('ntfscat',str(cp),'/$Bitmap')==bit
    for i,stamp in obs:
     now=sf.counts(raw,ids[i])[3];assert now[0]==baseline[i][0] and now[1:3]==(stamp,stamp) and stamp!=baseline[i][1]
     assert nt.cli('ntfscat',str(cp),'/lane%d.bin'%i)==files[i]
    audit=re.search(r'CENSUS_NORMAL calls=(\d+) ns=(\d+) windows=(\d+) pages=(\d+)',out)
    if cert_module is not None:
     audit=re.search(r'FIXED_OWNER attempted=(\d+) rc=(-?\d+) certified=(\d+) scalar=(\d+) proof_ns=(\d+)',out)
     if mode!='ntfs3':assert audit and tuple(map(int,audit.groups()[:4]))==((1,0,6,0) if mode=='cert' else (0,0,0,6)), str(audit)
    elif mode!='ntfs3':assert audit and int(audit[1])==6 and ((int(audit[3])>0)==(mode=='window'))
    print('MULTI_CENSUS_ROW',json.dumps(dict(trial=trial,mode=mode,total_ns=times['total'],cold_total_ns=times['cold'],rd=times['rd'],wr=times['wr'],fl=times['fl'],cold_rd=times['cold_rd'],native_records=nrec,bystanders=nby,calls=calls,si=obs,audit=(list(map(int,audit.groups()))if audit else None))),flush=True)
if __name__=='__main__':
 import argparse
 ap=argparse.ArgumentParser();ap.add_argument('--cert-module',type=Path);run(ap.parse_args().cert_module)
