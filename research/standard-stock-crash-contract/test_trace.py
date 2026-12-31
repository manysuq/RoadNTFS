#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
import tempfile,struct,unittest,random
from pathlib import Path
from trace import *
def sector(a):return a+bytes(B-len(a))
def encode(entries):
 b=bytearray(sector(struct.pack('<QQQI',MAGIC,VERSION,len(entries),B)))
 for e in entries:
  b+=sector(struct.pack('<QQQQ',e.sector,e.n,e.flags,0))
  b+=e.data
 return bytes(b)
class Test(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(prefix='rntfs-trace-test-')
  self.p=Path(self.tmp.name)/'synthetic.log'
  self.vol=8*B
  self.seed=bytes([0x19])*self.vol
  self.es=(Entry(1,2,0,b'A'*(2*B)),Entry(0,0,FLUSH,b''),Entry(2,2,0,b'B'*(2*B)),Entry(5,1,0,b'C'*B),Entry(0,0,FLUSH,b''))
 def tearDown(self):self.tmp.cleanup()
 def parse_bytes(self,b):
  self.p.write_bytes(b);return parse(self.p,self.vol)
 def test_parse_replay(self):
  self.assertEqual(self.parse_bytes(encode(self.es)+bytes(3*B)),self.es)
  expected=self.seed[:B]+b'A'*B+b'B'*2*B+self.seed[4*B:5*B]+b'C'*B+self.seed[6*B:]
  self.assertEqual(replay(self.seed,self.es),expected)
  self.assertEqual(replay(self.seed,self.es,1),replay(self.seed,self.es,2))
 def test_flush_barrier(self):
  self.assertEqual(flushed_prefix(self.es,4),2)
  stable=image_for(self.seed,self.es,Cut('stable-only',4))
  self.assertEqual(stable,replay(self.seed,self.es,2))
  x=image_for(self.seed,self.es,Cut('selected',4,(3,)))
  self.assertEqual(x[:5*B],stable[:5*B]);self.assertEqual(x[5*B:6*B],b'C'*B)
  with self.assertRaises(TraceError):image_for(self.seed,self.es,Cut('selected',4,(0,3)))
  with self.assertRaises(TraceError):image_for(self.seed,self.es,Cut('selected',4,(3,2)))
  with self.assertRaises(TraceError):image_for(self.seed,self.es,Cut('selected',4,(3,3)))
 def test_torn(self):
  x=image_for(self.seed,self.es,Cut('tear',2,tear=1))
  self.assertEqual(x[2*B:3*B],b'B'*B);self.assertEqual(x[3*B:4*B],self.seed[3*B:4*B])
  for bad in (Cut('tear',1,tear=1),Cut('tear',2,tear=0),Cut('tear',2,tear=2),Cut('prefix',9)):
   with self.assertRaises(TraceError):image_for(self.seed,self.es,bad)
 def test_invalid_headers_and_flags(self):
  good=encode(self.es)
  # Independently mutate each specified field/metadata, not a random parser crash.
  mutations=[(0,0),(8,2),(16,0),(16,MAX_ENTRIES+1),(24,1024),(28,1),
   (B+0,8),(B+8,0),(B+8,9),(B+16,2),(B+16,4),(B+16,8),(B+16,16),(B+24,1),(B+32,1),
   (4*B+0,1),(4*B+8,1)]
  for off,val in mutations:
   b=bytearray(good);b[off:off+8]=val.to_bytes(8,'little')
   with self.subTest(off=off,val=val),self.assertRaises(TraceError):self.parse_bytes(b)
  for n in (0,1,B-1,B,B+1,len(good)-1):
   with self.subTest(n=n),self.assertRaises(TraceError):self.parse_bytes(good[:n])
  with self.assertRaises(TraceError):self.parse_bytes(good+b'\x01')
 def test_disallow_links(self):
  self.p.write_bytes(encode(self.es));link=self.p.with_name('link')
  link.symlink_to(self.p)
  with self.assertRaises(TraceError):parse(link,self.vol)
  link.unlink();os.link(self.p,link)
  with self.assertRaises(TraceError):parse(self.p,self.vol)
 def test_case_builder(self):
  cs,n=cases(self.es);self.assertEqual(len(cs),n)
  for c in cs:self.assertEqual(len(image_for(self.seed,self.es,c)),self.vol)
  self.assertIn(Cut('prefix',2),cs);self.assertIn(Cut('prefix',5),cs)
  with self.assertRaises(TraceError):cases(self.es,2)
 def test_random_replay_independent_sector_oracle(self):
  rng=random.Random(3102)
  for _ in range(500):
   es=[];slots=[self.seed[i:i+B]for i in range(0,len(self.seed),B)]
   for _ in range(rng.randrange(1,32)):
    if rng.randrange(4)==0:es.append(Entry(0,0,FLUSH,b''));continue
    first=rng.randrange(8);n=rng.randrange(1,9-first);data=rng.randbytes(n*B)
    es.append(Entry(first,n,0,data))
    for j in range(n):slots[first+j]=data[j*B:(j+1)*B]
   es=tuple(es);self.assertEqual(self.parse_bytes(encode(es)),es);self.assertEqual(replay(self.seed,es),b''.join(slots))
   for c in cases(es,128)[0]:self.assertEqual(len(image_for(self.seed,es,c)),self.vol)
if __name__=='__main__':unittest.main(verbosity=2)
