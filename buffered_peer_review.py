#!/usr/bin/env python3
"""Independent raw buffered proof; no peer harness imports, only retained regular images."""
from pathlib import Path
import hashlib,subprocess,re,struct,stat
H=Path.home()/ 'projects'; R=H/'rust-ntfs-kernel-packed-buffered/tmp'
D=R/'redo-packed-buffered-delayed-suite-35s4higl'; N=R/'redo-packed-buffered-normal-suite-b119agku'
S=H/'rust-ntfs-kernel-redo/tmp/redo-bench-suite-2r3xgr9j/seed-32/volume.img'
B=4096; J=274*B
def read(p):
 assert p.is_file() and stat.S_ISREG(p.stat().st_mode);return p.read_bytes()
def sha(p):return hashlib.sha256(read(p)).hexdigest()
def mapping(p,name):
 out=subprocess.check_output(['ntfscluster','-F','/'+name,str(p)],text=True)
 return [(int(a),int(b),int(c)) for a,b,c in re.findall(r'^\s*(\d+)\s+(\d+)\s+(\d+)\s*$',out,re.M)]
def owner(p,name):
 out=subprocess.check_output(['ntfsinfo','-F','/'+name,str(p)],text=True)
 return int(re.search(r'Dumping Inode (\d+)',out)[1]),int(re.search(r'MFT Record Seq\. Numb\.:\s*(\d+)',out)[1])
assert sha(S)=='3ece80993a7f427064e2cad6c4e40665cb492d5afef63316c21302629d648961'
seed=read(S); runs=mapping(S,'frag-write.bin'); assert len(runs)==32
plan=tuple(x*B for l,p,n in runs for x in range(p,p+n)); assert len(plan)==32
jr=mapping(S,'.rustntfs-journal'); assert jr[0][0]==0 and len(jr)==1 and jr[0][2]==274
base=jr[0][1]*B; assert not any(seed[base:base+J])
num,seq=owner(S,'frag-write.bin')
table=[]
for a in range(256):
 for _ in range(8):a=(a>>1)^(0x82f63b78 if a&1 else 0)
 table.append(a)
def crc(data):
 c=0xffffffff
 for b in data:c=(c>>8)^table[(c^b)&255]
 return c^0xffffffff
def u64(data,n):return struct.unpack_from('<Q',data,n)[0]
def u32(data,n):return struct.unpack_from('<I',data,n)[0]
def block(raw,k):return raw[base+k*B:base+(k+1)*B]
def sealed(data,magic):return data[:8]==magic and crc(data[:-4])==u32(data,B-4)
def header(data,magic):
 assert data[:8]==magic and u32(data,8)==1 and u64(data,16)==base and u64(data,24)==J
 assert struct.unpack_from('<II',data,112)==(14,258)
def tail(raw):
 ws=[]
 for i in range(2):
  b=block(raw,i)
  if sealed(b,b'RNTFPT01'):
   header(b,b'RNTFPT01');g,e,m,p=struct.unpack_from('<QQQQ',b,64); assert (g-1)%2==i;ws.append((g,e,m,p))
 assert ws and (len(ws)==1 or abs(ws[0][0]-ws[1][0])==1)
 return max(ws)
old=bytes((17*i+9)%251+1 for i in range(32*B))
assert b''.join(seed[i:i+B] for i in plan)==old
partial=bytearray(old)
for i in range(8):
 o=i*4*B+B-7
 partial[o:o+B+17]=bytes((17*j+19*i+37)%251+1 for j in range(B+17))
dsync=bytearray(old);dsync[7:24]=b'\x71'*17;dsync[B-7:2*B+10]=b'\xa1'*(B+17)
r1=bytearray(old);r1[17:36]=b'\x41'*19;r2=r1.copy();r2[23:36]=b'\xb7'*13
def exact(raw,w,mixed=False):
 want=bytearray(seed)
 for i,p in enumerate(plan):
  new=w[i*B:(i+1)*B];a=raw[p:p+B];prior=old[i*B:(i+1)*B]
  assert a==new or mixed and a==prior,(i,mixed)
  want[p:p+B]=a
 want[base:base+J]=raw[base:base+J]
 assert raw==want
def certs(raw,spec):
 first=1;cursor=0
 for epoch,(ranges,want) in enumerate(spec,1):
  c=block(raw,1+epoch);assert sealed(c,b'RNTFPC01');header(c,b'RNTFPC01')
  n=len(ranges);cnt=sum(k for _,k in ranges);p=(epoch,first,cursor,n,cnt,1,cnt+1)
  assert struct.unpack_from('<QQQIIII',c,64)==p
  h=block(raw,16+cursor);assert crc(h)==u32(c,104);header(h,b'RNTFPH01');assert struct.unpack_from('<QQQIIII',h,64)==p
  expected=dict(ranges);at=128+40*n;q=cursor+1
  for i in range(n):
   owner_,seq_,off,length,k=struct.unpack_from('<QQQQI',h,128+40*i);assert (owner_,seq_,length)==(num,seq,k*B);assert expected.pop(off)==k
   for j in range(k):
    b=want[off+j*B:off+(j+1)*B]
    assert block(raw,16+q)==b and struct.unpack_from('<QI',h,at)==(plan[off//B+j],crc(b)) and not any(h[at+12:at+16]);q+=1;at+=16
  assert not expected and not any(h[at:]);cursor+=cnt+1;first+=n
 for e in range(len(spec)+1,15):assert not sealed(block(raw,e+1),b'RNTFPC01')
 return first-1
def srange(k,n=1):return set(range((base+k*B)//512,(base+(k+n)*B)//512))
def trace(tag,label='BUFFER_TRACE'):
 txt=next((D/tag).glob('*.log')).read_text();t=txt.split(label+'_BEGIN')[1].split(label+'_END')[0]
 fs=[(m.start(),int(m[1])) for m in re.finditer(r'block_rq_complete: \d+,\d+ F\w* \(\) \d+ \+ 0 .*?\[(-?\d+)\]',t)]
 ws=[(m.start(),*map(int,m.groups())) for m in re.finditer(r'block_rq_complete: \d+,\d+ W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t) if int(m[2])]
 return txt,fs,ws
def phases(tag,sets,status):
 _,fs,ws=trace(tag);assert [x[1] for x in fs]==status
 actual=[set() for _ in sets]
 for at,sec,n,e in ws:
  i=sum(x[0]<at for x in fs);v=set(range(sec,sec+n));assert not e and i<len(actual) and not actual[i]&v;actual[i]|=v
 assert actual==sets
 print(tag,'sectors',[len(q) for q in actual],'FF',status)
pr=[([(4*i*B,3) for i in range(8)],partial)]
dsp=[([(0,3)],dsync)]
rd=[([(0,1)],r1), ([(0,1)],r2)]
cases=[('volatile-cut','volatile-recover',[],old,[],[]),('fence-cut','fence-cut-recover',pr,partial,[srange(16,25),srange(2)],[0,0]),('syncfs-cut','syncfs-cut-recover',pr,partial,[srange(16,25),srange(2)],[0,0]),('dsync-cut','dsync-recover',dsp,dsync,[srange(16,4),srange(2)],[0,0]),('redirty-cut','redirty-recover',rd,r2,[srange(16,2),srange(2),srange(18,2),srange(3)],[0]*4),('postflush-fail','postflush-recover',pr,partial,[srange(16,25),srange(2)],[0,-5])]
for tag,recovery,spec,w,sets,status in cases:
 raw=read(D/tag/'volume.img');exact(raw,old);assert tail(raw)[1:]==(0,0,0);member=certs(raw,spec);phases(tag,sets,status)
 rec=read(D/recovery/'volume.img');exact(rec,w);assert tail(rec)[2]==member
 assert 'PACKED_BUFFERED_GUEST=PASS' in next((D/recovery).glob('*.log')).read_text()
for tag,recovery,k,status in [('payload-fail','payload-recover',16,[]),('marker-fail','marker-recover',2,[0])]:
 raw=read(D/tag/'volume.img');exact(raw,old);certs(raw,[]);_,fs,ws=trace(tag)
 assert [x[1] for x in fs]==status and any(s<=min(srange(k))<s+n and err==-5 for _,s,n,err in ws)
 rec=read(D/recovery/'volume.img');exact(rec,old);assert tail(rec)[2]==0
 print(tag,'explicit failed sector, no cert, old native exact')
for tag,recovery,sector,mixed in [('worker-fail','worker-recover',plan[0]//512,True),('tail-fail','tail-recover',base//512,False)]:
 raw=read(D/tag/'volume.img');exact(raw,partial,mixed);assert certs(raw,pr)==8;_,fs,ws=trace(tag)
 assert any(s<=sector<s+n and err==-5 for _,s,n,err in ws)
 rec=read(D/recovery/'volume.img');exact(rec,partial);assert tail(rec)[2]==8
 print(tag,'explicit post-ACK failed sector, native exact')
raw=read(D/'warm/volume.img');exact(raw,partial);assert tail(raw)[2]==8;phases('warm',[srange(16,25),srange(2)],[0,-5]);_,fs,ws=trace('warm','WARM_TRACE');assert fs and ws and fs[0][1]==0 and fs[0][0]<min(x[0] for x in ws)
raw=read(N/'close-drain/volume.img');exact(raw,partial);assert tail(raw)[2]==8
E=H/'rust-ntfs-kernel-redo/tmp/redo-m2-suite-7x_9bf2w/seed/volume.img';assert sha(E)=='b2af1c2e9004ac59f951ce55b690d80f4ea010fca7558b6217ddeb5a12565d6a'
before=read(E);raw=read(N/'eof-clean/volume.img');expected=bytearray(before);runs=mapping(E,'large.bin');j= mapping(E,'.rustntfs-journal')
for logical,physical,count in runs:
 l=logical*B;p=physical*B
 for off,data in [(255123-17,b'\x55'*17),(B-7,b'\x91'*(B+17))]:
  a=max(l,off);b=min(l+count*B,off+len(data))
  if a<b:expected[p+a-l:p+b-l]=data[a-off:b-off]
p=j[0][1]*B;expected[p:p+J]=raw[p:p+J];assert raw==expected
assert mapping(N/'eof-clean/volume.img','large.bin')==runs
print('PEER_BUFFERED_LITERAL_RAW_PASS all cases, exact raw non-anchor contents, mapped target, CRC, ordinary volatile vs committed phases, warm guard, EOF slack')
