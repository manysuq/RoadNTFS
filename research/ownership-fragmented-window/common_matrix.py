#!/usr/bin/env python3
"""Compare typed S, generic v4 F and stock ntfs3 on the same target and owners.
Never accepts an image or block device. The external F *source* is pinned."""
from pathlib import Path
import tempfile,hashlib,os,re,fcntl,json,subprocess as sp,sys
import stamped_stream as st
fw=st.fw;rg=fw.rg;nt=fw.nt;B=4096
PIN='d2d4fb34d9c3842d5d2cc3205a433222dd5fbb38'
FLAGS='experimental_redo_epoch,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_packed,experimental_redo_buffered,experimental_redo_buffered_arena'
def allocation(image,ref):
 info=nt.cli('ntfsinfo','-F','/'+ref,str(image)).decode();ino=int(re.search(r'Dumping Inode (\d+)',info)[1]);raw=image.read_bytes()
 start=nt.get(raw,48,'Q')*B;basis=nt.data(nt.rec_decode(raw[start:start+1024],512))[3]
 off=nt.mapstart(basis,ino*1024,1024,B);rec=nt.rec_decode(raw[off:off+1024],512)
 ap,_,_,runs=nt.data(rec)
 return dict(ino=ino,seq=nt.get(rec,16,'H'),size=nt.get(rec,ap+48,'Q'),runs=runs)
def logical(narrow,original,spare,origins):
 tids=list(range(len(original)//B));qids=list(range(len(tids),len(tids)+len(spare)//B))
 want=bytearray(original);other=bytearray(spare)
 if narrow: rows=[(61+e*4,4,e)for e in range(64)]
 else: rows=[(e*32,32,e)for e in range(128)]
 step=1 if narrow else 8
 for at in range(0,len(rows),step):
  x=rows[at][0];pages=sum(row[1] for row in rows[at:at+step]);end=x+pages
  other[:pages*B]=want[x*B:end*B];tids[x:end],qids[:pages]=qids[:pages],tids[x:end]
  for index,n,e in rows[at:at+step]:
   for j in range(n):
    v=index+j
    pat=bytes(((e*61+i*11+j*17) if narrow else (e*61+j*37+i*11))&255 for i in range(256))
    want[v*B:v*B+B]=pat*16
 lcn=st.flatten(origins[0])+st.flatten(origins[1]);return bytes(want),bytes(other),[st.compact([lcn[i]for i in ids])for ids in (tids,qids)]
def main(smoke=False):
 assert __debug__ and os.geteuid()!=0
 froot=Path(os.environ['ROADNTFS_V4_CHECKOUT']).resolve();assert sp.check_output(['git','-C',str(froot),'rev-parse','HEAD'],text=True).strip()==PIN
 assert not sp.check_output(['git','-C',str(froot),'status','--porcelain','--untracked-files=no'])
 k=Path(os.environ['RK_SWAP_MODULES']);v,res=rg.payload();res=res[:256*B]
 with tempfile.TemporaryDirectory(prefix='rntfs-common-s-f-stock-')as tmp:
  z=Path(tmp);t=z/'media';t.mkdir();f=st.plain.prep(t,True,v,res,1,comparison_arena=True);img=f['image']
  original,pin=st.arm(t,f,img.read_bytes(),st.stamped);img.write_bytes(original);before=st.native_records(original,f['ids'])
  native=st.stock_init(z);arena=allocation(img,'.rustntfs-standby');assert arena['size']==4120*B
  bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
  guest=st.cc(z,'same_pid',(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+'\n#define GENERIC_FLAGS "'+FLAGS+'"\n'+(fw.D/'common_write.c').read_text())
  osrc=z/'s-src';st.stamped.build(osrc);s_ko=rg.base.build(osrc,k)
  asrc=z/'f-src';sp.run([sys.executable,'-c','from pathlib import Path;import sys,v4;v4.setup(Path(sys.argv[1]))',str(asrc)],cwd=froot/'research/cohort-native-times',check=True)
  f_ko=rg.base.build(asrc,k);stockfiles=[]
  for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):stockfiles.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
  def rd(name,mode,markers=()):
   entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,guest,0,0)]
   if mode=='stock':entries+=stockfiles
   elif mode=='S':entries.extend([('rust_ntfs.ko',0o100400,s_ko,0,0),('roadntfs-test-pin',0o100400,pin,0,0)])
   else:entries.extend([('rust_ntfs.ko',0o100400,f_ko,0,0),('generic',0o100400,b'1',0,0)])
   for mark in markers:entries.append((mark,0o100400,b'1',0,0))
   dst=z/(name+'.gz');dst.write_bytes(rg.typed.newc(entries));return dst
  phys=allocation(img,'stream.bin'),allocation(img,'lab-reserved.bin')
  with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
   fcntl.flock(lk,fcntl.LOCK_EX);rg.base.runvm(k,img,rd('rename','stock',['rename']));assert allocation(img,'.rustntfs-journal')==arena
   assert all(allocation(img,name)==start for name,start in zip(['stream.bin','lab-reserved.bin'],phys))
   rg.base.runvm(k,img,rd('activate','F',['initialise']));generic=img.read_bytes()
   assert allocation(img,'.rustntfs-journal')==arena and st.native_records(generic,f['ids'])==before
   assert nt.cli('ntfscat',str(img),'/$Bitmap')==bitmap
   for name,want in [('stream.bin',v[0]),('lab-reserved.bin',res)]:assert nt.cli('ntfscat',str(img),'/'+name)==want
  seedhash=[hashlib.sha256(q).hexdigest()for q in (original,generic)]
  print('COMMON_SEED '+json.dumps(dict(sha256=seedhash,arena=arena,target=phys[0],reserve=phys[1])),flush=True)
  reslist=[];order=['S','F','stock']
  for narrow in (False,True):
   roots={m:rd(m+str(narrow),m,['narrow']if narrow else [])for m in order};target,scratch,maps=logical(narrow,v[0],res,f['origins'])
   rounds=1 if smoke else 3
   with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
    fcntl.flock(lk,fcntl.LOCK_EX)
    for trial in range(rounds):
     for mode in order[trial:]+order[:trial]:
      img.write_bytes(generic if mode=='F'else original);log=rg.base.runvm(k,img,roots[mode])
      m=re.search(r'COMMON_RESULT ([^\r\n]+)',log);assert m
      timing={k:int(v)for k,v in re.findall(r'(\w+)=(\d+)',m[1])}
      fs=list(map(int,re.findall(r'(?m)^FS \d+ (\d+)',log)));pws=list(map(int,re.findall(r'(?m)^PW \d+ (\d+)',log)));assert len(fs)==(64 if narrow else 16)and len(pws)==(64 if narrow else 128)
      m=re.search(r'LIVE_SI (\d+) (\d+) (\d+) (\d+)',log);ls=list(map(int,m.groups()));times=(st.ticks(ls[:2]),st.ticks(ls[2:]))
      raw=img.read_bytes();now=st.native_records(raw,f['ids']);assert now[0][1][1:3]==times and all(a!=b for a,b in zip(times,before[0][1][1:3]))
      assert now[0][1][0]==before[0][1][0] and now[0][1][3]==before[0][1][3] and now[1][1]==before[1][1]
      assert [x[0]for x in now]==(maps if mode=='S'else [x[0]for x in before]);expected_scratch=scratch if mode=='S'else res
      for name,want in [('stream.bin',target),('lab-reserved.bin',expected_scratch),('$Bitmap',bitmap)]: assert nt.cli('ntfscat',str(img),'/'+name)==want
      if trial==rounds-1 and mode!='stock':
       nr=rg.typed.native_init(z,k,native,[target,expected_scratch]);rg.base.runvm(k,img,nr,readonly=True);assert img.read_bytes()==raw
      rec=dict(profile='64x16K'if narrow else '128x128K',driver=mode,trial=trial+1,**timing,fsync_ns=fs,pwrite_ns=pws,mtime_100ns=times[0],ctime_100ns=times[1]);reslist.append(rec)
      print('COMMON_ROW '+json.dumps({k:v for k,v in rec.items()if k not in ('fsync_ns','pwrite_ns')}),flush=True)
  print('COMMON_MATRIX '+json.dumps(dict(f_sha=PIN,ko_sha=[hashlib.sha256(q).hexdigest()for q in (s_ko,f_ko)],seeds=seedhash,preallocation=arena,target=phys[0],reserve=phys[1],results=reslist)),flush=True)
if __name__=='__main__':main(sys.argv[1:]==['smoke'])
