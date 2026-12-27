#!/usr/bin/env python3
"""Normal duration/durability through decreasing wall clocks, two mounts and two stages per fsync."""
from pathlib import Path
import tempfile,hashlib,struct,os,re,fcntl,json,subprocess as sp
import time_gate as gate
g=gate;rg=g.rg;nt=g.sl.nt;B=4096
def main():
 k=Path(os.environ['RK_SWAP_MODULES']);v,res=rg.payload();res=res[:64*B]
 with tempfile.TemporaryDirectory(prefix='rntfs-private-si-ordered-')as tmp:
  t=Path(tmp);f=g.gen(t,False,v,res);img=f['image'];s=t/'module';g.instrument(s,f);ko=rg.base.build(s,k)
  b=(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0];source=t/'guest.c';exe=t/'guest';source.write_text(b+(g.D/'backwards.c').read_text());sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',source,'-o',exe],check=True)
  rd=rg.base.mkinit(t,[v[0]],ko,exe.read_bytes(),0,0,0)
  bitmap=nt.cli('ntfscat',str(img),'/$Bitmap');si=g.observe.raw_si(img,f['ids'][0]);before=img.read_bytes()
  with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
   fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,img,rd)
   assert 'CONTENT_TIME_SELECTED=PASS' in log
   stamps={int(r):(int(s)+11644473600)*10**7+int(n)//100 for r,s,n in re.findall(r'STAMP_CALL (\d+) (\d+) (\d+)',log)};assert list(stamps)==[1,2,3,4];assert list(stamps.values())==sorted(stamps.values(),reverse=True)
   after=img.read_bytes();ntstamp=g.observe.raw_si(img,f['ids'][0]);assert ntstamp==dict(si,mtime=stamps[4],ctime=stamps[4])
   tbuf=bytearray(v[0]);sbuf=bytearray(res);T=list(range(4096));Q=list(range(4096,4160))
   def page(r,j):return bytes((r*57+j*29+i*5)&255 for i in range(256))*16
   for edits in [[(22,2,0),(300,1,0)],[(300,3,0)],[(512+i,4,i) for i in range(64)],[(576+i,4,64+i) for i in range(64)]]:
    pages=[q for q,_,_ in edits];picked=[Q.index(a) if a in Q else None for a in pages];free=iter(i for i in range(64) if i not in picked);picked=[next(free) if e is None else e for e in picked]
    for (q,r,i),j in zip(edits,picked):
     sbuf[j*B:j*B+B]=tbuf[q*B:q*B+B];tbuf[q*B:q*B+B]=page(r,i);T[q],Q[j]=Q[j],T[q]
   for name,val in [('stream.bin',tbuf),('lab-reserved.bin',sbuf),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+name)==val
   off=f['ranges'][2];seen={}
   for bank in (0,1):
    p=off+(4+2*bank)*B;rec=after[p:p+B];assert rec==after[p+B:p+2*B] and rec[:8]==g.TAGS[0] and rg.typed.crc(rec[:-4])==struct.unpack_from('<I',rec,B-4)[0]
    epoch=struct.unpack_from('<Q',rec,48)[0];prior=struct.unpack_from('<QQ',rec,64+496);post=struct.unpack_from('<QQ',rec,576+496);seen[epoch]=[prior,post]
   assert seen=={3:[(3,stamps[3]),(4,stamps[4])],4:[(4,stamps[4]),(4,stamps[4])]},seen
   for bank,epoch,rank in [(0,4,4),(1,1,2)]:
    p=off+(8+2*bank)*B;rec=after[p:p+B];assert rec==after[p+B:p+2*B] and rec[:8]==g.TAGS[2];assert struct.unpack_from('<Q',rec,48)[0]==epoch and struct.unpack_from('<QQ',rec,576+496)==(rank,stamps[rank])
   src=(rg.HERE.parent/'ownership-swap'/'guest_native_init.c').read_text().replace('st.st_size==16777216&&st.st_size==ref.st_size','st.st_size==(!strcmp(native,"/mnt/stream.bin")?16777216:262144)&&st.st_size==ref.st_size').replace('int j=0;j<256;j++','off_t j=0;j<st.st_size/65536;j++')
   source.write_text(src);sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',source,'-o',exe],check=True)
   stockrd=rg.typed.native_init(t,k,exe.read_bytes(),[tbuf,sbuf]);rg.base.runvm(k,img,stockrd,readonly=True);assert img.read_bytes()==after
  print('CONTENT_TIME_BACKWARDS_PASS '+json.dumps(dict(calls=4,fsync=3,sessions=2,selection_rank=[2,3,4,4],timestamps_100ns=stamps,final_SI=ntstamp,native_target_sha256=hashlib.sha256(tbuf).hexdigest(),native_scratch_sha256=hashlib.sha256(sbuf).hexdigest(),native_bitmap_unchanged=True)),flush=True)
if __name__=='__main__':main()
