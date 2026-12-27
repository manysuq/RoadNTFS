#!/usr/bin/env python3
"""Matched 16MiB workload from independent fresh, otherwise identical native volumes."""
from pathlib import Path
import tempfile,hashlib,struct,os,re,fcntl,json,subprocess as sp,statistics
import runtime_time as stamped
import runtime_geometry as plain
from geometry_positive import stock_init,cc
from origin_fixture import flatten,compact
fw=plain.fw;rg=fw.rg;nt=fw.nt;B=4096
def ticks(st):return (st[0]+11644473600)*10**7+st[1]//100
def native_records(raw,ids):
 mft=nt.get(raw,48,'Q')*B;ml=nt.data(nt.rec_decode(raw[mft:mft+1024],512))[3]
 out=[]
 for id in ids[:2]:
  o=nt.mapstart(ml,id*1024,1024,B);rec=nt.rec_decode(raw[o:o+1024],512)
  ap,= [p for kind,p,l in nt.attrs(rec)if kind==16];si=ap+nt.get(rec,ap+20,'H')
  out.append((nt.data(rec)[3],struct.unpack_from('<QQQQ',rec,si)))
 return out
def normal_goal(original,spare,origins):
 t=bytearray(original);q=bytearray(spare);n=len(t)//B;k=len(q)//B;T=list(range(n));Q=list(range(n,n+k))
 for g in range(16):
  width=len(q);p=g*k;index=p*B
  q[:]=t[index:index+width]
  for e in range(g*8,g*8+8):
   for j in range(32):
    v=e*32+j;t[v*B:v*B+B]=bytes((e*61+j*37+i*11)&255 for i in range(256))*16
  T[p:p+k],Q[:]=Q[:],T[p:p+k]
 lcn=flatten(origins[0])+flatten(origins[1]);return bytes(t),bytes(q),[compact([lcn[c]for c in t]) for t in (T,Q)]
def arm(t,base,initial,pkg):
 raw=bytearray(initial);off=base['ranges'][2];n=len(fw.e.profile(base));p=bytearray(raw[off+16*B:off+16*B+n]);p[:8]=b'RTSWGEN1'if pkg is stamped else b'RNGGEN02'
 struct.pack_into('<I',p,len(p)-4,rg.typed.crc(p[:-4]));raw[off+16*B:off+16*B+n]=p
 for kind,j in [(1,0),(0,4),(2,8)]:raw[off+j*B:off+(j+2)*B]=pkg.wire(base['cookie'],kind,0,0)*2
 return bytes(raw),hashlib.sha256(p).digest()
def run(extent=False):
 v,res=rg.payload();res=res[:256*B];k=Path(os.environ['RK_SWAP_MODULES']);cases=[]
 order=['small','extent','stock'] if extent else ['plain','stamped','stock']
 with tempfile.TemporaryDirectory(prefix='rntfs-private-si-wide-latin-')as tmp:
  z=Path(tmp);t=z/'media';t.mkdir();f=plain.prep(t,True,v,res,1);a=f['image'].read_bytes();bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap')
  seeds={d:arm(t,f,a,stamped if extent or d=='stamped'else plain) for d in order};off=f['ranges'][2]
  assert all(seeds[d][0][:off]==a[:off]and seeds[d][0][off+22*B:]==a[off+22*B:] for d in order)
  old=native_records(a,f['ids']);target,scratch,maps=normal_goal(v[0],res,f['origins'])
  body=(fw.D/'stamped_stream.c').read_text()
  if extent:
   body=fw.R(body,'else module("/rust_ntfs.ko","typed_delay_ms=60000");','else module("/rust_ntfs.ko",access("/small",F_OK)==0?"typed_delay_ms=60000 extent_submit=0":"typed_delay_ms=60000 extent_submit=1");')
   body=fw.R(body,'char *str=msgs;', '''char *entry=strstr(msgs,"EXTENT_IO_ORDINARY batches=");if(entry){
    unsigned long long batches,blocks,bios,prep,copy,device;
    ck(sscanf(entry,"EXTENT_IO_ORDINARY batches=%llu blocks=%llu bios=%llu prepare_ns=%llu copy_ns=%llu device_ns=%llu",&batches,&blocks,&bios,&prep,&copy,&device)==6,"io stages");
    printf("EW_SRC batches=%llu blocks=%llu bios=%llu prepare_ns=%llu copy_ns=%llu device_ns=%llu\\n",batches,blocks,bios,prep,copy,device);}
    char *str=msgs;''')
  guest=cc(z,'stream',(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+body);native=stock_init(z);rds={}
  shared_ko=None
  if extent:
   import extent_io
   src=z/'common-module';extent_io.build(src);shared_ko=rg.base.build(src,k)
  for d,pkg in zip(order,(plain,stamped,None)):
   e=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,guest,0,0)]
   if pkg:
    if shared_ko:ko=shared_ko
    else:src=z/d;pkg.build(src);ko=rg.base.build(src,k)
    if d=='small':e.append(('small',0o100400,b'1',0,0))
    e += [('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,seeds[d][1],0,0)]
   else:
    for fmod in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):e.append((Path(fmod).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/fmod]),0,0))
   rd=z/(d+'.gz');rd.write_bytes(rg.typed.newc(e));rds[d]=rd
  with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
   fcntl.flock(lk,fcntl.LOCK_EX)
   for trial in range(3):
    for d in order[trial:]+order[:trial]:
     case=z/'fresh-case.img';case.write_bytes(seeds[d][0]);log=rg.base.runvm(k,case,rds[d])
     obs=re.search(r'STREAM_RESULT ([^\r\n]+)',log);assert obs;zv={k:int(v)for k,v in re.findall(r'(\w+)=(\d+)',obs[1])}
     wb=list(map(int,re.findall(r'(?m)^WB (\d+)',log)));pws=[int(v)for n,v in re.findall(r'(?m)^PW (\d+) (\d+)',log)];fs=[int(v)for n,v in re.findall(r'(?m)^FS (\d+) (\d+)',log)];assert len(pws)==128 and len(fs)==16 and wb==([] if d=='stock' else [256]*16)
     live=re.search(r'LIVE_SI (\d+) (\d+) (\d+) (\d+)',log);assert live;ls=list(map(int,live.groups()));lt=(ticks(ls[:2]),ticks(ls[2:]))
     raw=case.read_bytes();now=native_records(raw,f['ids']);assert now[0][1][0]==old[0][1][0] and now[0][1][3]==old[0][1][3] and now[1][1]==old[1][1]
     assert now[0][1][1:3]==lt and (lt==old[0][1][1:3])==(d=='plain')
     assert [r[0]for r in now]==([r[0]for r in old] if d=='stock'else maps)
     for name,data in [('stream.bin',target),('lab-reserved.bin',res if d=='stock'else scratch),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(case),'/'+name)==data
     if trial==2 and d!='stock':
      rd=rg.typed.native_init(z,k,native,[target,scratch]);rg.base.runvm(k,case,rd,readonly=True);assert case.read_bytes()==raw
     ew=None
     if d=='extent':
      stats=re.search(r'EW_SRC ([^\r\n]+)',log);assert stats
      ew={k:int(v)for k,v in re.findall(r'(\w+)=(\d+)',stats[1])};assert ew['batches']==16 and ew['blocks']==4096 and 16<=ew['bios']<128
     cases.append(dict(submission=ew,trial=trial+1,mode=d,**zv,fsync_ns=fs,pwrite_ns=pws,decision_pages=wb,si_native_100ns=lt))
     print('STAMPED_STREAM_CASE '+json.dumps({k:v for k,v in cases[-1].items()if k not in ('fsync_ns','pwrite_ns','decision_pages')}),flush=True)
     case.unlink()
 print(('EXTENT_STREAM_LATIN ' if extent else 'STAMPED_STREAM_LATIN ')+json.dumps(dict(cases=cases,target_sha256=hashlib.sha256(target).hexdigest(),native_original=f['origins'],timed='128 × 128 KiB O_RDWR, fsync per 1 MiB, close+unmount included; fresh disposable images, pre-existing native fragmented owners; strict admission separate, no interruption tests.')),flush=True)
if __name__=='__main__':run()
