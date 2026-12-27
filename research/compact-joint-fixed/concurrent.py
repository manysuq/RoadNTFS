#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Two ordinary application threads, disjoint simultaneous operations, same NTFS inode and authority."""
from pathlib import Path
import tempfile,subprocess as sp,os,struct,re,hashlib
import normal as h
j=h.j;rg=j.rg;nt=rg.nt;B=j.B;K=64;N=4096
SP=[17,3000,17,2999,3000,3010,4090,3010,2999,71,17,4001]
# F repeatedly updates a page selected by an earlier S, but not the page
# exchanged simultaneously in its own round. Either linearization is legal.
FP=[3000,17,3000,17,2999,3000,3010,4090,3010,2999,71,17]
assert len(SP)==len(FP)==12 and all(a!=b for a,b in zip(SP,FP))
def body():return r'''
#include <pthread.h>
static pthread_barrier_t phase;static int fds[2];static const unsigned vp[2][12]={{__S_PAGES__},{__F_PAGES__}};
static unsigned char val(unsigned e,unsigned lane,size_t off){return(unsigned char)((e+1)*31+lane*97+(off/B)*13+(off%B)*7);}
static void *lane(void *arg){unsigned w=(unsigned)(uintptr_t)arg;unsigned char buf[B];int fd=fds[w];
 for(unsigned e=0;e<12;e++){
  size_t at=vp[w][e]*B+(w?97+e:0),len=w?111+e:B;for(size_t k=0;k<len;k++)buf[k]=val(e,w,at+k);
  pthread_barrier_wait(&phase);ck(pwrite(fd,buf,len,at)==(ssize_t)len,"two lane pwrite");ck(!fsync(fd),"two lane fsync");pthread_barrier_wait(&phase);pthread_barrier_wait(&phase);
 }return NULL;
}
int main(void){
 if(getpid()!=1)return 125;setbuf(stdout,NULL);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 module("/rust_ntfs.ko","typed_delay_ms=60000");const size_t n=16u<<20;unsigned char *expected=malloc(n),*got=malloc(n);ck(expected&&got,"scratch");
 int in=open("/expected-0",O_RDONLY);ck(in>=0&&read(in,expected,n)==(ssize_t)n,"seed");close(in);
 for(unsigned m=0;m<2;m++){
  struct io before=used();ck(!mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,"experimental_overwrite"),"joint mount");
  int rr=open("/mnt/stream.bin",O_RDONLY);ck(rr>=0&&pread(rr,got,n,0)==(ssize_t)n&&!memcmp(expected,got,n),"full cold read");
  if(!m){pthread_t threads[2];ck(!pthread_barrier_init(&phase,NULL,3),"phase");
   for(unsigned w=0;w<2;w++){fds[w]=open("/mnt/stream.bin",O_RDWR|(w?O_DSYNC:0));ck(fds[w]>=0,"lane open");ck(!pthread_create(&threads[w],NULL,lane,(void *)(uintptr_t)w),"thread");}
   for(unsigned e=0;e<12;e++){
    pthread_barrier_wait(&phase);pthread_barrier_wait(&phase);
    for(unsigned w=0;w<2;w++){size_t pg=vp[w][e]*B,at=pg+(w?97+e:0),len=w?111+e:B;for(size_t k=0;k<len;k++)expected[at+k]=val(e,w,at+k);
     ck(!posix_fadvise(rr,pg,B,POSIX_FADV_DONTNEED),"range refault");ck(pread(rr,got,B,pg)==B&&!memcmp(expected+pg,got,B),"both whole pages including partial edges");}
    pthread_barrier_wait(&phase);
   }
   for(unsigned w=0;w<2;w++){ck(!pthread_join(threads[w],NULL),"join");ck(!close(fds[w]),"writer close");}pthread_barrier_destroy(&phase);
   ck(!posix_fadvise(rr,0,0,POSIX_FADV_DONTNEED),"whole cache refault");ck(pread(rr,got,n,0)==(ssize_t)n&&!memcmp(expected,got,n),"full joint result");
  }
  ck(!close(rr)&&!umount("/mnt"),"drain");if(m)ck(before.wr==used().wr,"clean cold mount wrote");
 }puts("JOINT_CONCURRENT_USER_PASS");stop(1);return 0;
}
'''.replace('__S_PAGES__',','.join(map(str,SP))).replace('__F_PAGES__',','.join(map(str,FP)))
def run():
 assert __debug__ and os.geteuid()!=0
 v,res=rg.payload();res=res[:K*B];kern=Path(os.environ['RK_SWAP_MODULES']).resolve()
 with tempfile.TemporaryDirectory(prefix='rntfs-private-two-lane-') as name:
  t=Path(name);src=t/'app.c';app=t/'app';st=t/'stock.c';native=t/'stock';s=(rg.HERE/'range_bench_init.c').read_text();src.write_text(s[:s.index('int main(void)')]+body());st.write_text((rg.HERE.parent/'ownership-swap/guest_native_init.c').read_text().replace('st.st_size==16777216&&st.st_size==ref.st_size','st.st_size==(!strcmp(native,"/mnt/stream.bin")?16777216:262144)&&st.st_size==ref.st_size').replace('for(int j=0;j<256;j++)','for(off_t j=0;j<st.st_size;j+=sizeof(a))'))
  for p,ex in [(src,app),(st,native)]:sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function','-Wno-misleading-indentation',p,'-o',ex],check=True)
  f=j.generate(t,True,v,res);img=f['image'];seed=img.read_bytes();c=f['ranges'][2];bitmap=nt.cli('ntfscat',str(img),'/$Bitmap');mft=nt.data(nt.rec_decode(seed[nt.get(seed,48,'Q')*B:nt.get(seed,48,'Q')*B+1024],512))[3];pos=[nt.mapstart(mft,i*1024,1024,B) for i in f['ids'][:2]]
  j.setup(t/'src',f);ko=rg.base.build(t/'src',kern);rd=rg.base.mkinit(t,[v[0]],ko,app.read_bytes(),0,0,0);log=rg.base.runvm(kern,img,rd)
  assert 'JOINT_CONCURRENT_USER_PASS' in log and 'WARNING:' not in log and 'TYPED_UNCLEAN_SHUTDOWN' not in log
  events=sorted([(int(e),'S') for e in re.findall(r'TYPED_BUFFERED_ACTIVE attempt=\d+ epoch=(\d+)',log)]+[(int(e),'F') for e in re.findall(r'JOINT_FIXED epoch=(\d+)',log)])
  assert [e for e,_ in events]==list(range(1,25)) and all({events[i][1],events[i+1][1]}=={'S','F'} for i in range(0,24,2))
  target=bytearray(v[0]);reserve=bytearray(res);physical=[bytearray(v[0]),bytearray(res)];slots=[None]*K;rec=[seed[p:p+1024] for p in pos];bases=[p//B for p in f['ranges'][:2]]
  for epoch,kind in events:
   e=(epoch-1)//2;w=int(kind=='F');vx=(SP,FP)[w][e];offset=vx*B+(97+e if w else 0);end=offset+(111+e if w else B)
   if kind=='S':
    if vx in slots:slot=slots.index(vx);slots[slot]=None
    else:slot=slots.index(None);slots[slot]=vx
    reserve[slot*B:(slot+1)*B]=target[vx*B:(vx+1)*B]
   target[offset:end]=bytes(((e+1)*31+w*97+(i//B)*13+(i%B)*7)&255 for i in range(offset,end));side,ix=(1,slots.index(vx)) if vx in slots else (0,vx)
   physical[side][ix*B:(ix+1)*B]=target[vx*B:(vx+1)*B]
   loc=h.pool.mapped(slots,bases);rec=[rg.pairs.new_record(rec[i],h.pool.runs(loc[i]),(N,K)[i]) for i in (0,1)]
  raw=img.read_bytes();expected=bytearray(seed)
  for p,z in zip(pos,rec):expected[p:p+1024]=z
  for p,z in zip(f['ranges'],physical):expected[p:p+len(z)]=z
  expected[c:c+22*B]=raw[c:c+22*B];assert expected==raw
  d=raw[c+4*B:c+5*B];assert d==raw[c+5*B:c+6*B] and struct.unpack_from('<Q',d,48)[0]==24 and d[576:1088]==h.pool.mask(slots)
  assert struct.unpack_from('<I',d,1108)[0]==rg.typed.crc(b''.join(struct.pack('<I',rg.typed.crc(target[b:b+B])) for b in range(0,len(target),B)))
  for path,z in [('stream.bin',target),('lab-reserved.bin',reserve),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+path)==z
  rd=rg.typed.native_init(t,kern,native.read_bytes(),[target,reserve]);rg.base.runvm(kern,img,rd,readonly=True);assert img.read_bytes()==raw
  print('JOINT_CONCURRENT_NATIVE_PASS', ''.join(kind for _,kind in events),hashlib.sha256(target).hexdigest(),flush=True)
if __name__=='__main__':run()
