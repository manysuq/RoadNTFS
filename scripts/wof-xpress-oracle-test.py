#!/usr/bin/env python3
"""Signed wimlib XPRESS codec oracle and actual adaptive-Huffman WOF fixtures."""
import argparse,ctypes as c,random,subprocess,struct,pathlib,tempfile,importlib.util
import run as vm
def load(name):
 s=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
w=load('wof-test');lx=load('wof-lzx-test')
class Xpress(lx.Wim):
 def compressor(self,unit,level):
  p=c.c_void_p();assert self.lib.wimlib_create_compressor(1,unit,level,c.byref(p))==0;return p
 def unpack(self,encoded,size,unit):
  p=c.c_void_p();assert self.lib.wimlib_create_decompressor(1,unit,c.byref(p))==0
  out=c.create_string_buffer(size);rc=self.lib.wimlib_decompress(encoded,len(encoded),out,size,p);self.lib.wimlib_free_decompressor(p);assert rc==0
  return out.raw
def differential(codec,host):
 rnd=random.Random(101);n=0
 for unit in (4096,8192,16384):
  for level in (1,20,50,100):
   p=codec.compressor(unit,level)
   for size in (32,123,257,512,1023,2047,unit-1,unit):
    for j in range(10):
     if j==0:raw=b'A'*size
     elif j==1:raw=(b'\xe8\x32\x00\x00\x00\xe8\xea\xff\xff\xffABC'*size)[:size]
     elif j==2:raw=bytes((i%73*17+23)%251 for i in range(size))
     elif j==3:raw=(b'\xe8\xe8\xe8\xe8'*size)[:size]
     elif j==4:raw=bytes(rnd.randrange(5) for i in range(size))
     elif j==5:raw=bytes(rnd.randrange(64) for i in range(size))
     else:
      k=min(size,max(4,size//(j-2)));prefix=rnd.randbytes(k);raw=(prefix*((size+k-1)//k))[:size]
     packed=codec.pack(p,raw)
     if len(packed)>=size:continue
     assert codec.unpack(packed,size,unit)==raw
     result=subprocess.run([host],input=struct.pack('<I',size)+packed,capture_output=True)
     assert result.returncode==0 and result.stdout==raw,(unit,level,size,j,len(packed),result.stderr)
     n+=1
   codec.lib.wimlib_free_compressor(p)
 print('WIMLIB_XPRESS_DIFFERENTIAL_PASS',n)
def payload(codec,unit):
 compressor=codec.compressor(unit,50)
 first=b'A'*unit;raw=bytes((i*37+19)%251 for i in range(unit));third=bytes((i%73*17+23)%251 for i in range(unit));tail=b'C'*777
 a=codec.pack(compressor,first);b=codec.pack(compressor,third);c=codec.pack(compressor,tail);codec.lib.wimlib_free_compressor(compressor)
 for packed,plain in ((a,first),(b,third),(c,tail)):assert len(packed)<len(plain) and codec.unpack(packed,len(plain),unit)==plain
 return lx.combine([a,raw,b,c]),first+raw+third+tail
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--wimlib',required=True,type=pathlib.Path);args=ap.parse_args();codec=Xpress(args.wimlib.resolve());vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);assert vm.os.geteuid()!=0;vm.run('make','-j2')
 with tempfile.TemporaryDirectory(prefix='wof-fixture-xpress-oracle-',dir=vm.TMP) as path:
  d=pathlib.Path(path);host=d/'xpress-host';vm.run('rustc','--edition=2021','-C','overflow-checks=yes','-O',vm.ROOT/'tests/xpress-oracle.rs','-o',host);differential(codec,host)
  paths=[w.fixture(d/str(unit),unit,'oracle',payload(codec,unit))[0] for unit in (4096,8192,16384)]
  w.guest('wof-xpress-oracle',paths)
 print('WOF_XPRESS_ORACLE_SUITE=PASS: all original synthetic images unchanged')
if __name__=='__main__':main()
