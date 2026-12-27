#!/usr/bin/env python3
"""Real QEMU v2 active + clean selector page corruption; every other private image compared raw."""
import argparse,hashlib,importlib.util,json,os,pathlib,re,struct,tempfile
import run as vm
sp=importlib.util.spec_from_file_location('wire',pathlib.Path(__file__).with_name('arena-cloud-probe.py'));w=importlib.util.module_from_spec(sp);sp.loader.exec_module(w)
p=argparse.ArgumentParser();p.add_argument('seed',type=pathlib.Path);a=p.parse_args()
assert os.geteuid()!=0 and __debug__
os.environ.update(RNTFS_ARENA_MIRROR='1',RNTFS_ARENA_OWNED='1',RNTFS_ARENA_VARIANT='sliced')
src=vm.regular(a.seed.resolve());assert src.name=='volume.img' and src.parent.parent==vm.TMP.resolve() and src.parent.name.startswith('arena-native-seed-')
info=json.loads((src.parent/'identity.json').read_text());seed=src.read_bytes();assert hashlib.sha256(seed).hexdigest()==info['seed_sha']
B=4096;base=info['anchor_base'];length=info['anchor_bytes'];assert length==4118*B and info['stream_runs'][0][2]==16<<20
home=info['stream_runs'][0][1];want=w.expected();root=pathlib.Path(tempfile.mkdtemp(prefix='arena-private-mirror-',dir=vm.TMP))
d=root/'base';d.mkdir();active=vm.clone(src,d/'volume.img');w.guest('cut',active,True);act=active.read_bytes();w.wire(act,src,info,home,want)
assert act[home:home+len(want)]==seed[home:home+len(want)]
d=root/'clean';d.mkdir();clean=vm.clone(active,d/'volume.img');pure=w.guest('recover',clean)
assert 'ARENA_MIRROR selected=3 repairs=0' in pure;after=clean.read_bytes();w.wire(after,src,info,home,want,drained=True)
allowed=bytearray(seed);allowed[base:base+length]=after[base:base+length];allowed[home:home+len(want)]=want;assert after==allowed
for generation,base_img,slot in ((3,active,0),(4,clean,1)):
 for copy in (0,1):
  d=root/f'g{generation}-replica{copy}';d.mkdir();img=vm.clone(base_img,d/'volume.img');off=base+(slot+copy*4116)*B
  with img.open('r+b') as f:f.seek(off);f.write(bytes([0xab])*B);f.flush();os.fsync(f.fileno())
  log=w.guest('recover',img);assert f'ARENA_MIRROR selected={generation} repairs=1' in log
  assert img.read_bytes()==after and vm.run('ntfscat',img,'/stream.bin',capture_output=True).stdout==want
  print('MIRROR_QEMU_REPAIR',generation,copy,'exact target and entire volume',flush=True)
for label,off in (('data',base+20*B+512),('desc',base+2*B+512)):
 d=root/label;d.mkdir();img=vm.clone(active,d/'volume.img')
 with img.open('r+b') as f:f.seek(off);o=f.read(1);f.seek(off);f.write(bytes([o[0]^0xff]));f.flush();os.fsync(f.fileno())
 before=vm.sha(img);log=w.guest('refuse',img);assert 'ARENA_MEDIA_REFUSAL rc=-1 errno=117' in log and vm.sha(img)==before
 print('MIRROR_QEMU_FAIL_CLOSED',label,'EUCLEAN, image byte unchanged',flush=True)
assert vm.sha(src)==info['seed_sha']
print('MIRROR_QEMU_PASS: full acknowledged ACTIVE or CLEAN control block loss (one replica) survived; data/header corruption refused')
