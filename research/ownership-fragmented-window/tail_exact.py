#!/usr/bin/env python3
"""Independent byte model for ordinary EOF-overlapping writes, two native files."""
from pathlib import Path
import tempfile,hashlib,struct,os,re,fcntl,json
import tail_gate as gate
from geometry_positive import stock_init,cc,marker
from origin_fixture import flatten,compact
fw=gate.fw;rg=fw.rg;nt=fw.nt;B=4096
def snapshot(f,seed,ntarget,nspare,jobs,stamps,wire=gate.wire):
 n=(ntarget+B-1)//B;k=(nspare+B-1)//B;tail=ntarget%B;assert tail==nspare%B and (not tail or k>=2)
 lcn=flatten(f['origins'][0])+flatten(f['origins'][1]);T=list(range(n));Q=list(range(n,n+k))
 mft=nt.get(seed,48,'Q')*B;ml=nt.data(nt.rec_decode(seed[mft:mft+1024],512))[3];pos=[nt.mapstart(ml,id*1024,1024,B)for id in f['ids'][:2]]
 rec=[seed[p:p+1024]for p in pos];truth=bytearray(seed)
 def block(coord):
  off=lcn[coord]*B;return bytes(truth[off:off+B])
 def visible(o):return b''.join(block(c)for c in (T,Q)[o])[:[ntarget,nspare][o]]
 ms=[marker(T,Q)];tags={0:0};pages={};sizes=[];call=0;rank=0;base=0;cursor=0
 checkpoint=[]
 for g,group in enumerate(jobs):
  dirty={};who={}
  for off,count in group:
   call+=1;assert off+count<=ntarget
   for i in range(count):
    v,j=divmod(off+i,B)
    if v not in dirty:dirty[v]=bytearray(block(T[v]))
    dirty[v][j]=(call*57+(i//B)*29+(i%B)*5)&255;who[v]=call
  windows=[]
  for v in sorted(dirty):
   if windows and v==windows[-1][-1]+1 and len(windows[-1])<k-bool(tail):windows[-1].append(v)
   else:windows.append([v])
  for win in windows:
   epoch=len(ms);delta=[]
   for j,v in enumerate(win):
    slot=k-1 if tail and v==n-1 else j;dest=lcn[Q[slot]]*B;m=tail if tail and v==n-1 else B
    truth[dest:dest+m]=dirty[v][:m];delta.append(bytes(truth[dest:dest+B]));T[v],Q[slot]=Q[slot],T[v]
   assert (not tail or {T[-1],Q[-1]}=={n-1,n+k-1}) and len(set(T+Q))==n+k
   ranks=max(who[v]for v in win);rank=max(rank,ranks);stamp=stamps[rank];m=bytearray(marker(T,Q));struct.pack_into('<QQ',m,496,rank,stamp);ms.append(bytes(m))
   nmap=[compact([lcn[c]for c in table])for table in (T,Q)]
   rec=[rg.pairs.new_record(rec[i],nmap[i],(n,k)[i],logical_bytes=(ntarget,nspare)[i]) for i in (0,1)]
   b=nt.rec_decode(rec[0],512);a,=[p for kind,p,l in nt.attrs(b)if kind==16];si=a+nt.get(b,a+20,'H');assert si+24<510
   r=bytearray(rec[0]);struct.pack_into('<QQ',r,si+8,stamp,stamp);rec[0]=bytes(r)
   whole=rg.typed.crc(b''.join(struct.pack('<I',rg.typed.crc(block(c)))for c in T))
   desc=wire(f['cookie'],0,2*cursor+1,epoch,rg.typed.crc(b''.join(delta)),ms[-2],ms[-1],base_epoch=base,base_serial=cursor,base_tag=tags[base],whole=whole,prev=tags[epoch-1],base_mask=ms[base])
   tags[epoch]=struct.unpack_from('<I',desc,B-4)[0];pages[4+2*(epoch%2)]=desc;sizes.append(len(win))
  if g in (2,5):
   # Parent OPEN copies the prior closed view; CLOSED reflects all data.
   pages[2]=wire(f['cookie'],1,2*cursor+1,base,tags[base],after=ms[base])
   cursor+=1;base=len(ms)-1;pages[0]=wire(f['cookie'],1,2*cursor,base,tags[base],after=ms[base]);pages[8+2*(cursor%2)]=wire(f['cookie'],2,cursor,base,tags[base],after=ms[base]);checkpoint.append(base)
 for p,r in zip(pos,rec):truth[p:p+1024]=r
 for i,r in pages.items():p=f['ranges'][2]+i*B;truth[p:p+2*B]=r*2
 if tail:
  for x in (n-1,n+k-1):
   p=lcn[x]*B+tail;assert truth[p:p+B-tail]==seed[p:p+B-tail]
 return truth,visible(0),visible(1),sizes,checkpoint
def run(gate=gate,module=None,opts="typed_delay_ms=60000",wide=False,eof_refusal=False):
 k=Path(os.environ['RK_SWAP_MODULES']);vs,rs=rg.payload();proof=[]
 with tempfile.TemporaryDirectory(prefix='rntfs-private-visible-eof-')as tmp:
  z=Path(tmp)
  if module is None:
   src=z/'module';gate.build(src);ko=rg.base.build(src,k)
  else:
   assert module.is_file()and not module.is_symlink();ko=module.read_bytes()
  digest=hashlib.sha256(ko).hexdigest();native=stock_init(z)
  for case,(n,q,tail)in enumerate([(1537,47,37),(4099,83,777)]+([(4099,2048,2049)]if wide else [])):
   shape=case%2
   t=z/str(case);t.mkdir();a=(n-1)*B+tail;b=(q-1)*B+tail;v=(vs[0]*2)[:a];r=rs[:b]
   f=gate.prep(t,bool(shape),[v]*3,r,shape);img=f['image'];seed=img.read_bytes();x=f['origins'][0][1][0]*B
   j=[[(a-tail-17,17+tail)],[(x-3,13)],[(a-1,1),(a-tail,1)],[(a-tail-2*B+33,2*B-33+tail)],[(a-3,3)],[(x+7,17),(a-5,5)]]
   if q==2048:
    # 2047 physical pages incl last partial logical page, actual wide WB.
    j[3]=[(a-tail-2046*B+33,2046*B-33+tail)]
   strj='{'+','.join('{'+','.join('{'+str(x)+','+str(y)+'}'for x,y in row)+'}'for row in j)+'}'
   c=(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\n#include <sys/stat.h>\n'+(fw.D/'tail_guest.c').read_text().replace('typed_delay_ms=60000',opts).replace('VISIBLE',str(a)).replace('JOBS',strj)
   if eof_refusal:
    c=c.replace('  ck(!close(f)&&!umount("/mnt"),"normal close");','  unsigned char end=0x5a;ck(pwrite(f,&end,1,'+str(a)+')<0&&errno==EOPNOTSUPP,"fixed EOF refusal");ck(!close(f)&&!umount("/mnt"),"normal close");')
   entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,cc(t,'tail-guest',c),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('expected',0o100400,v,0,0)]
   rd=t/'init.gz';rd.write_bytes(rg.typed.newc(entries));bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
   with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
    fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,img,rd);assert 'MATCHED_EOF=PASS' in log
    marks={int(i):(int(s)+11644473600)*10**7+int(ns)//100 for i,s,ns in re.findall(r'EOF_MARK (\d+) (\d+) (\d+)',log)};assert list(marks)==list(range(1,9)) and list(marks.values())==sorted(marks.values(),reverse=True)
    truth,ta,spare,sizes,check=snapshot(f,seed,a,b,j,marks,wire=gate.wire);assert list(map(int,re.findall(r'RANGE_DATA pages=(\d+)',log)))==sizes
    raw=img.read_bytes()
    if raw!=truth:
     off=next(i for i,(l,r)in enumerate(zip(raw,truth))if l!=r);raise AssertionError(('physical expected',off,raw[off:off+16].hex(),truth[off:off+16].hex()))
    for path,val in [('stream.bin',ta),('lab-reserved.bin',spare),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+path)==val
    stockrd=rg.typed.native_init(t,k,native,[ta,spare]);rg.base.runvm(k,img,stockrd,readonly=True);assert img.read_bytes()==truth
   record=dict(module_sha256=digest,module_options=opts,eof_refusal=eof_refusal,logical_bytes=[a,b],allocated_pages=[n,q],visible_tail=tail,call_ranges=j,decision_pages=sizes,checkpoint_epochs=check,native_logical_sha256=[hashlib.sha256(v).hexdigest()for v in (ta,spare)],whole_volume_sha256=hashlib.sha256(truth).hexdigest());proof.append(record);print('REAL_MATCHED_EOF '+json.dumps(record),flush=True)
  print('MATCHED_EOF_THREE_NATIVE_PAIRS_PASS'if wide else 'MATCHED_EOF_TWO_NATIVE_PAIRS_PASS',flush=True)
if __name__=='__main__':run()
