#!/usr/bin/env python3
"""3x3 normal comparison across the explicitly distinct detection policies."""
from pathlib import Path
import tempfile,subprocess as sp,os,shutil,re,json,fcntl
import leaf_clean_rw as rw
lg=rw.lg;rg=rw.rg;nt=rg.nt;B=lg.B
def main():
 k=Path(os.environ['RK_SWAP_MODULES']).resolve();v,res=rg.payload();goal=bytearray(v[0]);scratch=bytearray(res)
 for e in range(16):
  for j,q in enumerate([17+e%4,3000+e%4]):
   sl=slice(q*B,(q+1)*B);scratch[sl]=goal[sl]
   goal[sl]=bytes((e*61+j*37+n*11)%256 for n in range(B))
 with tempfile.TemporaryDirectory(prefix='rntfs-private-clean-leaf-latin-') as name:
  t=Path(name);f=lg.generate(t,True,v,res);s=t/'module';rw.instrument(s,f);ko=rg.base.build(s,k)
  shell=(rg.HERE/'range_bench_init.c').read_text()
  shell=rw.R(shell,'module("/rust_ntfs.ko","typed_delay_ms=60000");','module("/rust_ntfs.ko",access("/demand",F_OK)?"typed_delay_ms=60000":"typed_delay_ms=60000 leaf_demand_rw=1");')
  shell=rw.R(shell,' ck(!mount("/dev/vda"',' struct io boot=used();uint64_t begin=ns();\n ck(!mount("/dev/vda"')
  shell=rw.R(shell,'total_flushes=%llu\\n",','total_flushes=%llu mount_open_ns=%llu mount_open_rd=%llu mount_open_fl=%llu mount_to_drain_ns=%llu\\n",')
  shell=rw.R(shell,'z.wr-p.wr,z.fl-p.fl);','z.wr-p.wr,z.fl-p.fl,(unsigned long long)(start-begin),p.rd-boot.rd,p.fl-boot.fl,(unsigned long long)(end-begin));')
  c=t/'pid1.c';exe=t/'pid1';c.write_text(shell)
  sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',c,'-o',exe],check=True)
  def init(d):
   p=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0)]
   if d=='ntfs3':
    for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):
     p.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
   else:
    p.append(('rust_ntfs.ko',0o100400,ko,0,0))
    if d=='on_touch':p.append(('demand',0o100400,b'1',0,0))
   out=t/(d+'.gz');out.write_bytes(rg.typed.newc(p));return out
  names=('strict','on_touch','ntfs3');rds={d:init(d)for d in names};out=[]
  bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap')
  with open(os.environ['LEAF_TIMING_LOCK'],'a') as lock:
   fcntl.flock(lock,fcntl.LOCK_EX)
   for i in range(3):
    for d in names[i:]+names[:i]:
     img=t/'case.img';shutil.copyfile(f['image'],img);log=rg.base.runvm(k,img,rds[d])
     m=re.search(r'RANGE_BENCH driver=(\w+) ([^\r\n]+)',log);assert m and m[1]==('ntfs3'if d=='ntfs3'else'road')
     kv={k:int(n)for k,n in re.findall(r'(\w+)=(\d+)',m[2])}
     assert kv['epochs']==16 and kv['pwrites']==32 and kv['user_bytes']==16*2*B
     if d=='strict':assert kv['mount_open_rd']>=32768
     if d=='on_touch':assert 480<kv['mount_open_rd']<2048
     for p,b in [('stream.bin',goal),('lab-reserved.bin',res if d=='ntfs3'else scratch),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+p)==b
     out.append(dict(driver=d,trial=i+1,**kv));img.unlink()
  ratios={k:{den:[next(r[k]for r in out if r['driver']=='on_touch'and r['trial']==i)/next(r[k]for r in out if r['driver']==den and r['trial']==i)for i in(1,2,3)]for den in('strict','ntfs3')}for k in('mount_open_ns','total_ns','mount_to_drain_ns')}
  print('RESULT '+json.dumps(dict(scope='3x3 Latin TCG; exact two files/key bitmap; CLEAN on-touch is a distinct policy, never claims equivalent full mount-time validation',cases=out,on_touch_ratios=ratios)),flush=True)
if __name__=='__main__':main()
