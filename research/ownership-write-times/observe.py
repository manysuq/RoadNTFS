#!/usr/bin/env python3
"""Compare usual user-visible times to native SI after two controlled writes."""
from pathlib import Path
import tempfile,subprocess as sp,os,struct,fcntl,re,sys,json,shutil
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'ownership-wide'))
import wide_gate as w
sl=w.sl;rg=sl.rg;nt=sl.nt;B=4096
def raw_si(image,mft_id):
 with image.open('rb') as f:
  f.seek(48);loc=struct.unpack('<Q',f.read(8))[0]*B;f.seek(loc);mft=nt.data(nt.rec_decode(f.read(1024),512))[3]
  f.seek(nt.mapstart(mft,mft_id*1024,1024,B));rec=nt.rec_decode(f.read(1024),512)
 a=[(p,n)for kind,p,n in nt.attrs(rec) if kind==0x10];assert len(a)==1
 p,n=a[0];assert rec[p+8]==0 and nt.get(rec,p+16,'I')>=32;off=p+nt.get(rec,p+20,'H')
 return dict(zip(('birth','mtime','ctime','atime'),struct.unpack_from('<4Q',rec,off)))
def ns(t):a,b=t.split(':');return int(a)*10**9+int(b)
def run(prepare=sl.gen,install=w.instrument,source=None,expect_both=False):
 v,res=rg.payload();res=res[:64*B];k=Path(os.environ['RK_SWAP_MODULES']).resolve();data=bytearray(v[0])
 for e in range(2):s=(32+e*2)*B;data[s:s+2*B]=bytes((e*31+j*19)&255 for j in range(2*B))
 with tempfile.TemporaryDirectory(prefix='rntfs-private-si-observe-')as tmp:
  t=Path(tmp);f=prepare(t,True,v,res);s=t/'module';install(s,f);ko=rg.base.build(s,k)
  pre=raw_si(f['image'],f['ids'][0]);c=t/'time.c';x=t/'init';c.write_text((rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+((D/'times.c').read_text() if source is None else source));sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',c,'-o',x],check=True)
  rd=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,x.read_bytes(),0,0)]
  for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):rd.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
  results={}
  with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
   fcntl.flock(lk,fcntl.LOCK_EX)
   for driver in ['road','stock']:
    case=t/'case.img';shutil.copyfile(f['image'],case);init=t/'current.gz';init.write_bytes(rg.typed.newc(rd+([('rust_ntfs.ko',0o100400,ko,0,0),('use-road',0o100444,b'1',0,0)] if driver=='road' else [])))
    log=rg.base.runvm(k,case,init);observed={}
    for d,stage,sz,mt,ct,wall in re.findall(r'ORDINARY_FILE_TIMES driver=(\w+) stage=(\w+) size=(\d+) mtime=([\d:]+) ctime=([\d:]+) wall=([\d:]+)',log):
     assert d==driver and int(sz)==len(data) and stage not in observed;observed[stage]=dict(mtime=ns(mt),ctime=ns(ct),wall=ns(wall))
    assert list(observed)==['before','after_pwrite1','after_fsync1','after_pwrite2','after_fsync2','stock_reopen']
    post=raw_si(case,f['ids'][0]);offset=11644473600*10**9
    for field in ('mtime','ctime'):
     assert observed['before'][field]==pre[field]*100-offset
     assert observed['stock_reopen'][field]==post[field]*100-offset
    if expect_both:
     assert pre['birth']==post['birth'] and pre['atime']==post['atime']
     for key in ('mtime','ctime'):
      one=observed['after_pwrite1'][key];two=observed['after_pwrite2'][key]
      assert 1900000000*10**9<=one<1900000001*10**9
      assert 1900000600*10**9<=two<1900000601*10**9
      assert observed['before'][key]!=one!=two
      assert observed['after_fsync1'][key]==one and observed['after_fsync2'][key]==observed['stock_reopen'][key]==two
    assert nt.cli('ntfscat',str(case),'/stream.bin')==data
    results[d]=dict(observations=observed,si_before=pre,si_after=post,changed={name:pre[name]!=post[name]for name in ['mtime','ctime']})
  print('TIMESTAMP_OBSERVATION '+json.dumps(results),flush=True)
if __name__=='__main__':run()
