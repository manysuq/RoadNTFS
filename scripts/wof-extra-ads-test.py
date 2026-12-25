#!/usr/bin/env python3
"""Synthetic WOF files with unrelated alternate data streams. The kernel
reads the ordinary WOF file but never projects its ADS backing or extras."""
import pathlib,tempfile,importlib.util
import run as vm
def load(name):
 s=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
w=load('wof-test');ls=load('streams-listed-test');le=load('wof-listed-test')
ZONE=b'[ZoneTransfer]\r\nZoneId=3\r\n';NOTES=bytes((i*37+7)%251 for i in range(9000))
def fixture(d):
 d.mkdir();p=d/'seed.img';vm.format_image(p,32*1024**2);packed,expected=w.payload(8192)
 w.st.put(p,d,'/wof.bin',None,bytes(len(expected)))
 for name,raw in [('WofCompressedData',packed),('Zone.Identifier',ZONE),('Notes',NOTES)]:w.st.put(p,d,'/wof.bin',name,raw)
 q=d/'volume.img';w.make_sparse(p,q);helper=d/'wof-tag';vm.run('cc','-Wall','-Wextra','-O2',vm.ROOT/'scripts/fixtures-src/wof-tag.c','-lntfs-3g','-o',helper);vm.run(helper,q,2)
 return q
def verify_native(p):
 before=vm.sha(p);vm.run('ntfsfix','-n',p);assert vm.sha(p)==before
 for name,expected in [('WofCompressedData',w.payload(8192)[0]),('Zone.Identifier',ZONE),('Notes',NOTES)]:
  assert vm.run('ntfscat','-n',name,p,'/wof.bin',capture_output=True).stdout==expected
def alias(raw,attrs,vbr,replace=False):
 a=w.named(attrs);b=bytearray(a);off=w.at.u16(b,10);name='wofCompressedData'.encode('utf-16-le');assert len(name)==2*b[9];b[off:off+len(name)]=name
 if replace:attrs[attrs.index(a)]=b
 else:
  w.at.p16(b,14,max(w.at.u16(x,14) for x in attrs)+1);i=attrs.index(a);attrs.insert(i+1,b)
def main():
 vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);assert vm.os.geteuid()!=0;vm.run('make','-j2')
 with tempfile.TemporaryDirectory(prefix='wof-fixture-extra-ads-',dir=vm.TMP) as path:
  d=pathlib.Path(path);p=fixture(d/'extras');a=d/'listed-packed.img';ls.split(p,a,'/wof.bin','WofCompressedData',1,'good',True);b=d/'listed-extra.img';le.extend(p,b,'other',True)
  for q in (p,a,b):verify_native(q)
  w.guest('wof-extra-ads',[p,a,b])
  plain,_=w.fixture(d/'plain',8192);bad=d/'bad';bad.mkdir();x=bad/'alias-only.img';w.mutate(plain,x,lambda r,a,v:alias(r,a,v,True));y=bad/'duplicate-alias.img';w.mutate(plain,y,alias);z=bad/'listed-alias.img';ls.split(y,z,'/wof.bin','WofCompressedData',1,'good',True)
  w.guest('wof-extra-ads-bad',[x,y,z])
 print('WOF_EXTRA_ADS_SUITE=PASS: all original synthetic images unchanged')
if __name__=='__main__':main()
