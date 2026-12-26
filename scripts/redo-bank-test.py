#!/usr/bin/env python3
"""Actual strict two-bank selector: private regular synthetic QEMU images only."""
import argparse,importlib.util,os,pathlib,re,struct,tempfile
import run as vm
def load(name):
 p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
a=load('redo-epoch-multiowner-test');m2=a.m2;frag=a.frag
B=4096;MAX=32;SIZE=MAX*B;J=274*B;MAGIC=b'RNTFBK02';DESC=b'RNTFBD02'
BASE=pathlib.Path.home()/'projects'
SRC=BASE/'rust-ntfs-kernel-redo/tmp/redo-bench-suite-2r3xgr9j'
MULTI=BASE/'rust-ntfs-kernel-epoch-multiowner/tmp/redo-multiowner-suite-r2skah6q/seed-32/volume.img'
MSHA='45d9857a8eb72517ad7af3a618ac019e5688a2f2d754b8707c0c29e31203866e'
OLD=vm.TMP/'bank-old-v1.ko';OLD_SHA='231d05cebe07f0052ae1c02e9077b1e90750b4859749e3350cb2ced63c044632'
TBL=[]
for v in range(256):
 for _ in range(8):v=(v>>1)^(0x82f63b78 if v&1 else 0)
 TBL.append(v)
def crc(data):
 c=0xffffffff
 for b in data:c=(c>>8)^TBL[(c^b)&255]
 return c^0xffffffff
def u64(b,p):return struct.unpack_from('<Q',b,p)[0]
def u32(b,p):return struct.unpack_from('<I',b,p)[0]
def dpos(base,slot):return base+(2+33*slot)*B
def bankpos(base,slot):return dpos(base,slot)+B
def sealed(b,magic):return b[:8]==magic and crc(b[:-4])==u32(b,B-4)
def identity(b,magic,info):
 _,seed,base,owners,old=info
 assert b[:8]==magic and u32(b,8)==2 and not any(b[12:16])
 assert u64(b,16)==base and u64(b,24)==J and u64(b,32)<=len(seed) and not any(b[58:64])
 # NTFS boot volume serial and exact reserved MFT owner identity.
 text=vm.run("ntfsinfo","-F","/"+m2.JNAME,info[0],capture_output=True,text=True).stdout
 assert u64(b,40)==u64(seed,72) and u64(b,48)==int(re.search(r"Dumping Inode (\d+)",text)[1]) and struct.unpack_from("<H",b,56)[0]==int(re.search(r"MFT Record Seq\. Numb\.:\s*(\d+)",text)[1])
def selected(raw,info,want=None,gen=None,clean=False):
 _,seed,base,owners,_=info;ws=[]
 for slot in (0,1):
  b=raw[base+slot*B:base+(slot+1)*B]
  if not sealed(b,MAGIC):continue
  identity(b,MAGIC,info);g,sl,dp,bp=struct.unpack_from('<QQQQ',b,64);active,check=struct.unpack_from('<II',b,96)
  assert sl==slot and (g-1)%2==slot and dp==dpos(base,slot) and bp==bankpos(base,slot)
  assert active in (0,1) and (active or check==0) and not any(b[104:B-4])
  ws.append((g,slot,active,check))
 assert ws and (len(ws)==1 or abs(ws[0][0]-ws[1][0])==1)
 g,slot,active,check=max(ws)
 if gen is not None:assert g==gen,(g,gen)
 if clean:assert active==0
 if want is not None:
  assert active
  d=raw[dpos(base,slot):dpos(base,slot)+B];assert sealed(d,DESC) and u32(d,B-4)==check;identity(d,DESC,info)
  assert struct.unpack_from('<QQQQ',d,64)==(g,slot,dpos(base,slot),bankpos(base,slot))
  owner,seq,ds,_=owners[a.A];assert struct.unpack_from('<QQQQI',d,96)==(owner,seq,0,SIZE,MAX)
  assert not any(d[132:144]) and not any(d[144+16*MAX:B-4])
  for i,t in enumerate(ds):
   payload=raw[bankpos(base,slot)+i*B:bankpos(base,slot)+(i+1)*B]
   assert struct.unpack_from('<QII',d,144+16*i)==(t,crc(payload),0) and payload==want[i*B:(i+1)*B]
 assert not any(raw[base+68*B:base+J])
 return g,slot,active,check
def pattern(step):return bytes((i*17+(i>>7)+step*13)%251+1 for i in range(SIZE))
def partial(data):
 out=bytearray(data);out[B-7:2*B+10]=b'\x5e'*(B+17);return bytes(out)
def data_for(info,first):
 out=dict(info[4]);out[a.A]=first;return out
def exact(info,img,first,mixed=False):
 p,seed,base,owners,old=info;raw=img.read_bytes()
 if mixed:
  current=a.raw_data(raw,owners[a.A])
  for i in range(MAX):assert current[i*B:(i+1)*B] in (old[a.A][i*B:(i+1)*B],first[i*B:(i+1)*B])
  first=current
 a.exact_data(seed,raw,base,owners,data_for(info,first))
 for name,owner in owners.items():assert a.owner(img,name)==owner
 assert m2.mapping(img,m2.JNAME)==[(0,base,J)]
 return raw
def source(layout=32,multi=False):
 p=MULTI if multi else SRC/f'seed-{layout}'/'volume.img';sha=MSHA if multi else a.SOURCE_SHA[layout]
 assert vm.sha(vm.regular(p))==sha;seed=p.read_bytes()
 n=a.NAMES if multi else (a.A,);owners={name:a.owner(p,name) for name in n};old={name:a.OLD[name] for name in n}
 assert len(owners[a.A][3])==layout
 for name in n:assert a.raw_data(seed,owners[name])==old[name]
 if multi:assert set(owners[a.A][2]).isdisjoint(owners[a.C][2])
 jr=m2.mapping(p,m2.JNAME);base=jr[0][1];assert jr==[(0,base,J)] and not any(seed[base:base+J])
 return p,seed,base,owners,old
def trace(s,label='BANK_TRACE'):
 t=s.split(label+'_BEGIN')[1].split(label+'_END')[0]
 fs=[(m.start(),int(m[1])) for m in re.finditer(r'block_rq_complete: \d+,\d+ F\w* \(\) \d+ \+ 0 .*?\[(-?\d+)\]',t)]
 ws=[(m.start(),*map(int,m.groups())) for m in re.finditer(r'block_rq_complete: \d+,\d+ W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t) if int(m[2])]
 return fs,ws
def sectors(off,n=1):return set(range(off//512,off//512+8*n))
def phases(base,slot):return [sectors(dpos(base,slot),33),sectors(base+slot*B)]
def phase_trace(s,sets,status,label='BANK_TRACE'):
 fs,ws=trace(s,label);assert [x[1] for x in fs]==status
 actual=[set() for _ in sets]
 for at,sec,n,e in ws:
  i=sum(x[0]<at for x in fs);v=set(range(sec,sec+n));assert not e and i<len(actual) and not actual[i]&v;(actual[i]).update(v)
 assert actual==sets,(list(map(len,actual)),list(map(len,sets)),status)
 print('actual trace',label,'sectors',list(map(len,actual)),'FF',status,flush=True)
def fault(path,kind,sector=0):
 # The regular anchor is already initialized. First full transaction
 # completes before second attempt. Only exact ordinary guest I/O events.
 if kind in ('payload','marker','home'):
  txt=f'[inject-error]\nevent = "write_aio"\niotype = "write"\nsector = "{sector}"\nerrno = "5"\nonce = "on"\nimmediately = "on"\n'
 else:
  target={'preflush':6,'postflush':8,'clean-marker':11,'clean-flush':12}[kind]
  txt=''.join(f'[set-state]\nevent = "{event}"\nstate = "{state}"\nnew_state = "{state+1}"\n' for state,event in enumerate(('write_aio','flush_to_disk')*6,1) if state<target)
  event='write_aio' if kind=='clean-marker' else 'flush_to_disk'
  txt+=f'[inject-error]\nevent = "{event}"\niotype = "{"write" if kind=="clean-marker" else "flush"}"\nstate = "{target}"\nerrno = "5"\nonce = "on"\nimmediately = "on"\n'
  if kind=='clean-marker':txt+=f'sector = "{sector}"\n'
 vm.exclusive(path,data=txt.encode())
def mutate(img,off,reseal=False):
 path=vm.regular(img);before=path.read_bytes();assert off>=0 and off+1<len(before)
 with path.open('r+b') as f:
  f.seek(off);f.write(bytes([before[off]^1]))
  if reseal:
   pos=off&~(B-1);f.seek(pos);b=f.read(B-4);f.write(struct.pack('<I',crc(b)))
 return vm.sha(path)
def main():
 assert os.geteuid()!=0;arg=argparse.ArgumentParser();arg.add_argument('--layout',type=int,choices=(1,32),default=32);arg.add_argument('--resume',type=pathlib.Path);arg.add_argument('--smoke',action='store_true');o=arg.parse_args();os.chdir(vm.ROOT);frag.guard()
 module=vm.sha(vm.ROOT/'rust_ntfs.ko');assert vm.sha(vm.regular(OLD))==OLD_SHA
 pre=f'redo-bank-v2-suite-{o.layout}-'
 if o.resume:
  root=o.resume.resolve();assert root.parent==vm.TMP.resolve() and root.name.startswith(pre)
 else:root=pathlib.Path(tempfile.mkdtemp(prefix=pre,dir=vm.TMP))
 print('PRIVATE_BANK_SUITE',root,'SHA',module,flush=True)
 single=source(o.layout);multi=source(32,True)
 def stage(tag,info,mode,src=None,cut=False,fault_spec=None,old=False):
  d=root/tag;kind='redo-bank-'+mode
  if o.resume and d.exists():
   log=d/(mode+'.log');img=vm.regular(d/'volume.img');s=vm.regular(log).read_text()
   assert ('REDO_BANK_CUT_READY' if cut else 'REDO_BANK_GUEST=PASS') in s,s[-3000:]
   assert vm.sha(vm.regular(d/'root'/'rust_ntfs.ko'))==(OLD_SHA if old else module)
   return img,s
  img=m2.clone(root,tag,info[0] if src is None else src);cfg=None
  if fault_spec:cfg=d/'fault.conf';fault(cfg,*fault_spec)
  arc=vm.initramfs(kind,d,OLD if old else None);assert vm.sha(d/'root'/'rust_ntfs.ko')==(OLD_SHA if old else module)
  log=d/(mode+'.log');vm.qemu(arc,[img],log,writable=True,cut_marker='REDO_BANK_CUT_READY' if cut else None,fault_config=cfg)
  s=log.read_text();assert ('REDO_BANK_CUT_READY' if cut else 'REDO_BANK_GUEST=PASS') in s,s[-4000:];vm.persist(log,kind);return img,s
 b=single[2];orig=single[4][a.A];i,s=stage('init',single,'init');raw=exact(single,i,orig);selected(raw,single,gen=2,clean=True)
 def recover(tag,img,mode,want):
  rec,s=stage(tag,single,mode,img);r=exact(single,rec,want);selected(r,single,clean=True);return rec
 # Basic strict ACK and partial crossing + actual final clean and independent native.
 img,s=stage('cut',single,'cut',i,True);raw=exact(single,img,orig);selected(raw,single,pattern(2),4);phase_trace(s,phases(b,0)+phases(b,1),[0]*4)
 rec=recover('cut-recover',img,'recover-new',pattern(2))
 if o.smoke:print('BANK_V2_SMOKE=PASS',root,flush=True);return
 img2,s=stage('partial-cut',single,'partial-cut',i,True);raw=exact(single,img2,orig);selected(raw,single,partial(pattern(1)),4);phase_trace(s,phases(b,0)+phases(b,1),[0]*4)
 recover('partial-recover',img2,'recover-partial',partial(pattern(1)))
 if o.layout==32:
  m,_=stage('multi-init',multi,'init');raw=exact(multi,m,multi[4][a.A]);selected(raw,multi,gen=2,clean=True)
  c,s=stage('clean',multi,'clean',m);raw=exact(multi,c,partial(pattern(40)));selected(raw,multi,gen=45,clean=True)
  assert 'RNTFS_REDO_BANK commits=42 payload_blocks=1344 clean=1' in s
  print('actual 42 full/partial publications, one final clean, other owner refused',flush=True)
 # Cold corruption controls. Test copies, not retained source cut.
 for label,offset,reseal,bad in [('selected-data',bankpos(b,1)+13,False,True),('selected-descriptor',dpos(b,1)+144,False,True),('descriptor-resealed',dpos(b,1)+144,True,True),('stale-data',bankpos(b,0)+13,False,False),('stale-descriptor',dpos(b,0)+144,False,False)]:
  tag='mutation-'+label
  if o.resume and (root/tag).exists():mut=vm.regular(root/tag/'volume.img');sha=vm.sha(mut)
  else:mut=m2.clone(root,tag,img);sha=mutate(mut,offset,reseal)
  if bad:
   rejected,_=stage(label+'-reject',single,'reject',mut);assert vm.sha(rejected)==sha
   print(label,'independent selected selector survives, reject without writes',flush=True)
  else:recover(label+'-recover',mut,'recover-new',pattern(2));assert vm.sha(mut)==sha
 # Reciprocal format refusal and native clean external overwrite followed by no stale replay.
 old,_=stage('old-format',single,'old-prep',old=True);oldsha=vm.sha(old)
 bad,_=stage('old-format-reject',single,'reject',old);assert vm.sha(bad)==oldsha
 bad,_=stage('bank-format-old-reject',single,'old-reject',img,old=True);assert vm.sha(bad)==vm.sha(img)
 rewritten,_=stage('native-rewrite',single,'native-rewrite',rec)
 assert a.raw_data(rewritten.read_bytes(),single[3][a.A])==pattern(3)
 recovered,_=stage('native-rewrite-reopen',single,'recover-step3',rewritten);assert vm.sha(recovered)==vm.sha(rewritten)
 for label,off in [('payload',dpos(b,1)),('marker',b+B),('preflush',0),('postflush',0)]:
  fp=(label,off//512) if off else (label,0)
  t,s=stage(label+'-fail',single,label+'-fail',i,True,fp);raw=exact(single,t,orig);fs,ws=trace(s);status=[x[1] for x in fs]
  if label=='postflush':
   phase_trace(s,phases(b,0)+phases(b,1),[0,0,0,-5]);selected(raw,single,pattern(2),4)
   recover(label+'-recover',t,'recover-new',pattern(2))
  else:
   selected(raw,single,pattern(1),3);recover(label+'-recover',t,'recover-prior',pattern(1))
   assert status=={'payload':[0,0],'marker':[0,0,0],'preflush':[0,0,-5]}[label],(label,status)
   if off:assert any(sec<=off//512<sec+n and err==-5 for _,sec,n,err in ws)
  print('actual second append',label,'FF',status,flush=True)
 t,s=stage('warm',single,'warm',i,False,('postflush',0));raw=exact(single,t,pattern(2));selected(raw,single,gen=5,clean=True)
 phase_trace(s,phases(b,0)+phases(b,1),[0,0,0,-5]);fs,ws=trace(s,'WARM_TRACE');assert fs and ws and fs[0][1]==0 and fs[0][0]<min(x[0] for x in ws)
 for label,offset in [('home',single[3][a.A][2][0]),('clean-marker',b),('clean-flush',0)]:
  fp=(label,offset//512) if offset else (label,0)
  t,s=stage(label+'-fail',single,label+'-fail',i,True,fp);raw=exact(single,t,pattern(2),mixed=label=='home');fs,ws=trace(s);status=[x[1] for x in fs]
  if label=='clean-flush':
   assert status[-1]==-5
   selected(raw,single,clean=True)
  else:
   selected(raw,single,pattern(2),4);assert any(sec<=offset//512<sec+n and err==-5 for _,sec,n,err in ws)
  recover(label+'-recover',t,'recover-new',pattern(2))
  print('actual final drain',label,'FF',status,flush=True)
 t,s=stage('warm-clean',single,'warm-clean',i,False,('clean-flush',0));raw=exact(single,t,pattern(3));selected(raw,single,gen=7,clean=True)
 fs,ws=trace(s,'WARM_TRACE');assert fs and fs[0][1]==0 and (not ws or fs[0][0]<min(x[0] for x in ws))
 assert vm.sha(single[0])==a.SOURCE_SHA[o.layout] and vm.sha(multi[0])==MSHA and vm.sha(vm.ROOT/'rust_ntfs.ko')==module
 print('BANK_V2_SUITE=PASS',root,flush=True)
if __name__=='__main__':main()
