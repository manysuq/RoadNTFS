#!/usr/bin/env python3
"""Independent WOF LZX codec/guest oracle; user-supplied trusted wimlib library.
No install, external WIM or host devices. All images are synthetic.
"""
import argparse,ctypes as c,pathlib,random,struct,subprocess,tempfile
import run as vm
import importlib.util
spec=importlib.util.spec_from_file_location('wof_test',pathlib.Path(__file__).with_name('wof-test.py'))
w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
U=32768
class Wim:
 def __init__(self,path):
  self.lib=c.CDLL(str(path))
  self.lib.wimlib_create_compressor.argtypes=[c.c_int,c.c_size_t,c.c_uint,c.POINTER(c.c_void_p)]
  self.lib.wimlib_create_compressor.restype=c.c_int
  self.lib.wimlib_compress.argtypes=[c.c_void_p,c.c_size_t,c.c_void_p,c.c_size_t,c.c_void_p]
  self.lib.wimlib_compress.restype=c.c_size_t
  self.lib.wimlib_free_compressor.argtypes=[c.c_void_p]
  self.lib.wimlib_create_decompressor.argtypes=[c.c_int,c.c_size_t,c.POINTER(c.c_void_p)]
  self.lib.wimlib_create_decompressor.restype=c.c_int
  self.lib.wimlib_decompress.argtypes=[c.c_void_p,c.c_size_t,c.c_void_p,c.c_size_t,c.c_void_p]
  self.lib.wimlib_decompress.restype=c.c_int
  self.lib.wimlib_free_decompressor.argtypes=[c.c_void_p]
 def compressor(self,level):
  p=c.c_void_p();assert self.lib.wimlib_create_compressor(2,U,level,c.byref(p))==0;return p
 def pack(self,p,raw):
  out=c.create_string_buffer(len(raw));n=self.lib.wimlib_compress(raw,len(raw),out,len(raw),p);return out.raw[:n] if n else raw
 def unpack(self,encoded,size):
  p=c.c_void_p();assert self.lib.wimlib_create_decompressor(2,U,c.byref(p))==0
  out=c.create_string_buffer(size);rc=self.lib.wimlib_decompress(encoded,len(encoded),out,size,p);self.lib.wimlib_free_decompressor(p);assert rc==0
  return out.raw
def manual_raw_block(raw):
 # LZX internal uncompressed block. This is not the container's raw chunk.
 # 3-bit type, 1-bit explicit length selector, 16-bit length, then align.
 bits=(3<<17)|len(raw);bits <<=12
 return struct.pack('<HHIII',bits>>16,bits&65535,1,1,1)+raw+bytes(len(raw)&1)
class WordBits:
 def __init__(self):self.words=bytearray();self.word=0;self.left=16
 def bits(self,n,v):
  assert 0<=v<(1<<n)
  for bit in range(n-1,-1,-1):
   self.word=(self.word<<1)|((v>>bit)&1);self.left-=1
   if self.left==0:self.words.extend(struct.pack('<H',self.word));self.word=0;self.left=16
 def finish(self):
  if self.left!=16:self.words.extend(struct.pack('<H',self.word<<self.left));self.word=0;self.left=16
  return bytes(self.words)
def aligned_block(size):
 # Four-symbol main alphabet, two-symbol length and aligned alphabets;
 # explicit canonical precode and RLE of zero lengths. Source is the
 # preceding raw block's 14-byte alternating match history.
 b=WordBits();b.bits(3,2);b.bits(1,0);b.bits(16,size)
 for i in range(8):b.bits(3,1 if i<2 else 0)
 def lens(count,active,length):
  # Precode alphabet {0,15,16,18} exactly complete, each two bits.
  for i in range(20):b.bits(4,2 if i in (0,15,16,18) else 0)
  p=0
  while p<count:
   if p in active:b.bits(2,1 if length==2 else 2);p+=1;continue
   run=0
   while p+run<count and p+run not in active and run<51:run+=1
   if run>=20:b.bits(2,3);b.bits(5,run-20);p+=run
   else:b.bits(2,0);p+=1
 lens(256,{65,66},2)
 lens(240,{64,71},2) # offset slot 8, length headers 0 and 7
 lens(249,{0,248},1)
 p=0
 while size-p>=257:
  b.bits(2,3);b.bits(1,1);b.bits(1,0);p+=257 # length257, offset14
 while p<size:b.bits(2,p&1);p+=1
 return b.finish()
def manual_aligned_chunk():
 prefix=b'AB'*8;raw=manual_raw_block(prefix);compressed=aligned_block(U-len(prefix))
 return raw+compressed,b'AB'*(U//2)
def manual_verbatim_raw_chunk():
 # Start with a literal-only verbatim block, then transition to an
 # uncompressed block while the decoder can have read-ahead bits.
 prefix_size=32700;tail=b'Z'*(U-prefix_size);b=WordBits()
 b.bits(3,1);b.bits(1,0);b.bits(16,prefix_size)
 def lens(count,active):
  for i in range(20):b.bits(4,2 if i in (0,15,16,18) else 0)
  p=0
  while p<count:
   if p in active:b.bits(2,2);p+=1;continue
   run=0
   while p+run<count and p+run not in active and run<51:run+=1
   if run>=20:b.bits(2,3);b.bits(5,run-20);p+=run
   else:b.bits(2,0);p+=1
 lens(256,{65,66});lens(240,set());lens(249,set())
 for i in range(prefix_size):b.bits(1,i&1)
 b.bits(3,3);b.bits(1,0);b.bits(16,len(tail));aligned=b.left==16
 header=b.finish()+ (b'\0\0' if aligned else b'')
 return header+struct.pack('<III',1,1,1)+tail+bytes(len(tail)&1),b'AB'*(prefix_size//2)+tail
def combine(chunks):
 off=[];p=0
 for chunk in chunks[:-1]:p+=len(chunk);off.append(p)
 return b''.join(struct.pack('<I',x) for x in off)+b''.join(chunks)
def payload(codec,mode):
 p=codec.compressor(50)
 first=codec.pack(p,b'A'*U);assert len(first)<1024
 if mode=='resident':codec.lib.wimlib_free_compressor(p);return first,b'A'*U
 raw=bytes((i*37+19)%251 for i in range(U));pattern=b'\xe8\x32\x00\x00\x00\xe8\xea\xff\xff\xffABC';third=(pattern*((U+len(pattern)-1)//len(pattern)))[:U]
 third_packed=codec.pack(p,third);assert len(third_packed)<U;tail=bytes((i*13+3)%251 for i in range(123))
 if mode=='partial':
  tail=b'C'*123;tail_packed=codec.pack(p,tail);assert len(tail_packed)<len(tail) and codec.unpack(tail_packed,len(tail))==tail
 else:tail_packed=tail
 codec.lib.wimlib_free_compressor(p)
 assert codec.unpack(first,U)==b'A'*U and codec.unpack(third_packed,U)==third
 return combine([first,raw,third_packed,tail_packed]),b'A'*U+raw+third+tail
def differential(codec,host):
 rng=random.Random(101);n=0;types={}
 def check(raw,encoded):
  assert codec.unpack(encoded,len(raw))==raw
  proc=subprocess.run([host],input=struct.pack('<I',len(raw))+encoded,capture_output=True)
  assert proc.returncode==0 and proc.stdout==raw,(len(raw),len(encoded),proc.stderr)
 for level in (1,20,50,100):
  p=codec.compressor(level)
  for size in (32,123,257,512,1023,4096,8191,16384,32767,32768):
   for j in range(10):
    if j==0:raw=b'A'*size
    elif j==1:raw=(b'\xe8\x32\x00\x00\x00\xe8\xea\xff\xff\xffABC'*size)[:size]
    elif j==2:raw=bytes((i%73*17+23)%251 for i in range(size))
    elif j==3:raw=(b'\xe8\xe8\xe8\xe8'*size)[:size]
    elif j==4:raw=bytes(rng.randrange(5) for i in range(size))
    elif j==5:raw=bytes(rng.randrange(64) for i in range(size))
    else:
     k=min(size,max(4,size//(j-2)));prefix=rng.randbytes(k);raw=(prefix*((size+k-1)//k))[:size]
    packed=codec.pack(p,raw)
    if len(packed)>=len(raw):continue
    check(raw,packed);kind=struct.unpack_from('<H',packed)[0]>>13;types[kind]=types.get(kind,0)+1;n+=1
  codec.lib.wimlib_free_compressor(p)
 for raw in (b'ABC',b'ABCD',b'Q'*1023,b'Z'*32768):
  check(raw,manual_raw_block(raw));n+=1
 encoded,raw=manual_aligned_chunk();check(raw,encoded);n+=1
 encoded,raw=manual_verbatim_raw_chunk();check(raw,encoded);n+=1
 print('WIMLIB_LZX_DIFFERENTIAL_PASS',n,'compressed block types',types,'internal raw=4')
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--wimlib',required=True,type=pathlib.Path);args=ap.parse_args();codec=Wim(args.wimlib.resolve());vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);assert vm.os.geteuid()!=0
 vm.run('make','-j2')
 with tempfile.TemporaryDirectory(prefix='wof-fixture-lzx-',dir=vm.TMP) as path:
  d=pathlib.Path(path);host=d/'lzx-host';vm.run('rustc','--edition=2021','-C','overflow-checks=yes','-O',vm.ROOT/'tests/lzx-oracle.rs','-o',host);differential(codec,host)
  a,_=w.fixture(d/'complex',U,'complex',payload(codec,'complex'));b,_=w.fixture(d/'resident',U,'resident',payload(codec,'resident'));f=d/'fragmented';f.mkdir();frag=f/'volume.img';w.mutate(a,frag,w.fragmented);before=vm.sha(frag);vm.run('ntfsfix','-n',frag);assert vm.sha(frag)==before
  encoded,raw=manual_aligned_chunk();z,_=w.fixture(d/'aligned',U,'aligned',(encoded,raw));partial,_=w.fixture(d/'partial',U,'partial',payload(codec,'partial'));encoded,raw=manual_verbatim_raw_chunk();transition,_=w.fixture(d/'transition',U,'transition',(encoded,raw));w.guest('wof-lzx',[a,b,frag,z,partial,transition])
  bad=d/'bad';bad.mkdir();paths=[]
  def block(raw,attrs,vb,value):
   off=w.stream_offset(attrs,12,2);struct.pack_into('<H',raw,off,value)
  for i,val in enumerate((0,0xffff,0x2000,0x6000)):
   q=bad/(str(i)+'.img');w.mutate(a,q,lambda r,a,v,val=val:block(r,a,v,val));paths.append(q)
  w.guest('wof-lzx-bad',paths)
 print('WOF_LZX_SUITE=PASS: all original synthetic images unchanged')
if __name__=='__main__':main()
