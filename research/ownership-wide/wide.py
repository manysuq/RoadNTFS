#!/usr/bin/env python3
"""Wide ordinary pwrite and grouped fsync with an independent complete native
target+scratch check. Image files inside fresh temp dirs only. No raw device."""
from pathlib import Path
import tempfile,subprocess as sp,statistics,os,struct,fcntl,re,sys,json,shutil,hashlib
import wide_gate as w
sl=w.sl;rg=sl.rg;nt=sl.nt;B=4096;N=4096;K=64;W=32;C=16
def model(orig,res,group,repeat):
 T=list(range(N));Q=list(range(N,N+K));target=bytearray(orig);spare=bytearray(res);staged={};sizes=[]
 for e in range(C):
  off=(0 if repeat else e)*W
  for i in range(W):staged[off+i]=bytes((e*61+i*37+j*11)&255 for j in range(B))
  if (e+1)%group:continue
  order=sorted(staged)
  for n in range(0,len(order),K):
   ed=order[n:n+K];sizes.append(len(ed));picked=[Q.index(a) if a in Q else None for a in ed];free=iter(j for j in range(K) if j not in picked)
   for v,j in zip(ed,[next(free) if j is None else j for j in picked]):
    spare[j*B:j*B+B]=target[v*B:v*B+B];target[v*B:v*B+B]=staged[v];T[v],Q[j]=Q[j],T[v]
  staged.clear()
 assert not staged and len(set(T+Q))==N+K
 return bytes(target),bytes(spare),T,Q,sizes
def test(group,layout,rounds,variant=None,*,c=C):
 assert c in (16,128)
 C=c;K=variant.K if variant else 64
 assert group in (1,8) and layout in (('linear','repeat','gaps') if variant else ('linear','repeat')) and 1<=rounds<=3
 assert layout!='gaps' or c==16
 repeat=layout=='repeat';v,res=rg.payload();res=res[:K*B];k=Path(os.environ['RK_SWAP_MODULES']).resolve()
 modes=('span256','span64','stock') if variant else ('vector','scalar','stock')
 local=({d:variant.goal(v[0],res,group,layout,C,64 if d=='span64' else 256) for d in modes} if variant else dict.fromkeys(modes,model(v[0],res,group,repeat)))
 assert len({hashlib.sha256(z[0]).digest() for z in local.values()})==1
 steady=[];sha_by_driver={}
 with tempfile.TemporaryDirectory(prefix='rntfs-private-wide-')as name:
  t=Path(name);f=(variant.gen if variant else sl.gen)(t,True,v,res);s=t/'module';(variant.setup if variant else w.instrument)(s,f);ko=rg.base.build(s,k)
  seed=f['image'].read_bytes();bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap')
  mft=nt.data(nt.rec_decode(seed[nt.get(seed,48,'Q')*B:nt.get(seed,48,'Q')*B+1024],512))[3]
  pos=[nt.mapstart(mft,i*1024,1024,B) for i in f['ids'][:2]];anchors=[p//B for p in f['ranges'][:2]]
  def mapped(codes):return [anchors[0]+x if x<N else anchors[1]+x-N for x in codes]
  prefix=(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0];source=t/'wide.c';source.write_text(prefix.replace('#define ITERS 16',f'#define ITERS {C}')+(variant.body() if variant else (w.HERE/'body.c').read_text()));exe=t/'pid1'
  p=t/'native.c';nt_read=(rg.HERE.parent/'ownership-swap'/'guest_native_init.c').read_text()
  p.write_text(nt_read.replace('st.st_size==16777216&&st.st_size==ref.st_size','st.st_size==(!strcmp(native,"/mnt/stream.bin")?16777216:'+str(K*B)+')&&st.st_size==ref.st_size').replace('for(int j=0;j<256;j++)','for(off_t j=0;j<st.st_size;j+=sizeof(a))'))
  stock_reader=t/'native';cc=['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function']
  for a,b in [(source,exe),(p,stock_reader)]:sp.run(cc+[a,'-o',b],check=True)
  def disk(d):
   ds=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0)]
   for flag,yes in [('group8',group==8),('scalar',d in ('scalar','span64')),('repeat',repeat),('gaps',layout=='gaps')]:
    if yes:ds.append((flag,0o100444,b'1',0,0))
   if d=='stock':
    for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):
     ds.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
   else:ds.append(('rust_ntfs.ko',0o100400,ko,0,0))
   rd=t/(d+'.gz');rd.write_bytes(rg.typed.newc(ds));return rd
  rds={d:disk(d) for d in modes}
  with open(os.environ['POOL_TIMING_LOCK'],'a') as lock:
   fcntl.flock(lock,fcntl.LOCK_EX)
   for trial in range(rounds):
    for d in modes[trial:]+modes[:trial]:
     goal,spare,T,Q,sizes=local[d]
     case=t/'case.img';shutil.copyfile(f['image'],case);log=rg.base.runvm(k,case,rds[d])
     obs=re.search(r'WIDE_RESULT mode=(\w+) ([^\r\n]+)',log);assert obs and obs[1]==d
     z={a:int(b)for a,b in re.findall(r'(\w+)=(\d+)',obs[2])}
     assert [z[t] for t in ('group','repeat','calls','size','acks')]==[group,int(repeat),C,W*B,C//group]
     wb=[int(x) for x in re.findall(r'WB_DECISION pages=(\d+)',log)];assert wb==([] if d=='stock' else sizes),(wb,sizes)
     clk=[(int(i),int(n),int(s))for i,n,s in re.findall(r'ACK_CLOCK e=(\d+) ns=(\d+) sync=(\d+)',log)]
     wc=[(int(i),int(n))for i,n in re.findall(r'WRITE_CLOCK e=(\d+) ns=(\d+)',log)];assert [a for a,b,c in clk]==list(range(C//group)) and [a for a,b in wc]==list(range(C))
     actual=case.read_bytes();sha=hashlib.sha256(actual).hexdigest()
     if d!='stock':
      key=d if variant else 'road'
      if key in sha_by_driver:assert sha==sha_by_driver[key]
      sha_by_driver[key]=sha
     for i,arr in enumerate((T,Q) if d!='stock' else (list(range(N)),list(range(N,N+K)))):
      rr=nt.data(nt.rec_decode(actual[pos[i]:pos[i]+1024],512))[3];lcns=[p+h for _,p,n in rr for h in range(n)];assert lcns==mapped(arr)
     expected=[goal,res if d=='stock' else spare]
     for n,pay in zip(('stream.bin','lab-reserved.bin','$Bitmap'),expected+[bitmap]):assert nt.cli('ntfscat',str(case),'/'+n)==pay
     if d in (('span64','span256') if variant else ('vector',)) and trial==rounds-1:
      rd=rg.typed.native_init(t,k,stock_reader.read_bytes(),expected);rg.base.runvm(k,case,rd,readonly=True);assert case.read_bytes()==actual
     steady.append(dict(trial=trial+1,mode=d,**z,ack_ns=[b for a,b,c in clk],fsync_ns=[c for a,b,c in clk],pwrite_ns=[b for a,b in wc],decisions=wb))
     print('WIDE_CASE_OK',trial+1,d,z['warm_ns'],len(wb),flush=True);case.unlink()
 print('RESULT '+json.dumps(dict(group=group,layout=layout,scope='single 128KiB O_RDWR pwrite each; fsync per group; mounted+warm/clean drain reported separately; clean stock ntfs3 full readback; matched TCG only',full_road_volume_sha256=sha_by_driver if variant else sha_by_driver['road'],target_sha256=hashlib.sha256(goal).hexdigest(),cases=steady)),flush=True)
if __name__=='__main__':test(int(sys.argv[1]),sys.argv[2],int(sys.argv[3]))
