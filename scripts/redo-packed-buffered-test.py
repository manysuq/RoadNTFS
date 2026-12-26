#!/usr/bin/env python3
"""Actual pagecache acceptance, immutable WB under pressure, explicit fences,
ordinary power-loss / I/O-failure recovery; disposable synthetic images only.
"""
import argparse,importlib.util,os,pathlib,re,tempfile
import run as vm
def load(name):
 p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
pck=load('redo-packed-test');part=load('redo-packed-partial-test');q=pck.q;m2=pck.m2;a=q.a;e=q.e;B=4096;SIZE=32*B
OLD=vm.TMP/'packed-buffered-old-v1.ko';OLD_SHA='231d05cebe07f0052ae1c02e9077b1e90750b4859749e3350cb2ced63c044632'
EOF_SRC=pathlib.Path.home()/'projects/rust-ntfs-kernel-redo/tmp/redo-m2-suite-7x_9bf2w/seed/volume.img';EOF_SHA='b2af1c2e9004ac59f951ce55b690d80f4ea010fca7558b6217ddeb5a12565d6a'
def trace(s,label='BUFFER_TRACE'):
 t=s.split(label+'_BEGIN',1)[1].split(label+'_END',1)[0]
 fs=list(re.finditer(r'block_rq_complete: \d+,\d+ F\w* \(\) \d+ \+ 0 .*?\[(-?\d+)\]',t));ws=[]
 for m in re.finditer(r'block_rq_complete: \d+,\d+ W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t):
  sec,n,err=map(int,m.groups())
  if n==0:assert sec==0 and any(f.start()<m.start() and int(f.group(1))==err for f in fs);continue
  ws.append((m.start(),sec,n,err))
 return t,fs,ws
def console_labels(s):
 s=re.sub(r'\[\s*\d+\.\d+\]\s*\[\s*C\d+\] Buffer I/O error on dev vda, logical block \d+, lost sync page write\n','',s)
 return re.sub(r'\[\s*\d+\.\d+\]\s*\[\s*T\d+\] rustntfs: (?:redo checkpoint|buffered DATA writeback) failed \(-5\); explicit recovery required\n','',s)
def sectors(off,n=1):return set(range(off//512,off//512+8*n))
def phase_trace(s,sets,status,label='BUFFER_TRACE'):
 t,fs,ws=trace(s,label);assert [int(f.group(1)) for f in fs]==status,t
 groups=[set() for _ in sets]
 for at,sec,n,err in ws:
  assert not err,t;idx=sum(f.start()<at for f in fs);assert idx<len(groups),t
  cur=set(range(sec,sec+n));assert not groups[idx]&cur and cur<=sets[idx],t;groups[idx]|=cur
 assert groups==sets,t
 print('actual trace',label,'sectors',[len(v) for v in groups],'FF',status,flush=True)
def phases(base,epoch,start,data):return [sectors(pck.payload(base,start),data+1),sectors(pck.marker(base,epoch))]
def check_certs(info,raw,spec):
 # spec entries: (exact [(owner name, logical page start, pages)], exact
 # whole logical bytes after that durable epoch). Literal v1 decoder also
 # verifies every physical plan/CRC/header and certificate chain.
 _,_,base,owners,_=info;member=1;cursor=0
 for epoch,(ranges,want) in enumerate(spec,1):
  c=pck.cert(raw,base,epoch);assert c is not None;data=sum(n for _,_,n in ranges);assert c[:7]==(epoch,member,cursor,len(ranges),data,1,data+1),c[:7]
  expected={}
  for name,off,n in ranges:
   owner,seq,ds,_=owners[name];expected[(owner,off)]=(seq,n*B,list(ds[off//B:off//B+n]),want[name][off:off+n*B])
  for owner,seq,off,len_,plan,bytes_ in c[7]:assert expected.pop((owner,off))==(seq,len_,plan,bytes_)
  assert not expected;member+=len(ranges);cursor+=data+1
 for epoch in range(len(spec)+1,pck.DIR+1):assert pck.cert(raw,base,epoch) is None
 return member-1

def contents(info,kind):
 old=info[4];out={k:bytearray(v) for k,v in old.items()}
 if kind=='partial':
  return part.contents(old)
 if kind=='dsync':out[a.A][7:24]=b'\x71'*17;out[a.A][B-7:B-7+part.PART]=b'\xa1'*part.PART
 if kind in ('redirty-prior','redirty'):
  out[a.A][17:36]=b'\x41'*19
  if kind=='redirty':out[a.A][23:36]=b'\xb7'*13
 return {k:bytes(v) for k,v in out.items()}
def main():
 p=argparse.ArgumentParser();p.add_argument('--delayed',action='store_true');p.add_argument('--resume',type=pathlib.Path);o=p.parse_args();assert os.geteuid()!=0;os.chdir(vm.ROOT);q.frag.guard()
 module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes();assert (b'RNTFS_TEST_PACKED_BUFFERED_CAPTURE' in mod)==o.delayed and vm.sha(vm.regular(OLD))==OLD_SHA
 prefix='redo-packed-buffered-'+('delayed-' if o.delayed else 'normal-')+'suite-'
 if o.resume:
  root=o.resume.resolve();assert root.parent==vm.TMP.resolve() and root.name.startswith(prefix) and root.is_dir()
 else:root=pathlib.Path(tempfile.mkdtemp(prefix=prefix,dir=vm.TMP))
 info=part.source_info();src,seed,base,owners,old=info
 print('PRIVATE_BUFFERED_SUITE',root,'SHA',module,flush=True)
 def stage(tag,mode,source=None,cut=False,fault=None,prior=False):
  d=root/tag;kind='redo-packed-buffered-'+mode;log=d/(mode+'.log');cfg=None
  if o.resume and d.exists():
   img=vm.regular(d/'volume.img');assert vm.sha(vm.regular(d/'root'/'rust_ntfs.ko'))==(OLD_SHA if prior else module);s=vm.regular(log).read_text()
   assert ('PACKED_BUFFERED_CUT_READY' if cut else 'PACKED_BUFFERED_GUEST=PASS') in s,s[-3000:]
   if fault is not None:
    cfg=vm.regular(d/'fault.conf');typ,pos=fault;assert ('state = \"4\"' if typ=='postflush' else f'sector = \"{pos}\"') in cfg.read_text()
   print('recheck preserved exact fixture',tag,flush=True);return img,s
  img=m2.clone(root,tag,src if source is None else source);d=img.parent
  if fault is not None:
   cfg=d/'fault.conf';typ,pos=fault;e.conf(cfg,typ,pos)
  arc=vm.initramfs(kind,d,OLD if prior else None);assert vm.sha(d/'root'/'rust_ntfs.ko')==(OLD_SHA if prior else module)
  vm.qemu(arc,[img],log,writable=True,cut_marker='PACKED_BUFFERED_CUT_READY' if cut else None,fault_config=cfg)
  s=log.read_text();assert ('PACKED_BUFFERED_CUT_READY' if cut else 'PACKED_BUFFERED_GUEST=PASS') in s,s[-5000:];vm.persist(log,kind);return img,s
 opt,s=stage('options','options');pck.exact(info,opt,old,0)
 partial=contents(info,'partial');ranges=[(a.A,i*(SIZE//8),3) for i in range(8)]
 if not o.delayed:
  img,s=stage('close-drain','close-drain',opt);pck.exact(info,img,partial,8);assert 'wb_epochs=1 wb_members=8 wb_pages=24 errors=0' in s
  assert vm.sha(vm.regular(EOF_SRC))==EOF_SHA;before=EOF_SRC.read_bytes();runs=m2.mapping(EOF_SRC,'large.bin');jr=m2.mapping(EOF_SRC,m2.JNAME);ebase=jr[0][1];assert jr==[(0,ebase,m2.JLEN)] and not any(before[ebase:ebase+m2.JLEN]);expected=m2.norm(before,ebase)
  m2.patch(expected,runs,255123-17,b'\x55'*17);m2.patch(expected,runs,B-7,b'\x91'*part.PART)
  img,s=stage('eof-clean','eof-clean',EOF_SRC);raw=img.read_bytes();assert m2.norm(raw,ebase)==expected and m2.mapping(img,'large.bin')==runs and m2.mapping(img,m2.JNAME)==jr and pck.tail(raw,ebase)[2]==2
  assert 'wb_epochs=1 wb_members=2 wb_pages=4 errors=0' in s and vm.sha(EOF_SRC)==EOF_SHA
  print('actual buffered close+umount with no explicit fence, and native EOF slack preserved',flush=True)
 else:
  def recover(tag,img,mode,want,retired):
   rec,_=stage(tag,mode,img,prior=True);pck.exact(info,rec,want,retired)
  img,s=stage('volatile-cut','volatile-cut',opt,True);raw=img.read_bytes();assert 'ORDINARY_VISIBLE_NO_FENCE' in s and pck.tail(raw,base)[1:4]==(0,0,0);check_certs(info,raw,[]);a.exact_data(seed,raw,base,owners,old);phase_trace(s,[],[]);recover('volatile-recover',img,'recover-old',old,0)
  for mode in ('fence-cut','syncfs-cut'):
   img,s=stage(mode,mode,opt,True);raw=img.read_bytes();assert 'BUFFERED_FINAL_FENCE_ACK' in s and pck.tail(raw,base)[1:4]==(0,0,0);assert check_certs(info,raw,[(ranges,partial)])==8;a.exact_data(seed,raw,base,owners,old);phase_trace(s,phases(base,1,0,24),[0,0]);recover(mode+'-recover',img,'recover-partial',partial,8)
  dsync=contents(info,'dsync');img,s=stage('dsync-cut','dsync-cut',opt,True);raw=img.read_bytes();assert 'BUFFERED_DSYNC_DURABLE_ACK' in s and pck.tail(raw,base)[1:4]==(0,0,0);assert check_certs(info,raw,[([(a.A,0,3)],dsync)])==1;a.exact_data(seed,raw,base,owners,old);phase_trace(s,phases(base,1,0,3),[0,0]);recover('dsync-recover',img,'recover-dsync',dsync,1)
  prior=contents(info,'redirty-prior');redirty=contents(info,'redirty');img,s=stage('redirty-cut','redirty-cut',opt,True);raw=img.read_bytes();assert 'overlapping ordinary writer actually waited' in s and pck.tail(raw,base)[1:4]==(0,0,0);assert check_certs(info,raw,[([(a.A,0,1)],prior), ([(a.A,0,1)],redirty)])==2;a.exact_data(seed,raw,base,owners,old);phase_trace(s,phases(base,1,0,1)+phases(base,2,2,1),[0]*4);recover('redirty-recover',img,'recover-redirty',redirty,2)
  for label,sector in (('payload',pck.payload(base,0)//512),('marker',pck.marker(base,1)//512),('postflush',0)):
   img,s=stage(label+'-fail','fence-fail',opt,True,(label,sector));raw=img.read_bytes();t,fs,ws=trace(s);status=[int(f.group(1)) for f in fs];assert 'ordinary accepted first, actual final fsync EIO' in console_labels(s) and pck.tail(raw,base)[1:4]==(0,0,0);a.exact_data(seed,raw,base,owners,old)
   if label=='postflush':assert check_certs(info,raw,[(ranges,partial)])==8;phase_trace(s,phases(base,1,0,24),[0,-5]);recover(label+'-recover',img,'recover-partial',partial,8)
   else:
    assert check_certs(info,raw,[])==0 and any(sec<=sector<sec+n and err==-5 for _,sec,n,err in ws) and status==([] if label=='payload' else [0]),t
    if label=='payload':assert all(sec>=pck.payload(base,0)//512 for _,sec,_,_ in ws)
    else:assert set().union(*(set(range(sec,sec+n)) for at,sec,n,err in ws if at<fs[0].start() and not err))==phases(base,1,0,24)[0]
    recover(label+'-recover',img,'recover-old',old,0)
   print('actual accepted ordinary then failed fence',label,'FF',status,flush=True)
  for label,sector in (('worker',owners[a.A][2][0]//512),('tail',base//512)):
   img,s=stage(label+'-fail',label+'-fail',opt,True,(label,sector));raw=img.read_bytes();t,fs,ws=trace(s);assert 'BUFFERED_FINAL_FENCE_ACK' in s and 'actual post-ACK checkpoint EIO' in console_labels(s) and 'cached read now latches EIO' in s and 'later fsync latches EIO' in s and any(sec<=sector<sec+n and err==-5 for _,sec,n,err in ws),t
   assert pck.tail(raw,base)[1:4]==(0,0,0) and check_certs(info,raw,[(ranges,partial)])==8
   if label=='tail':a.exact_data(seed,raw,base,owners,partial)
   else:part.mixed(info,img,partial)
   recover(label+'-recover',img,'recover-partial',partial,8)
   print('actual post-fence HOME/tail error',label,'exact recovery',flush=True)
  img,s=stage('warm','warm',opt,False,('postflush',0));pck.exact(info,img,partial,8);phase_trace(s,phases(base,1,0,24),[0,-5]);t,fs,ws=trace(s,'WARM_TRACE');assert fs and ws and int(fs[0].group(1))==0 and all(fs[0].start()<at for at,_,_,_ in ws),t
  print('actual same-device warm certificate guard FF before HOME',flush=True)
 assert vm.sha(src)==part.SINGLE_SHA and vm.sha(vm.ROOT/'rust_ntfs.ko')==module and vm.sha(OLD)==OLD_SHA
 print('PACKED_BUFFERED_SUITE=PASS',root,flush=True)
if __name__=='__main__':main()
