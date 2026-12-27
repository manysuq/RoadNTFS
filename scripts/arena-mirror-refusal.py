#!/usr/bin/env python3
"""Prove no silent migration and no HOME mutation on real failed single-copy repair."""
import argparse,hashlib,importlib.util,json,os,pathlib,tempfile
import run as vm
sp=importlib.util.spec_from_file_location('wire',pathlib.Path(__file__).with_name('arena-cloud-probe.py'));w=importlib.util.module_from_spec(sp);sp.loader.exec_module(w)
p=argparse.ArgumentParser();p.add_argument('legacy',type=pathlib.Path);p.add_argument('mirrored',type=pathlib.Path);a=p.parse_args()
assert __debug__ and os.geteuid()!=0
root=pathlib.Path(tempfile.mkdtemp(prefix='arena-private-refusal-',dir=vm.TMP));os.environ.update(RNTFS_ARENA_OWNED='1',RNTFS_ARENA_VARIANT='sliced')
def seed(path,n):
 src=vm.regular(path.resolve());assert src.name=='volume.img' and src.parent.parent==vm.TMP.resolve() and src.parent.name.startswith('arena-native-seed-')
 info=json.loads((src.parent/'identity.json').read_text());assert info['seed_sha']==vm.sha(src) and info['anchor_bytes']==4096*n;return src,info
legacy,li=seed(a.legacy,4116);mir,mi=seed(a.mirrored,4118)
for src,opt in ((legacy,'1'),(mir,'0')):
 os.environ['RNTFS_ARENA_MIRROR']=opt;d=root/('wrong'+opt);d.mkdir();img=vm.clone(src,d/'volume.img');before=vm.sha(img);s=w.guest('formatrefuse',img)
 assert before==vm.sha(img) and 'ARENA_FORMAT_REFUSAL rc=-1 errno=95' in s
 print('ARENA_NO_IMPLICIT_MIGRATION',opt,'EOPNOTSUPP, source byte identical',flush=True)
os.environ['RNTFS_ARENA_MIRROR']='1'
d=root/'written';d.mkdir();ac=vm.clone(mir,d/'volume.img');w.guest('cut',ac,True)
home=mi['stream_runs'][0][1];base=mi['anchor_base'];want=w.expected();w.wire(ac.read_bytes(),mir,mi,home,want)
d=root/'repair';d.mkdir();img=vm.clone(ac,d/'volume.img')
with img.open('r+b') as f:f.seek(base+4095);one=f.read(1);f.seek(base+4095);f.write(bytes([one[0]^0xff]));f.flush();os.fsync(f.fileno())
fault=d/'fault.conf';vm.exclusive(fault,data=(f'[inject-error]\nevent = "write_aio"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{base//512}"\n').encode())
before=vm.sha(img);arc=vm.initramfs('arena-cloud-refuse',d);log=d/'serial.log';vm.qemu(arc,[img],log,writable=True,fault_config=fault)
s=log.read_text();assert 'ARENA_MEDIA_REFUSAL rc=-1 errno=5' in s and 'ARENA_CLOUD_GUEST=PASS' in s
assert vm.sha(img)==before,'failed repair must not touch the good copy, HOME, control or bystanders'
d=root/'next';d.mkdir();again=vm.clone(img,d/'volume.img');s=w.guest('recover',again);assert 'ARENA_MIRROR selected=3 repairs=1' in s
raw=again.read_bytes();w.wire(raw,mir,mi,home,want,drained=True)
allowed=bytearray(mir.read_bytes());n=mi['anchor_bytes'];allowed[base:base+n]=raw[base:base+n];allowed[home:home+len(want)]=want;assert raw==allowed
assert vm.run('ntfscat',again,'/stream.bin',capture_output=True).stdout==want
assert vm.sha(legacy)==li['seed_sha'] and vm.sha(mir)==mi['seed_sha']
print('ARENA_REPAIR_EIO_PASS no write on failure; fresh retry repairs one copy, replays whole verified volume',flush=True)
