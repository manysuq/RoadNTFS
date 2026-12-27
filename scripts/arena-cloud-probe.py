#!/usr/bin/env python3
"""Actual guest FSYNC -> power cut -> recovery, with independent raw/ntfscat proof.
Only new paths under the checkout's tmp and one synthetic seed from arena-stream-seed.
No mounts or modules on host. No across-hardware performance extrapolation."""
import argparse,hashlib,importlib.util,json,os,pathlib,re,struct,tempfile
import run as vm
def load(n):
 p=pathlib.Path(__file__).with_name(n+'.py');sp=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
seedmod=load('arena-stream-seed')
def expected():
 x=0xb037295dc3a4e1f1;mask=(1<<64)-1;out=bytearray(16<<20)
 for i in range(0,len(out),8):
  x^=x>>12;x^=(x<<25)&mask;x^=x>>27;struct.pack_into('<Q',out,i,(x*2685821657736338717)&mask)
 return bytes(out)
def crc_table():
 out=[]
 for v in range(256):
  for _ in range(8): v=(v>>1)^(0x82f63b78 if v&1 else 0)
  out.append(v)
 return tuple(out)
CRC=crc_table()
def crc32c(buf):
 v=0xffffffff
 for b in buf:v=CRC[(v^b)&255]^(v>>8)
 return v^0xffffffff
assert crc32c(b'123456789')==0xe3069283
def wire(raw,src,info,home,want,drained=False):
 # Construct the exact bytes independently. Do not call the writer's decoder.
 B=4096;base=info['anchor_base'];n=info['anchor_bytes'];assert n in (4116*B,4118*B);mirror=n==4118*B
 tr=vm.run('ntfsinfo','-F','/'+seedmod.m2.JNAME,src,capture_output=True,text=True).stdout
 ino=int(re.search(r'Dumping Inode (\d+)',tr)[1]); seq=int(re.search(r'MFT Record Seq\. Numb\.:\s*(\d+)',tr)[1])
 volume=struct.unpack_from('<Q',raw,40)[0]*struct.unpack_from('<H',raw,11)[0];serial=struct.unpack_from('<Q',raw,72)[0]
 def make(size,magic,g,m,d,h):
  b=bytearray(size);struct.pack_into('<8sI4xQQQQQH6xQIII',b,0,magic,2 if mirror else 1,base,n,volume,serial,ino,seq,g,m,d,h);return b
 h=make(18*B,b'RNTFAD01',3,128,4096,18)
 for j in range(128):
  struct.pack_into('<QQQQI4x',h,128+40*j,info['stream_owner'],info['stream_sequence'],j*32*B,32*B,32)
 for j in range(4096):
  struct.pack_into('<QI4x',h,128+128*40+16*j,home+j*B,crc32c(want[j*B:(j+1)*B]))
 assert raw[base+2*B:base+20*B]==h, 'descriptor, actual native target mappings, per-page CRCs or zero padding differ'
 for slot,g,m,d,k,cs in ((0,3,128,4096,18,crc32c(h)),(1,4 if drained else 2,0,0,0,0)):
  b=make(B,b'RNTFAS01',g,m,d,k);struct.pack_into('<I',b,84,cs);struct.pack_into('<I',b,B-4,crc32c(b[:-4]))
  assert raw[base+slot*B:base+(slot+1)*B]==b, ('bad selector',slot,g)
  if mirror:assert raw[base+(4116+slot)*B:base+(4117+slot)*B]==b, ('bad mirror',slot,g)
 assert raw[base+20*B:base+4116*B]==want
def guest(mode,img,cut=False):
 d=img.parent;arc=vm.initramfs('arena-cloud-'+mode,d);log=d/(mode+'.log')
 vm.qemu(arc,[img],log,writable=True,cut_marker='ARENA_FSYNC_ACK_CUT' if cut else None)
 s=log.read_text(errors='replace');assert ('ARENA_FSYNC_ACK_CUT' if cut else 'ARENA_CLOUD_GUEST=PASS') in s,s[-4000:]
 return s
def main():
 ap=argparse.ArgumentParser();ap.add_argument('seed',type=pathlib.Path);ap.add_argument('--mode',choices=('clean','native','cut','media'),required=True);a=ap.parse_args()
 if os.geteuid()==0 or not __debug__: raise RuntimeError('Run unprivileged with assertions')
 src=vm.regular(a.seed.resolve());assert src.name=='volume.img' and src.parent.parent==vm.TMP.resolve() and src.parent.name.startswith('arena-native-seed-')
 info=json.loads(vm.regular(src.parent/'identity.json').read_text());before=vm.sha(src)
 assert before==info['seed_sha'] and src.stat().st_size==128<<20 and info['anchor_bytes']==(4118 if os.environ.get('RNTFS_ARENA_MIRROR')=='1' else 4116)*4096
 assert seedmod.m2.mapping(src,seedmod.m2.JNAME)==[(0,info['anchor_base'],info['anchor_bytes'])]
 runs=seedmod.m2.mapping(src,'stream.bin');assert len(runs)==1 and runs[0][0]==0 and runs[0][2]==16<<20
 home=runs[0][1];base=info['anchor_base'];want=expected();seed=src.read_bytes()
 assert hashlib.sha256(seed[home:home+len(want)]).hexdigest()==info['stream_logical_sha']
 d=pathlib.Path(tempfile.mkdtemp(prefix='arena-private-'+a.mode+'-',dir=vm.TMP));img=vm.clone(src,d/'volume.img');print('PRIVATE_GUEST',d,flush=True)
 is_cut=a.mode in ('cut','media');s=guest('cut' if is_cut else a.mode,img,is_cut);raw=img.read_bytes()
 if is_cut:
  # Latest published marker has generation 3; old second selector is clean 2.
  wire(raw,src,info,home,want)
  assert raw[home:home+len(want)]==seed[home:home+len(want)],'unexpected HOME before ACK cut'
  if a.mode=='media':
   if info['anchor_bytes']!=4116*4096:raise RuntimeError('use arena-mirror-media.py for dedicated v2 oracle')
   # These are latent one-byte faults AFTER acknowledged fsync, not an
   # interrupted write before ACK. CRC is for accident detection only.
   for name,byte,exp in (('data',base+20*4096+512,'refuse'),('descriptor',base+2*4096+512,'refuse'),('selector',base+4095,'old')):
    case=d/name;case.mkdir();variant=vm.clone(img,case/'volume.img');assert vm.regular(variant)==variant
    with variant.open('r+b') as f:
     f.seek(byte);v=f.read(1);assert len(v)==1;f.seek(byte);assert f.write(bytes([v[0]^0x80]))==1;f.flush();os.fsync(f.fileno())
    tampered=vm.sha(variant);msg=guest(exp,variant)
    if exp=='refuse':assert 'ARENA_MEDIA_REFUSAL rc=-1' in msg
    assert vm.sha(variant)==tampered,'refusal or old-clean attach changed data'
    assert vm.run('ntfscat',variant,'/stream.bin',capture_output=True).stdout==seed[home:home+len(want)]
    print('ARENA_CLOUD_MEDIA',name,'mount refused' if exp=='refuse' else 'older CLEAN selected; acknowledged overwrite absent',flush=True)
   assert vm.sha(src)==before;return
  rec=d/'recover';rec.mkdir();img=vm.clone(img,rec/'volume.img');guest('recover',img);raw=img.read_bytes()
 assert raw[home:home+len(want)]==want and vm.run('ntfscat',img,'/stream.bin',capture_output=True).stdout==want
 assert seedmod.m2.mapping(img,'stream.bin')==runs
 for _,phys,size in info['tail_runs']:assert raw[phys:phys+size]==seed[phys:phys+size]
 if a.mode!='native':
  wire(raw,src,info,home,want,drained=True)
  expected_raw=bytearray(seed);expected_raw[base:base+info['anchor_bytes']]=raw[base:base+info['anchor_bytes']];expected_raw[home:home+len(want)]=want
  assert raw==expected_raw,'bytes outside native DATA and verified private anchor changed'
 assert vm.sha(src)==before
 if a.mode!='cut': print(re.search(r'^ARENA_TIME .*$',s,re.M)[0])
 print('ARENA_CLOUD_EXACT',a.mode,'stream_sha',hashlib.sha256(want).hexdigest(),'seed_unchanged',before,flush=True)
if __name__=='__main__':main()
