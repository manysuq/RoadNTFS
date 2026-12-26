#!/usr/bin/env python3
"""Actual bounded wide WB, short copy, full pool wait/cut/EIO and old v1
reader/native restoration on own regular synthetic stream image. No host devices."""
import argparse,importlib.util,os,pathlib,re,tempfile
import run as vm
def load(name):
 p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
stream=load('packed-buffered-stream');m2=stream.m2;pck=stream.pck;a=stream.a;B=4096;PART=32*B;SIZE=128*PART
seed=vm.TMP/'packed-buffered-stream-seed-control'/'volume.img';SEED_SHA='833df24acffe7c7b28e6571eb35de8373b4b2a401675e1370a7cdbbba9edfa64'
OLD=vm.TMP/'packed-buffered-old-v1.ko';OLD_SHA='231d05cebe07f0052ae1c02e9077b1e90750b4859749e3350cb2ced63c044632'
CAP={'wide':128,'max':256,'fast':32}
def data(at,len_,step):return bytes((37*i+(i>>7)+step*19+11)%251+1 for i in range(at,at+len_))
def desired(old,ranges):
 out=bytearray(old)
 for at,len_,step in ranges:out[at:at+len_]=data(at,len_,step)
 return bytes(out)
def trace(s):
 t=s.split('WIDE_TRACE_BEGIN',1)[1].split('WIDE_TRACE_END',1)[0];fs=[(m.start(),int(m[1])) for m in re.finditer(r'block_rq_complete: \d+,\d+ F\w* \(\) \d+ \+ 0 .*?\[(-?\d+)\]',t)];ws=[]
 for m in re.finditer(r'block_rq_complete: \d+,\d+ W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t):
  p,n,e=map(int,m.groups())
  if not n:assert p==0 and any(at<m.start() and q==e for at,q in fs);continue
  ws.append((m.start(),p,n,e))
 return t,fs,ws
def sec(off,n=1):return set(range(off//512,off//512+8*n))
def phases(base,epoch,cursor,cap):
 headers=(128+40*(cap//32)+16*cap+B-1)//B;total=cap+headers
 pool=set().union(*(sec(pck.payload(base,cursor+i)) for i in range(total)))
 return [pool,sec(pck.marker(base,epoch))]
def check_phases(s,sets):
 t,fs,ws=trace(s);assert [v for _,v in fs]==[0]*len(sets),t;seen=[set() for _ in sets]
 for at,p,n,err in ws:
  i=sum(x<at for x,_ in fs);cur=set(range(p,p+n));assert not err and i<len(sets) and not seen[i]&cur and cur<=sets[i],t;seen[i]|=cur
 assert seen==sets,(list(map(len,seen)),list(map(len,sets)));print('actual phase sectors',list(map(len,seen)),'FF0'*len(seen),flush=True)
def check_cert(raw,base,owner,ep,first,cursor,cap,off,want):
 n=cap//32;headers=(128+40*n+16*cap+B-1)//B;c=pck.cert(raw,base,ep);assert c[:7]==(ep,first,cursor,n,cap,headers,cap+headers),c[:7]
 for i,(ino,seq,pos,length,plan,bytes_) in enumerate(c[7]):
  start=off+i*PART;assert (ino,seq,pos,length,plan,bytes_)==(owner[0],owner[1],start,PART,list(owner[2][start//B:start//B+32]),want[start:start+PART]),(ep,i)

def main():
 p=argparse.ArgumentParser();p.add_argument('--delayed',action='store_true');p.add_argument('--resume',type=pathlib.Path);o=p.parse_args();assert os.geteuid()!=0;os.chdir(vm.ROOT);stream.frag.guard();assert vm.sha(vm.regular(seed))==SEED_SHA and vm.sha(vm.regular(OLD))==OLD_SHA
 module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes();assert (b'RNTFS_TEST_PACKED_BUFFERED_HOME_CAPTURE' in mod)==o.delayed
 prefix='redo-buffered-wide-'+('delayed-' if o.delayed else 'normal-')+'suite-'
 if o.resume:root=o.resume.resolve();assert root.parent==vm.TMP.resolve() and root.name.startswith(prefix) and root.is_dir()
 else:root=pathlib.Path(tempfile.mkdtemp(prefix=prefix,dir=vm.TMP))
 rawseed=seed.read_bytes();owner=stream.owner(seed);old=a.raw_data(rawseed,owner);jr=m2.mapping(seed,m2.JNAME);base=jr[0][1];assert jr==[(0,base,m2.JLEN)] and not any(rawseed[base:base+m2.JLEN]);print('PRIVATE_WIDE_SUITE',root,'SHA',module,flush=True)
 def stage(policy,tag,mode,source=None,cut=False,fault=None,prior=False,read_fault=None):
  d=root/(policy+'-'+tag);kind='redo-buffered-wide-'+policy+'-'+mode;log=d/(mode+'.log');cfg=None
  if o.resume and d.exists():
   img=vm.regular(d/'volume.img');assert vm.sha(vm.regular(d/'root'/'rust_ntfs.ko'))==(OLD_SHA if prior else module);s=vm.regular(log).read_text();assert ('BUFFERED_WIDE_CUT_READY' if cut else 'BUFFERED_WIDE_GUEST=PASS') in s,s[-3000:];print('recheck preserved exact fixture',policy,tag,flush=True);return img,s
  img=m2.clone(root,policy+'-'+tag,seed if source is None else source)
  if fault is not None:cfg=d/'fault.conf';pck.e.conf(cfg,'payload',fault)
  if read_fault is not None:
   assert fault is None and policy=='fast' and mode=='short-read-fail';cfg=d/'fault.conf';vm.exclusive(cfg,data=f'[inject-error]\nevent = "read_aio"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{read_fault}"\n'.encode())
  arc=vm.initramfs(kind,d,OLD if prior else None);assert vm.sha(d/'root'/'rust_ntfs.ko')==(OLD_SHA if prior else module);vm.qemu(arc,[img],log,writable=True,cut_marker='BUFFERED_WIDE_CUT_READY' if cut else None,fault_config=cfg)
  s=log.read_text();assert ('BUFFERED_WIDE_CUT_READY' if cut else 'BUFFERED_WIDE_GUEST=PASS') in s,s[-3000:];vm.persist(log,kind);return img,s
 def exact(img,want,mixed=False):
  raw=img.read_bytes();cur=a.raw_data(raw,owner)
  if mixed:
   assert all(cur[i:i+B] in (old[i:i+B],want[i:i+B]) for i in range(0,SIZE,B));want=cur
  else:assert cur==want
  expected=m2.norm(rawseed,base);m2.patch(expected,owner[3],0,want);assert m2.norm(raw,base)==expected and stream.owner(img)==owner and m2.mapping(img,m2.JNAME)==jr;return raw
 def recover(policy,tag,img,mode,want,retired):
  rec,_=stage(policy,tag,mode,img,prior=True);r=exact(rec,want);assert pck.tail(r,base)[2]==retired
 def stats(s):
  m=re.search(r'RNTFS_BUFFERED calls=(\d+) bytes=(\d+) wb_epochs=(\d+) wb_members=(\d+) wb_pages=(\d+) errors=(\d+) max_pages=(\d+) max_members=(\d+) capacity=(\d+) full_new=(\d+) short_fix=(\d+) fill_reads=(\d+)',s);assert m;return tuple(map(int,m.groups()))
 if not o.delayed:
  opt,_=stage('fast','options','options');assert pck.tail(exact(opt,old),base)[2]==0;img,s=stage('fast','short','short',opt);m=re.search(r'SHORT_COPY_RC=(-?\d+) errno=(\d+)',s);assert m;n,err=map(int,m.groups());assert n==B//2 or (n<0 and err==14);want=bytearray(old)
  if n>0:want[:n]=b'\x6a'*n
  want[2*B:3*B]=b'\x7b'*B;r=exact(img,bytes(want));st=stats(s);assert st[5]==0 and st[8]==32 and st[9]>=1 and pck.tail(r,base)[2]==st[3];print('actual guard-page ordinary pwrite',n,err,'full-new/short-fix/fills',st[9:],flush=True)
  # Demand actual short suffix RMW coverage if the generic user prefault
  # let us reach the path; otherwise retain diagnostic, test deterministic
  # copy boundary separately before claiming it.
  assert n==B//2 and st[10]==1,'short-copy suffix path not exercised'
  img,s=stage('fast','short-read-fail','short-read-fail',opt,read_fault=owner[2][0]//512);want=bytearray(old);want[2*B:3*B]=b'\x7b'*B;r=exact(img,bytes(want));st=stats(s);assert st[0]==1 and st[1]==B and st[5]==0 and st[10]==0 and st[11]>=2 and pck.tail(r,base)[2]==1
  assert 'SHORT_READ_FAIL_RC=-1 errno=5' in s;tr,fs,ws=trace(s);assert not ws and not fs,tr;reads=[tuple(map(int,m.groups())) for m in re.finditer(r'block_rq_complete: \d+,\d+ R\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',tr)];assert any(p<=owner[2][0]//512<p+n and err==-5 for p,n,err in reads),tr;print('actual suffix READ EIO before acceptance, no dirty writes/fences, old full page read and later durable write exact',flush=True)
 for policy in ('wide','max'):
  cap=CAP[policy];unit=cap*B;pref=2 if policy=='wide' else 1;plen=pref*unit;headers=(128+40*(cap//32)+16*cap+B-1)//B;stride=cap+headers;assert pref*stride==258
  opt,_=stage(policy,'options','options');assert pck.tail(exact(opt,old),base)[2]==0
  want=desired(old,[(0,unit,1)])
  if not o.delayed:
   img,s=stage(policy,'clean','clean',opt);r=exact(img,want);st=stats(s);assert st[2:11]==(1,cap//32,cap,0,cap,cap//32,cap,cap,0) and pck.tail(r,base)[2]==cap//32;print('actual normal WB capacity',policy,st,flush=True);continue
  img,s=stage(policy,'cut','cut',opt,True);r=exact(img,old);assert pck.tail(r,base)[1:4]==(0,0,0);check_cert(r,base,owner,1,1,0,cap,0,want);check_phases(s,phases(base,1,0,cap));recover(policy,'cut-recover',img,'recover-unit',want,cap//32)
  prior=desired(old,[(0,plen,1)]);both=desired(old,[(0,plen,1),(plen,unit,2)]);home=set().union(*(sec(x) for x in owner[2][:plen//B]));sets=[]
  for i in range(pref):sets+=phases(base,i+1,i*stride,cap)
  img,s=stage(policy,'pressure-cut','pressure-cut',opt,True);r=exact(img,prior);assert pck.tail(r,base)[1:4]==(pref,8,258) and 'actual full-pool writeback capacity wait' in s;check_cert(r,base,owner,pref+1,9,258,cap,plen,both);check_phases(s,sets+[home,sec(base)]+phases(base,pref+1,258,cap));recover(policy,'pressure-recover',img,'recover-both',both,8+cap//32)
  img,s=stage(policy,'pressure-fail','pressure-fail',opt,True,owner[2][0]//512);r=exact(img,prior,True);labels=re.sub(r'\[\s*\d+\.\d+\]\s*\[\s*C\d+\] Buffer I/O error on dev vda, logical block \d+, lost sync page write\n','',s);labels=re.sub(r'\[\s*\d+\.\d+\]\s*\[\s*T\d+\] rustntfs: (?:redo checkpoint|buffered DATA writeback) failed \(-5\); explicit recovery required\n','',labels);assert pck.tail(r,base)[1:4]==(0,0,0) and 'actual full-pool writeback capacity wait' in labels and 'next actual fsync EIO wakes full-pool waiter' in labels
  for i in range(pref):check_cert(r,base,owner,i+1,1+i*(cap//32),i*stride,cap,i*unit,prior)
  assert pck.cert(r,base,pref+1) is None;t,fs,ws=trace(s);assert [x[1] for x in fs]==[0]*(2*pref),t;seen=[set() for _ in sets];errors=[]
  for at,p,n,err in ws:
   i=sum(x<at for x,_ in fs);cur=set(range(p,p+n))
   if i<len(sets):assert not err and cur<=sets[i] and not seen[i]&cur;seen[i]|=cur
   else:assert cur<=home;errors.append((p,n,err))
  assert seen==sets and any(p<=owner[2][0]//512<p+n and err==-5 for p,n,err in errors);recover(policy,'pressure-fail-recover',img,'recover-prefix',prior,8)
  print('actual full-pool capacity waiter and terminal HOME EIO',policy,'all prior durable bytes restored, no late cert',flush=True)
 assert vm.sha(seed)==SEED_SHA and vm.sha(OLD)==OLD_SHA and vm.sha(vm.ROOT/'rust_ntfs.ko')==module
 print('BUFFERED_WIDE_SUITE=PASS',root,flush=True)
if __name__=='__main__':main()
