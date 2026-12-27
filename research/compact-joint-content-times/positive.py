#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Normal mixed O_DSYNC stream, independent bytewise on-disk oracle (no fault injection)."""
import joint_time as jt
import normal,oracle
from pathlib import Path
import tempfile,subprocess as sp,os,struct,hashlib,re,json,sys
D=jt.D;rg=jt.rg;nt=rg.nt;pool=normal.pool;B=4096;N=4096;K=64
OPS=[(17*B,B),(17*B+37,111),(3000*B,B),(2999*B+4070,100),(17*B,B),(17*B+11,76),(149*B,B),(149*B+7,2)]
def plus_wire(cookie,kind,*a,ticks=0,prev_ticks=0,base_ticks=0,**kw):
 page=jt.wire(cookie,kind,*a,**kw);struct.pack_into('<Q',page,1664,ticks)
 if not kind:struct.pack_into('<2Q',page,1672,prev_ticks,base_ticks)
 struct.pack_into('<I',page,B-4,rg.typed.crc(page[:-4]));return bytes(page)
def stamp_record(raw,seedusa,e,tick):
 z=nt.rec_decode(raw,512);si=[p+nt.get(z,p+20,'H') for ty,p,n in nt.attrs(z) if ty==0x10];assert len(si)==1
 struct.pack_into('<2Q',z,si[0]+8,tick,tick);usa=nt.get(z,4,'H');struct.pack_into('<H',z,usa,1+(seedusa-1+e-1)%65534);return nt.rec_encode(z,512)
def run(split):
 k=Path(os.environ['RK_SWAP_MODULES']).resolve();assert __debug__ and os.geteuid()!=0
 with tempfile.TemporaryDirectory(prefix='rntfs-normal-joint-clock-') as name:
  t=Path(name);v,res=rg.payload();res=res[:K*B];f=jt.gen(t,split,v,res);img=f['image'];seed=img.read_bytes();cpos=f['ranges'][2];ctl=bytearray(seed[cpos:cpos+22*B]);bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
  src=t/'src';jt.setup(src,f);ko=rg.base.build(src,k);head=(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0];body=(D/'ordinary.c').read_text().replace('EVENTS',','.join('{%d,%d}'%op for op in OPS))
  stock=(rg.HERE.parent/'ownership-swap/guest_native_init.c').read_text().replace('st.st_size==16777216&&st.st_size==ref.st_size','st.st_size==(!strcmp(native,"/mnt/stream.bin")?16777216:262144)&&st.st_size==ref.st_size').replace('for(int j=0;j<256;j++)','for(off_t j=0;j<st.st_size;j+=sizeof(a))')
  def cc(n,body):
   q=t/(n+'.c');q.write_text(body);out=t/n;sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function','-Wno-misleading-indentation',q,'-o',out],check=True);return out.read_bytes()
  rd=rg.base.mkinit(t,[v[0]],ko,cc('ordinary',head+body),0,0,0);log=rg.base.runvm(k,img,rd)
  assert 'JOINT_TIME_ALL_PASS' in log and 'WARNING:' not in log and log.count('JOINT_FIXED epoch=')==4 and 'TYPED_UNCLEAN_SHUTDOWN' not in log
  ev=[tuple(map(int,p))for p in re.findall(r'JOINT_TIME_ACK e=(\d+) ticks=(\d+)',log)];assert [a for a,_ in ev]==list(range(1,9)) and all(a[1]>b[1] for a,b in zip(ev,ev[1:]))
  tks=[0]+[v for _,v in ev];base=[q//B for q in f['ranges'][:2]];pos,records=oracle.metadata(seed,f['ids'][:2]);seedusa=nt.get(records[0],nt.get(records[0],4,'H'),'H');slots=[None]*K;tag=layout=0;physical=[bytearray(v[0]),bytearray(res)];target=bytearray(v[0]);spare=bytearray(res)
  def pair(off,page):ctl[off*B:(off+2)*B]=page*2
  for e,(off,length) in enumerate(OPS,1):
   old=list(slots);mask=pool.mask(old);prev=tag;before=layout;first=pages=0;sess=1 if e<=3 else 3
   if e in (1,4):pair(2,plus_wire(f['cookie'],1,sess,e-1,prev,after=mask,layout=before,ticks=tks[e-1]))
   data=bytes(normal.byte(e,p) for p in range(off,off+length))
   if length==B:
    vx=off//B;assert off%B==0;layout+=1
    if vx in slots:s=slots.index(vx);slots[s]=None;which,ix=0,vx
    else:s=slots.index(None);slots[s]=vx;which,ix=1,s
    spare[s*B:(s+1)*B]=target[off:off+B];target[off:off+B]=data;physical[which][ix*B:(ix+1)*B]=data;digest=rg.typed.crc(data)
    loc=pool.mapped(slots,base);records=[rg.pairs.new_record(z,pool.runs(phys),size) for z,phys,size in zip(records,loc,(N,K))]
   else:
    first=off//B;pages=(off+length+B-1)//B-first;o=target[first*B:(first+pages)*B];target[off:off+length]=data;n=target[first*B:(first+pages)*B]
    hdr=bytearray(B);hdr[:8]=b'RNJFWB01';hdr[8:40]=f['cookie'];struct.pack_into('<QIIIIQ',hdr,40,e,prev,first,pages,f['seq'][0],f['ids'][0]);hdr[80:592]=mask;blob=hdr+o+n;digest=rg.typed.crc(blob);at=(12+5*(e%2))*B;ctl[at:at+len(blob)]=blob
    for ix in range(pages):
     vx=first+ix;which,px=(1,slots.index(vx)) if vx in slots else (0,vx);physical[which][px*B:(px+1)*B]=n[ix*B:(ix+1)*B]
   records[0]=stamp_record(records[0],seedusa,e,tks[e]);now=pool.mask(slots);whole=rg.typed.crc(b''.join(struct.pack('<I',rg.typed.crc(target[b:b+B])) for b in range(0,len(target),B)))
   d=plus_wire(f['cookie'],0,sess,e,digest,mask,now,layout=layout,base_layout=before,first=first,pages=pages,base_epoch=e-1,base_serial=e-1,base_tag=prev,whole=whole,prev=prev,base_mask=mask,ticks=tks[e],base_ticks=tks[e-1],prev_ticks=tks[e-1]);tag=struct.unpack_from('<I',d,B-4)[0]
   pair(4+2*(e%2),d);pair(8+2*(e%2),plus_wire(f['cookie'],2,e,e,tag,after=now,layout=layout,ticks=tks[e]))
   if e in (3,8):pair(0,plus_wire(f['cookie'],1,sess+1,e,tag,after=now,layout=layout,ticks=tks[e]))
  expect=bytearray(seed)
  for p_,z in zip(pos,records):expect[p_:p_+1024]=z
  for lcn,z in zip(base,physical):expect[lcn*B:lcn*B+len(z)]=z
  expect[cpos:cpos+len(ctl)]=ctl;raw=img.read_bytes()
  assert raw==expect, 'whole image differs at '+str(next(i for i,(a,b) in enumerate(zip(raw,expect)) if a!=b))
  for q,z in [('stream.bin',target),('lab-reserved.bin',spare),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+q)==z
  stock=stock.replace('  check(read(fd,a,1)==0', '  if(!strcmp(native,"/mnt/stream.bin"))check(((unsigned long long)st.st_mtim.tv_sec+11644473600ULL)*10000000ULL+st.st_mtim.tv_nsec/100==%dULL&&st.st_mtim.tv_sec==st.st_ctim.tv_sec&&st.st_mtim.tv_nsec==st.st_ctim.tv_nsec,"native content time");\n  check(read(fd,a,1)==0'%tks[-1])
  stockrd=rg.typed.native_init(t,k,cc('stock',stock),[target,spare]);rg.base.runvm(k,img,stockrd,readonly=True);assert img.read_bytes()==raw
  return dict(split=split,acks=ev,whole_bytes=len(raw),target_sha256=hashlib.sha256(target).hexdigest(),reserve_sha256=hashlib.sha256(spare).hexdigest(),layout=layout,epoch=8)
if __name__=='__main__':print('JOINT_TIME_NATIVE_RESULT',json.dumps(run('--shared' not in sys.argv)),flush=True)
