#!/usr/bin/env python3
"""Inject one midpoint block-layer EIO on WAL/HOME in isolated QEMU only."""
import argparse,hashlib,importlib.util,json,os,pathlib,re,struct,tempfile
import run as vm
sp=importlib.util.spec_from_file_location('wire',pathlib.Path(__file__).with_name('arena-cloud-probe.py'));w=importlib.util.module_from_spec(sp);sp.loader.exec_module(w)
p=argparse.ArgumentParser();p.add_argument('seed',type=pathlib.Path);a=p.parse_args()
if os.geteuid()==0 or not __debug__:raise RuntimeError('unprivileged asserted gate')
src=vm.regular(a.seed.resolve());assert src.name=='volume.img' and src.parent.parent==vm.TMP.resolve() and src.parent.name.startswith('arena-native-seed-')
info=json.loads((src.parent/'identity.json').read_text());assert vm.sha(src)==info['seed_sha']
seed=src.read_bytes();base=info['anchor_base'];B=4096;assert info['anchor_bytes']==4116*B
runs=w.seedmod.m2.mapping(src,'stream.bin');assert len(runs)==1 and runs[0][2]==16<<20
home=runs[0][1];want=w.expected();old=seed[home:home+len(want)]
assert hashlib.sha256(old).hexdigest()==info['stream_logical_sha']
os.environ['RNTFS_ARENA_VARIANT']='io'
for mode,where,marker in (('logfail',base+20*B,'ARENA_LOG_EIO_CUT'),('homefail',home,'ARENA_HOME_EIO_CUT')):
 d=pathlib.Path(tempfile.mkdtemp(prefix='arena-private-'+mode+'-',dir=vm.TMP));img=vm.clone(src,d/'volume.img');f=d/'fault.conf'
 # Select the first sector of an interior 512 KiB DATA BIO; marker, primary
 # NTFS metadata and the bystander file receive no injected error.
 sector=(where+8*1024*1024)//512
 vm.exclusive(f,data=(f'[inject-error]\nevent = "write_aio"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{sector}"\n').encode())
 arc=vm.initramfs('arena-cloud-'+mode,d);log=d/'serial.log';vm.qemu(arc,[img],log,writable=True,cut_marker=marker,fault_config=f)
 s=log.read_text();assert marker in s
 raw=img.read_bytes();assert all(raw[pos:pos+n]==seed[pos:pos+n] for v,pos,n in info['tail_runs'])
 if mode=='logfail':
  assert 'ARENA_LOG_EIO rc=-1 errno=5' in s and raw[home:home+len(old)]==old
  for slot,gen in ((0,1),(1,2)):
   ctl=raw[base+slot*B:base+(slot+1)*B];assert ctl[:8]==b'RNTFAS01'
   assert struct.unpack_from('<QIIII',ctl,64)==(gen,0,0,0,0)
   assert struct.unpack_from('<I',ctl,B-4)[0]==w.crc32c(ctl[:-4])
  exp='old'
 else:
  assert 'redo unmount not clean' in s and ('I/O error' in s or 'unclean' in s or ' (-5)' in s)
  w.wire(raw,src,info,home,want)
  mixed=raw[home:home+len(want)]
  parts=[mixed[k:k+B] for k in range(0,len(mixed),B)]
  # Failure is exactly at start of an interior BIO; sectors in that BIO are
  # not ordered in general, but this harness injected one before device I/O.
  assert all(q in (old[k*B:(k+1)*B],want[k*B:(k+1)*B]) for k,q in enumerate(parts))
  assert mixed!=old and mixed!=want
  exp='recover'
 r=d/'fresh';r.mkdir();dest=vm.clone(img,r/'volume.img');w.guest(exp,dest);after=dest.read_bytes()
 if mode=='homefail':w.wire(after,src,info,home,want,drained=True)
 assert vm.run('ntfscat',dest,'/stream.bin',capture_output=True).stdout==(want if mode=='homefail' else old)
 # Every alteration apart from the candidate DATA/anchor is ruled out.
 for data in (raw,after):
  allowed=bytearray(seed)
  for off,n in ((base,4116*B),(home,len(want))):allowed[off:off+n]=data[off:off+n]
  assert allowed==data
 assert vm.sha(src)==info['seed_sha']
 print('ARENA_EXTENT_EIO',mode,'sector',sector,'fresh native data',('new' if exp=='recover' else 'old'),'PASS',flush=True)
