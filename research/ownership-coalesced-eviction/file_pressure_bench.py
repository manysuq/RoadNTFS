#!/usr/bin/env python3
"""Matched 27-call O_DSYNC+fsync workload; no fixture-specific decision counts as bytes/time."""
from pathlib import Path
import tempfile,subprocess as sp,os,shutil,re,json,fcntl,sys,struct,hashlib,statistics,math
import coalesced_gate as ce
from ordinary_model import policy,mapped,runs
pg=ce.pg;rg=ce.rg;nt=rg.nt;N,K,B=4096,64,4096
OPS=[17+139*i for i in range(23)]+[17,156,3214,3492]
def page(e,v):return bytes((e*31+v*13+i*7)&255 for i in range(B))
def oracle(records,base,original,spare,mode):
 target=bytearray(original);reserve=bytearray(spare);rec=records[:];slots=[None]*K;families=[];extra=[];history=[]
 for e,off in enumerate(OPS,1):
  vs=[off,off+1]
  def check(a):
   rs=[runs(x)for x in mapped(a,base)]
   if max(map(len,rs))>32:return None
   try:return [rg.pairs.new_record(rec[i],rs[i],[N,K][i])for i in (0,1)]
   except rg.pairs.DoesNotFit:return None
  if mode=='combined':
   z=policy(slots,vs,check);assert z is not None
   after,copies,post=z;kind='S';edit=sorted(vs+copies)
  elif mode=='joint':
   after=slots[:];avail=iter(j for j,v in enumerate(slots)if v is None)
   try:
    for v in vs:
     if v in slots:after[slots.index(v)]=None
     else:after[next(avail)]=v
    post=check(after)
   except StopIteration:post=None
   if post is None:kind='F';after=slots[:];post=check(after);assert post
   else:kind='S'
   copies=[];edit=vs
  else:raise ValueError(mode)
  for q in edit:
   sl=slice(q*B,(q+1)*B);old=target[sl]
   if kind=='S':
    j=slots.index(q) if q in slots else after.index(q);reserve[j*B:(j+1)*B]=old
   if q in vs:target[sl]=page(e,q)
  slots,rec=after,post;families.append(kind);extra.append(len(copies));history.append(slots[:])
 return bytes(target),bytes(reserve),rec,history,''.join(families),extra
def common_app(t):
 base=(rg.HERE/'range_bench_init.c').read_text();i=base.index('int main(void)');base=base[:i]+r'''
int main(void){if(getpid()!=1)return 125;setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 int native=access("/nls_utf8.ko",F_OK)==0;
 if(native){module("/nls_utf8.ko","");module("/ntfs3.ko","");}
 else module("/rust_ntfs.ko",access("/auto",F_OK)?"typed_delay_ms=60000":"typed_delay_ms=60000 joint_auto=1");
 unsigned ops[]={OFFSETS};unsigned char bytes[2*B];uint64_t ack[27];
 struct io pre=used();uint64_t begin=ns();
 ck(!mount("/dev/vda","/mnt",native?"ntfs3":"rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,native?"iocharset=utf8":"experimental_overwrite"),"mount");
 int f=open("/mnt/stream.bin",O_RDWR|O_DSYNC);ck(f>=0,"target");struct io warm=used();uint64_t start=ns();
 for(unsigned ix=0;ix<27;ix++){unsigned v=ops[ix];
   for(unsigned j=0;j<2*B;j++)bytes[j]=(unsigned char)((ix+1)*31+(v+j/B)*13+(j%B)*7);
   uint64_t before=ns();ck(pwrite(f,bytes,sizeof(bytes),(off_t)v*B)==(ssize_t)sizeof(bytes),"single O_DSYNC");ck(!fsync(f),"explicit fsync");ack[ix]=ns()-before;
 }
 struct io a=used();uint64_t fs=ns();ck(!close(f),"close");ck(!umount("/mnt"),"drain");struct io z=used();uint64_t end=ns();
 printf("PRESSURE_TIME mount_ns=%llu ack_window_ns=%llu total_ns=%llu mount_to_drain_ns=%llu mount_rd=%llu work_rd=%llu work_wr=%llu work_fl=%llu drain_wr=%llu drain_fl=%llu\n",(unsigned long long)(start-begin),(unsigned long long)(fs-start),(unsigned long long)(end-start),(unsigned long long)(end-begin),warm.rd-pre.rd,z.rd-warm.rd,z.wr-warm.wr,z.fl-warm.fl,z.wr-a.wr,z.fl-a.fl);
 for(unsigned i=0;i<27;i++)printf("ACK_CLOCK e=%u ns=%llu\n",i+1,(unsigned long long)ack[i]);stop(1);return 0;}
'''
 c=t/'pid1.c';exe=t/'pid1';c.write_text(base.replace('OFFSETS',','.join(map(str,OPS))))
 sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-misleading-indentation',c,'-o',exe],check=True)
 return exe.read_bytes()
def main():
 ref=Path(os.environ['COMPACT_JOINT_REF']).resolve();sha=os.environ['COMPACT_JOINT_SHA']
 assert len(sha)==40 and sp.check_output(['git','-C',str(ref),'rev-parse','HEAD'],text=True).strip()==sha
 assert not sp.check_output(['git','-C',str(ref),'status','--porcelain','--','research/compact-joint-fixed','research/compact-joint-policy'],text=True)
 sys.path.insert(0,str(ref/'research/compact-joint-policy'))
 # 'policy' above was imported as a function, not a sys.modules key.
 import policy as jp
 k=Path(os.environ['RK_SWAP_MODULES']).resolve();v,res=rg.payload();res=res[:K*B]
 with tempfile.TemporaryDirectory(prefix='rntfs-fair-compact-pressure-')as name:
  t=Path(name);app=common_app(t);f=pg.generate(t,True,v,res);img=f['image'];seed=img.read_bytes()
  mf=nt.data(nt.rec_decode(seed[nt.get(seed,48,'Q')*B:nt.get(seed,48,'Q')*B+1024],512))[3]
  pos=[nt.mapstart(mf,n*1024,1024,B)for n in f['ids'][:2]];bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
  src=[seed[p:p+1024]for p in pos];bases=[x//B for x in f['ranges'][:2]];mine=oracle(src,bases,v[0],res,'combined');their=oracle(src,bases,v[0],res,'joint');assert mine[0]==their[0] and their[4]=='S'*15+'F'*8+'S'*4
  modules={};rds={};cases=[];modes=['combined','joint','ntfs3'];ctrl=f['ranges'][2]
  for d in modes:
   items=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,app,0,0)]
   if d=='ntfs3':
    for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):items.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
   else:
    s=t/d;(jp.setup if d=='joint'else ce.instrument)(s,f);modules[d]=rg.base.build(s,k);items.append(('rust_ntfs.ko',0o100400,modules[d],0,0))
    if d=='joint':items.append(('auto',0o100400,b'1',0,0))
   rd=t/(d+'.gz');rd.write_bytes(rg.typed.newc(items));rds[d]=rd
  with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
   fcntl.flock(lk,fcntl.LOCK_EX)
   for trial in range(3):
    for d in modes[trial:]+modes[:trial]:
     case=t/'case.img';shutil.copyfile(img,case)
     if d=='joint':
      # The six duplicated genesis records are the only differing bytes.
      with case.open('r+b')as fp:
       for kind,n in [(1,0),(0,4),(2,8)]:fp.seek(ctrl+n*B);fp.write(jp.j.wire(f['cookie'],kind,0,0)*2)
       fp.flush();os.fsync(fp.fileno())
     log=rg.base.runvm(k,case,rds[d]);mt=re.search(r'PRESSURE_TIME ([^\r\n]+)',log);assert mt
     q={k:int(x)for k,x in re.findall(r'(\w+)=(\d+)',mt[1])};cl=[(int(a),int(b))for a,b in re.findall(r'ACK_CLOCK e=(\d+) ns=(\d+)',log)];assert [a for a,_ in cl]==list(range(1,28))
     expect=mine if d=='combined'else their
     if d!='ntfs3':
      raw=case.read_bytes();assert all(raw[p:p+1024]==rec for p,rec in zip(pos,expect[2]))
      choose=raw[ctrl+(4+2*(27%2))*B:ctrl+(5+2*(27%2))*B];crc=rg.typed.crc
      assert struct.unpack_from('<Q',choose,48)[0]==27 and choose[576:1088]==struct.pack('<64H',*[0 if a is None else a+1 for a in expect[3][-1]]).ljust(512,b'\0')
      assert struct.unpack_from('<I',choose,1108)[0]==crc(b''.join(struct.pack('<I',crc(expect[0][i:i+B]))for i in range(0,len(expect[0]),B)))
      # Final D is selected by both independently replicated CLEAN H and
      # native checkpoint C; a matching standalone target hash is not enough.
      mag=jp.j.MAGIC if d=='joint'else pg.MAGIC;tag=crc(choose[:-4]);assert choose[:8]==mag[0] and struct.unpack_from('<I',choose,B-4)[0]==tag
      dp=ctrl+(4+2*(27%2))*B;assert raw[dp+B:dp+2*B]==choose
      for kind,offset in [(1,0),(2,8)]:
       copies=[raw[ctrl+(offset+bank*2)*B:ctrl+(offset+bank*2+2)*B]for bank in (0,1)]
       newest=max(copies,key=lambda b:struct.unpack_from('<Q',b,40)[0]);h=newest[:B]
       assert newest[B:]==h and h[:8]==mag[kind] and crc(h[:-4])==struct.unpack_from('<I',h,B-4)[0]
       assert struct.unpack_from('<QI',h,48)==(27,tag) and h[576:1088]==choose[576:1088]
     for n,z in [('stream.bin',mine[0]),('lab-reserved.bin',res if d=='ntfs3'else expect[1]),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(case),'/'+n)==z
     times=[b for a,b in cl];cases.append(dict(driver=d,trial=trial+1,**q,per_ack_ns=times,p50_ns=statistics.median(times),p95_ns=sorted(times)[math.ceil(.95*len(times))-1]));case.unlink()
  print('RESULT '+json.dumps(dict(scope='27x one aligned 8KiB O_DSYNC pwrite + one fsync; no read/time conflation; single fd; per-trial nearest-rank p95; final unmount + exact both files / bitmap; QEMU TCG not hardware',joint_revision=sha,target_sha256=hashlib.sha256(mine[0]).hexdigest(),joint_routes=their[4],combined_extra_pages=mine[5],cases=cases)),flush=True)
if __name__=='__main__':main()
