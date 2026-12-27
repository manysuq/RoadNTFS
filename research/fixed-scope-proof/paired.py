#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""One module toggles independent vs shared call-local proof. Positive 64x16KiB experiment."""
from pathlib import Path
import sys,tempfile,subprocess as sp,os,random,shutil,re,json,statistics,importlib.util
import scope
p=scope.p;u=p.u;t=u.t;g=u.g;r=u.r;B=u.B;N=u.N
spec=importlib.util.spec_from_file_location('pipeline_timing',scope.D.parent/'fixed-checkpoint-pipeline/paired.py');timing=importlib.util.module_from_spec(spec);spec.loader.exec_module(timing)
def run():
 assert __debug__ and os.geteuid()!=0;k=Path(os.environ['RK_SWAP_MODULES']).resolve();v=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)];reserve=random.Random(93).randbytes(N)
 with tempfile.TemporaryDirectory(prefix='rntfs-f-proof-') as name:
  d=Path(name);timing.app(d);q=d/'app.c';s=q.read_text();must='fixed?"typed_delay_ms=60000 unified_fixed=1":"typed_delay_ms=60000"';assert s.count(must)==1
  s=s.replace(must,'access("/separate",F_OK)==0?"typed_delay_ms=60000 p2_shared_proof=0":"typed_delay_ms=60000 p2_shared_proof=1"');q.write_text(s);app=d/'pid1';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',q,'-o',app],check=True)
  f=t.generate(d,True,v,reserve);seed=f['image'];t.write_at(seed,f['ranges'][2],p.genesis(f)*2);bitmap=r.nt.cli('ntfscat',str(seed),'/$Bitmap');scope.setup(d/'src',f);ko=g.build(d/'src',k)
  goal=bytearray(v[0]);
  for e in range(64):
   x=(61+e*4)*B;goal[x:x+4*B]=bytes((e*61+j*11+(j//B)*17)&255 for j in range(4*B))
  def rd(which):
   a=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,app.read_bytes(),0,0)]
   if which=='ntfs3':
    for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):a.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
   else:
    a.extend([('rust_ntfs.ko',0o100400,ko,0,0),('fixed',0o100400,b'1',0,0)])
    if which=='separate':a.append(('separate',0o100400,b'1',0,0))
   dst=d/(which+'.gz');dst.write_bytes(t.newc(a));return dst
  roots={key:rd(key) for key in ('separate','shared','ntfs3')};out=[]
  for n,order in enumerate([('separate','shared','ntfs3'),('shared','ntfs3','separate'),('ntfs3','separate','shared')],1):
   for wh in order:
    img=d/'case.img';shutil.copyfile(seed,img);log=g.runvm(k,img,roots[wh]);m=re.search(r'UNIFIED_FAIR driver=(\w+) ([^\r\n]+)',log);assert m and m[1]==('ntfs3' if wh=='ntfs3' else 'F')
    nums={x:int(y) for x,y in re.findall(r'(\w+)=(\d+)',m[2])};assert nums['epochs']==nums['pwrites']==64 and nums['user_bytes']==1<<20
    assert r.nt.cli('ntfscat',str(img),'/stream.bin')==goal and r.nt.cli('ntfscat',str(img),'/lab-reserved.bin')==reserve and r.nt.cli('ntfscat',str(img),'/$Bitmap')==bitmap
    z=re.search(r'FP_LAT ns=([0-9,]+)',log);assert z;lat=list(map(int,z[1].split(',')));assert len(lat)==64 and min(lat)>0
    rec=dict(trial=n,driver=wh,first_ns=lat[0],median_ns=int(statistics.median(lat)),p95_ns=sorted(lat)[60],epochs_ns=lat,**nums);print('SCOPE_ROW',json.dumps(rec),flush=True);out.append(rec);img.unlink()
  for wh in ('separate','ntfs3'):
   ratios=[next(z['total_ns'] for z in out if z['trial']==n and z['driver']=='shared')/next(z['total_ns'] for z in out if z['trial']==n and z['driver']==wh) for n in (1,2,3)];print('SCOPE_MEDIAN_VS',wh,statistics.median(ratios),ratios,flush=True)
if __name__=='__main__':run()
