#!/usr/bin/env python3
"""Three guest epochs, changing owners and discontiguous pages, killed after final fsync.
Prove via raw image / stock ntfs3 that pointers are never recycled while live and
partial EOF final-sector slack is preserved. No host bdev, mount or module."""
import argparse,hashlib,importlib.util,json,os,pathlib,struct,tempfile
import run as vm
sp=importlib.util.spec_from_file_location('wire',pathlib.Path(__file__).with_name('arena-cloud-probe.py'));w=importlib.util.module_from_spec(sp);sp.loader.exec_module(w)
ap=argparse.ArgumentParser();ap.add_argument('seed',type=pathlib.Path);a=ap.parse_args()
assert os.geteuid()!=0 and __debug__
src=vm.regular(a.seed.resolve());assert src.name=='volume.img' and src.parent.parent==vm.TMP.resolve() and src.parent.name.startswith('arena-native-seed-')
info=json.loads((src.parent/'identity.json').read_text());seed=src.read_bytes();assert hashlib.sha256(seed).hexdigest()==info['seed_sha']
os.environ['RNTFS_ARENA_OWNED']='1';os.environ.setdefault('RNTFS_ARENA_VARIANT','sliced')
want=bytearray(w.expected());B=4096
for j,p in enumerate((17,261)):
 for k in range(B):want[p*B+k]^=0x5d+j
sz=w.seedmod.TAIL;tail=bytearray(w.seedmod.tail_bytes());tail[-777:]=bytes((j*23+3)%251 for j in range(777))
runs=info['stream_runs'];assert len(runs)==1;home=runs[0][1];base=info['anchor_base']
tr=info['tail_runs'];assert tr;last=tr[-1][1]+tr[-1][2]-B
d=pathlib.Path(tempfile.mkdtemp(prefix='arena-private-owners-',dir=vm.TMP));img=vm.clone(src,d/'volume.img')
arc=vm.initramfs('arena-cloud-swapcut',d);log=d/'serial.log';vm.qemu(arc,[img],log,writable=True,cut_marker='ARENA_REUSE_ACK_CUT');assert 'ARENA_REUSE_ACK_CUT' in log.read_text()
newblock=bytearray(seed[last:last+B]);newblock[:sz%B]=tail[-(sz%B):]
for rec in (False,True):
 if rec:
  r=d/'fresh';r.mkdir();img=vm.clone(img,r/'volume.img');w.guest('swaprecover',img)
 raw=img.read_bytes()
 for slot,g,m in ((0,7,1),(1,8 if rec else 6,0)):
  b=raw[base+slot*B:base+(slot+1)*B];assert b[:8]==b'RNTFAS01' and struct.unpack_from('<QIII',b,64)==(g,m,m,m)
  assert struct.unpack_from('<I',b,B-4)[0]==w.crc32c(b[:-4])
 h=raw[base+2*B:base+3*B];assert h[:8]==b'RNTFAD01' and struct.unpack_from('<QIII',h,64)==(7,1,1,1)
 assert struct.unpack_from('<QQQQI',h,128)==(info['tail_owner'],info['tail_seq'],sz//B*B,sz%B,1)
 assert struct.unpack_from('<QI',h,168)==(last,w.crc32c(newblock))
 assert raw[base+20*B:base+21*B]==newblock
 ctl=raw[base:base+B];assert struct.unpack_from('<I',ctl,84)[0]==w.crc32c(h)
 assert raw[home:home+len(want)]==want and raw[last:last+B]==(newblock if rec else seed[last:last+B])
 allowed=bytearray(seed);allowed[home:home+len(want)]=want;allowed[base:base+4116*B]=raw[base:base+4116*B]
 if rec:allowed[last:last+B]=newblock
 assert raw==allowed
 assert vm.run('ntfscat',img,'/stream.bin',capture_output=True).stdout==want
 assert vm.run('ntfscat',img,'/tail.bin',capture_output=True).stdout==(tail if rec else w.seedmod.tail_bytes())
assert vm.sha(src)==info['seed_sha']
print('ARENA_REUSE_PASS active_g7_clean_g8; old open reader; two discontiguous hot rewrites; partial EOF; slack, old HOME, new WAL and both independent native bytes verified')
