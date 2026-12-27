#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""One fixed Linux descriptor, ordinary real capacity fallback and return to S; generated synthetic NTFS only."""
from pathlib import Path
import tempfile,subprocess as sp,os,struct,re,hashlib
import policy_oracle as o
import policy as q
import normal as normal
j=q.j;rg=j.rg;nt=rg.nt;B=j.B
def guest(src):
 s=(rg.HERE/'range_bench_init.c').read_text();s=s[:s.index('int main(void)')]
 return s+'''
int main(void){
 if(getpid()!=1)return 125;setbuf(stdout,NULL);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 module("/rust_ntfs.ko","typed_delay_ms=60000 joint_auto=1");const size_t n=16u<<20;unsigned char *expected=malloc(n),*got=malloc(n);ck(expected&&got,"scratch");
 int in=open("/expected-0",O_RDONLY);ck(in>=0&&read(in,expected,n)==(ssize_t)n,"seed");close(in);
 unsigned ops[][2]={OPS};
 for(unsigned mode=0;mode<2;mode++){
  struct io before=used();ck(!mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,"experimental_overwrite"),"map");
  int fd=open("/mnt/stream.bin",O_RDWR|O_DSYNC),rr=open("/mnt/stream.bin",O_RDONLY);ck(fd>=0&&rr>=0,"files");
  ck(pread(rr,got,n,0)==(ssize_t)n&&!memcmp(expected,got,n),"full data at entry");
  if(!mode)for(unsigned e=0;e<sizeof(ops)/sizeof(ops[0]);e++){
   unsigned at=ops[e][0]*B,sz=ops[e][1]*B;
   for(unsigned p=at;p<at+sz;p++)expected[p]=(unsigned char)((e+1)*31+(p/B)*13+(p%B)*7);
   ck(pwrite(fd,expected+at,sz,at)==(ssize_t)sz,"single policy write");ck(!fsync(fd),"joint policy durability");
   ck(!posix_fadvise(rr,at,sz,POSIX_FADV_DONTNEED),"range refault");ck(pread(rr,got,sz,at)==(ssize_t)sz&&!memcmp(expected+at,got,sz),"retained data");
  }
  ck(!posix_fadvise(rr,0,0,POSIX_FADV_DONTNEED),"whole refault");ck(pread(rr,got,n,0)==(ssize_t)n&&!memcmp(expected,got,n),"full current view");
  ck(!close(fd)&&!close(rr)&&!umount("/mnt"),"native drain");if(mode)ck(before.wr==used().wr,"clean cold mount wrote");
 }puts("JOINT_AUTO_USER_PASS");stop(1);return 0;
}
'''.replace('OPS',','.join('{%d,%d}'%op for op in o.ops))
def run():
 assert __debug__ and os.geteuid()!=0
 v,spare=rg.payload();spare=spare[:o.K*B];kern=Path(os.environ['RK_SWAP_MODULES']).resolve()
 with tempfile.TemporaryDirectory(prefix='rntfs-private-joint-auto-') as name:
  t=Path(name);src=t/'app.c';app=t/'app';st=t/'stock.c';native=t/'stock';src.write_text(guest(src))
  st.write_text((rg.HERE.parent/'ownership-swap/guest_native_init.c').read_text().replace('st.st_size==16777216&&st.st_size==ref.st_size','st.st_size==(!strcmp(native,"/mnt/stream.bin")?16777216:262144)&&st.st_size==ref.st_size').replace('for(int j=0;j<256;j++)','for(off_t j=0;j<st.st_size;j+=sizeof(a))'))
  for p,ex in [(src,app),(st,native)]:sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function','-Wno-misleading-indentation',p,'-o',ex],check=True)
  f=j.generate(t,True,v,spare);img=f['image'];seed=img.read_bytes();c=f['ranges'][2];bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
  mft=nt.data(nt.rec_decode(seed[nt.get(seed,48,'Q')*B:nt.get(seed,48,'Q')*B+1024],512))[3];pos=[nt.mapstart(mft,i*1024,1024,B) for i in f['ids'][:2]]
  events,rec=o.plan([seed[p:p+1024] for p in pos],[p//B for p in f['ranges'][:2]])
  q.setup(t/'src',f);ko=rg.base.build(t/'src',kern);rd=rg.base.mkinit(t,[v[0]],ko,app.read_bytes(),0,0,0)
  z=rg.base.runvm(kern,img,rd);assert 'JOINT_AUTO_USER_PASS' in z and 'WARNING:' not in z
  got=re.findall(r'JOINT_ROUTE epoch=(\d+) family=([SF]) first=(\d+) pages=(\d+)',z)
  assert got==[(str(i),k,str(a),str(n)) for i,(k,a,n,_,_) in enumerate(events)],(got,events)
  fam=''.join(k for k,*_ in events);assert fam=='S'*15+'F'*8+'S'*4 and z.count('JOINT_FIXED epoch=')==8
  target=bytearray(v[0]);reserve=bytearray(spare);physical=[bytearray(v[0]),bytearray(spare)]
  for e,(kind,a,n,old,after) in enumerate(events,1):
   for vx in range(a,a+n):
    page=bytes(normal.byte(e,p) for p in range(vx*B,(vx+1)*B));prior=target[vx*B:(vx+1)*B];target[vx*B:(vx+1)*B]=page
    if kind=='S':
     slot=old.index(vx) if vx in old else after.index(vx);reserve[slot*B:(slot+1)*B]=prior
    side,index=(1,after.index(vx)) if vx in after else (0,vx);physical[side][index*B:(index+1)*B]=page
  raw=img.read_bytes();expected=bytearray(seed)
  for p,z in zip(pos,rec):expected[p:p+1024]=z
  for p,z in zip(f['ranges'],physical):expected[p:p+len(z)]=z
  expected[c:c+22*B]=raw[c:c+22*B];assert expected==raw,'unexpected native or unrelated areas differ'
  # Current D's independently recomputed whole-target CRC and exact compact
  # owner map; no random data outside private slots and canonical FILE ranges.
  d=raw[c+(4+2*(len(events)%2))*B:c+(5+2*(len(events)%2))*B];crc=rg.typed.crc
  assert d[:8]==b'RNJDMF01' and struct.unpack_from('<Q',d,48)[0]==len(events) and d[576:1088]==normal.pool.mask(events[-1][4]);assert crc(d[:-4])==struct.unpack_from('<I',d,B-4)[0]
  assert struct.unpack_from('<I',d,1108)[0]==crc(b''.join(struct.pack('<I',crc(target[b:b+B])) for b in range(0,len(target),B)))
  for path,z in [('stream.bin',target),('lab-reserved.bin',reserve),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+path)==z
  rd=rg.typed.native_init(t,kern,native.read_bytes(),[target,reserve]);rg.base.runvm(kern,img,rd,readonly=True);assert img.read_bytes()==raw
  print('JOINT_AUTO_NATIVE_PASS',fam,hashlib.sha256(target).hexdigest(),flush=True)
if __name__=='__main__':run()
