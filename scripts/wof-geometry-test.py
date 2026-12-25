#!/usr/bin/env python3
"""WOF native read compatibility on several ordinary NTFS cluster sizes
and the legacy FILE_PROVIDER_EXTERNAL_INFO_V0 payload shape."""
import pathlib,tempfile,importlib.util
import run as vm
spec=importlib.util.spec_from_file_location('wof_test',pathlib.Path(__file__).with_name('wof-test.py'))
w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
def v0_fixture(seed,out):
 def change(raw,attrs,vb):
  a=w.rp(attrs);off=w.at.u16(a,20);assert w.at.u32(a,16)==28 and w.at.u16(a,off+4)==20
  w.at.p32(a,16,24);w.at.p16(a,off+4,16)
 w.mutate(seed,out,change);before=vm.sha(out);vm.run('ntfsfix','-n',out);assert vm.sha(out)==before
 assert vm.run('ntfscat','-n','WofCompressedData',out,'/wof.bin',capture_output=True).stdout==w.payload(4096)[0]
def main():
 vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);assert vm.os.geteuid()!=0;vm.run('make','-j2')
 with tempfile.TemporaryDirectory(prefix='wof-fixture-geometry-',dir=vm.TMP) as path:
  d=pathlib.Path(path);paths=[]
  for cluster,unit in [(512,4096),(1024,8192),(8192,16384),(16384,8192)]:
   p,_=w.fixture(d/f'c{cluster}',unit,cluster=cluster);paths.append(p)
  p,_=w.fixture(d/'v1-source',4096);q=d/'v0.img';v0_fixture(p,q);paths.append(q)
  w.guest('wof-geometry',paths)
 print('WOF_GEOMETRY_SUITE=PASS: all original synthetic images unchanged')
if __name__=='__main__':main()
