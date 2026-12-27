#!/usr/bin/env python3
"""Normal buffered writes across original real native extent boundaries."""
from pathlib import Path
import tempfile,hashlib,os,struct,subprocess as sp,fcntl,re,json
import composer as fw
from origin_fixture import B,N,K,flatten,compact
D=fw.D;rg=fw.rg;nt=fw.nt;crc=rg.typed.crc
def marker(T,Q):
 if T==list(range(N)) and Q==list(range(N,N+K)):return bytes(512)
 runs=[]
 for owner in (T,Q):
  row=[]
  for x in owner:
   if row and row[-1][0]+row[-1][1]==x and (row[-1][0]<N)==(x<N):row[-1][1]+=1
   else:row.append([x,1])
  runs.append(row)
 a,b=runs;assert max(len(a),len(b))<=32
 w=bytearray(512);w[:8]=b'PM01'+bytes([len(a),len(b),0,0])
 for i,pair in enumerate(a+b):struct.pack_into('<HH',w,8+4*i,*pair)
 return bytes(w)
def snapshot(f,seed,original,res,jobs,call_pages=32,make_marker=marker,make_wire=fw.wire,content_times=None):
 N,K=len(original)//B,len(res)//B
 root=list(map(flatten,f['origins']));lcn=root[0]+root[1];mft=nt.get(seed,48,'Q')*B;ml=nt.data(nt.rec_decode(seed[mft:mft+1024],512))[3]
 pos=[nt.mapstart(ml,i*1024,1024,B) for i in f['ids'][:2]]
 rec=[seed[p:p+1024] for p in pos];truth=bytearray(seed)
 target=bytearray(original);spare=bytearray(res);T=list(range(N));Q=list(range(N,N+K));ms=[make_marker(T,Q)];tags={0:0};pages={};sizes=[];runs=[];call=0;selected_rank=0
 for group in jobs:
  dirty={};last_writer={}
  for start in group:
   call+=1
   for i in range(call_pages):last_writer[start+i]=call;dirty[start+i]=bytes((call*31+i*37+b*11)&255 for b in range(256))*16
  windows=[]
  for i in sorted(dirty):
   if windows and i==windows[-1][-1]+1 and len(windows[-1])<K:windows[-1].append(i)
   else:windows.append([i])
  for win in windows:
   epoch=len(ms);at=0 if epoch<=3 else 3;delta=[]
   for j,v in enumerate(win):
    block=dirty[v];delta.append(block);q=lcn[Q[j]];truth[q*B:(q+1)*B]=block
    spare[j*B:(j+1)*B]=target[v*B:(v+1)*B];target[v*B:(v+1)*B]=block;T[v],Q[j]=Q[j],T[v]
   assert len(set(Q+T))==N+K
   maps=[compact([lcn[i] for i in row]) for row in (T,Q)];runs.append(list(map(len,maps)))
   rec=[rg.pairs.new_record(rec[i],maps[i],(N,K)[i]) for i in (0,1)]
   mark=make_marker(T,Q)
   if content_times is not None:
    selected_rank=max(selected_rank,max(last_writer[q] for q in win));ticks=content_times[selected_rank]
    # The independently parsed resident SI value is before the first sector
    # tail in this native fixture. Patch only the two eight-byte time fields;
    # the mapping encoder has already updated the real record's fixup word.
    decoded=nt.rec_decode(rec[0],512);matches=[(p,n)for kind,p,n in nt.attrs(decoded)if kind==16];assert len(matches)==1
    ap,sz=matches[0];assert decoded[ap+8]==0 and nt.get(decoded,ap+16,'I')>=32
    si=ap+nt.get(decoded,ap+20,'H');assert si>=48 and si+24<510 and si+24<=ap+sz
    out=bytearray(rec[0]);struct.pack_into('<QQ',out,si+8,ticks,ticks);rec[0]=bytes(out)
    mark=bytearray(mark);assert not any(mark[496:]);struct.pack_into('<QQ',mark,496,selected_rank,ticks);mark=bytes(mark)
   ms.append(mark);sizes.append(len(win))
   whole=crc(b''.join(struct.pack('<I',crc(target[q:q+B])) for q in range(0,len(target),B)))
   raw=make_wire(f['cookie'],0,1 if epoch<=3 else 3,epoch,crc(b''.join(delta)),ms[-2],ms[-1],base_epoch=at,base_serial=0 if at==0 else 1,base_tag=tags[at],whole=whole,prev=tags[epoch-1],base_mask=ms[at])
   tags[epoch]=struct.unpack_from('<I',raw,B-4)[0];pages[4+2*(epoch%2)]=raw
 for p,r in zip(pos,rec):truth[p:p+1024]=r
 assert sizes==[2*call_pages]+[call_pages]*6 and call==8
 for kind,serial,epoch in [(1,3,3),(1,4,7),(2,1,3),(2,2,7)]:
  pages[(0 if kind==1 else 8)+2*(serial%2)]=make_wire(f['cookie'],kind,serial,epoch,tags[epoch],after=ms[epoch])
 for i,raw in pages.items():
  p=f['ranges'][2]+i*B;truth[p:p+2*B]=raw*2
 return truth,target,spare,sizes,runs
def main():
 k=Path(os.environ['RK_SWAP_MODULES']);v,res=rg.payload();res=res[:K*B]
 with tempfile.TemporaryDirectory(prefix='rntfs-fwindow-')as tmp:
  z=Path(tmp);src=z/'module';fw.build(src);ko=rg.base.build(src,k);digest=hashlib.sha256(ko).hexdigest()
  stock=(rg.HERE.parent/'ownership-swap'/'guest_native_init.c').read_text().replace('st.st_size==16777216&&st.st_size==ref.st_size','st.st_size==(!strcmp(native,"/mnt/stream.bin")?16777216:262144)&&st.st_size==ref.st_size').replace('int j=0;j<256;j++','off_t j=0;j<st.st_size/65536;j++')
  def exe(t,name,source):
   c=t/(name+'.c');e=t/name;c.write_text(source);sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',c,'-o',e],check=True);return e.read_bytes()
  native=exe(z,'stock',stock)
  for split,shape in [(False,0),(True,1)]:
   t=z/str(shape);t.mkdir();f=fw.prepare(t,split,v,res,shape);img=f['image'];seed=img.read_bytes()
   a,b=[row[0] for row in f['origins'][0][1:]]
   jobs=[[a-16,a+16],[b-16],[b-16],[a-16],[a-8,b-16],[4032]]
   truth,target,scratch,sizes,runs=snapshot(f,seed,v[0],res,jobs);bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
   base=(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0];body=(D/'pid1.c').read_text().replace('FIRST',str(a)).replace('SECOND',str(b))
   pin=hashlib.sha256(fw.e.profile(f)).digest()
   rd=t/'init.gz';rd.write_bytes(rg.typed.newc([('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe(t,'guest',base+body),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,pin,0,0),('expected-0',0o100400,v[0],0,0)]))
   stockrd=rg.typed.native_init(t,k,native,[target,scratch])
   with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
    fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,img,rd)
    assert 'FRAGMENTED_WINDOW_WIDE=PASS' in log and log.count('NATIVE_ENROLLMENT_LOOKUP ino=')>=4
    assert log.count('FW_ACK ')==6 and list(map(int,re.findall(r'RANGE_DATA pages=(\d+)',log)))==sizes
    raw=img.read_bytes()
    if raw!=truth:
     off=next(i for i,(x,y) in enumerate(zip(raw,truth))if x!=y);raise AssertionError(('whole-volume',off,raw[off:off+16].hex(),truth[off:off+16].hex()))
    for path,data in [('stream.bin',target),('lab-reserved.bin',scratch),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+path)==data
    rg.base.runvm(k,img,stockrd,readonly=True);assert img.read_bytes()==truth
   print('FRAGMENTED_WINDOW_HANDOFF '+json.dumps(dict(split=split,origin=f['origins'],decision_pages=sizes,native_run_counts=runs,fsync=6,pwrite_128KiB=8,volume_sha256=hashlib.sha256(raw).hexdigest(),module_sha256=digest,pin=pin.hex(),entire_volume_exact=True)),flush=True)
if __name__=='__main__':main()
