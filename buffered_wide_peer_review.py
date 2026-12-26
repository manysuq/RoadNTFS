#!/usr/bin/env python3
"""Independent literal verifier for actual cold short-copy, wide and max WB.
No peer harness imports, only retained regular synthetic guest images/logs."""
import argparse,pathlib,subprocess,re,hashlib,struct,stat
B=4096;J=274*B;SIZE=16*1024*1024;PART=32*B
p=argparse.ArgumentParser();p.add_argument('normal',type=pathlib.Path);p.add_argument('delayed',type=pathlib.Path);o=p.parse_args()
root=pathlib.Path.home()/'projects/rust-ntfs-kernel-packed-buffered-wide/tmp'
seed_path=root/'packed-buffered-stream-seed-control/volume.img'
def read(p):
 assert p.is_file() and stat.S_ISREG(p.stat().st_mode);return p.read_bytes()
seed=read(seed_path);assert hashlib.sha256(seed).hexdigest()=='833df24acffe7c7b28e6571eb35de8373b4b2a401675e1370a7cdbbba9edfa64'
def mapping(p,name):return [(int(a)*B,int(b)*B,int(c)*B) for a,b,c in re.findall(r'^\s*(\d+)\s+(\d+)\s+(\d+)\s*$',subprocess.check_output(['ntfscluster','-F','/'+name,str(p)],text=True),re.M)]
runs=mapping(seed_path,'stream.bin');plan=[p+i*B for l,p,n in runs for i in range(n//B)];assert len(plan)==4096 and len(set(plan))==4096 and sum(n for l,p,n in runs)==SIZE
jr=mapping(seed_path,'.rustntfs-journal');base=jr[0][1];assert jr==[(0,base,J)] and not any(seed[base:base+J])
text=subprocess.check_output(['ntfsinfo','-F','/stream.bin',str(seed_path)],text=True);owner=int(re.search(r'Dumping Inode (\d+)',text)[1]);seq=int(re.search(r'MFT Record Seq\. Numb\.:\s*(\d+)',text)[1])
old=b''.join(seed[p:p+B] for p in plan);assert old==bytes((17*i+9)%251+1 for i in range(SIZE))
table=[]
for a in range(256):
 for _ in range(8):a=(a>>1)^(0x82f63b78 if a&1 else 0)
 table.append(a)
def crc(data):
 c=0xffffffff
 for b in data:c=(c>>8)^table[(c^b)&255]
 return c^0xffffffff
def u64(b,p):return struct.unpack_from('<Q',b,p)[0]
def u32(b,p):return struct.unpack_from('<I',b,p)[0]
def block(raw,k):return raw[base+k*B:base+(k+1)*B]
def pool(raw,k):return block(raw,16+k%258)
def marker(raw,e):return block(raw,2+(e-1)%14)
def sealed(b,magic):return b[:8]==magic and crc(b[:-4])==u32(b,B-4)
def header(b,magic):
 assert b[:8]==magic and u32(b,8)==1 and (u64(b,16),u64(b,24))==(base,J) and struct.unpack_from('<II',b,112)==(14,258)
def tail(raw):
 ws=[]
 for i in (0,1):
  b=block(raw,i)
  if sealed(b,b'RNTFPT01'):
   header(b,b'RNTFPT01');g,e,m,p=struct.unpack_from('<QQQQ',b,64); assert (g-1)%2==i;ws.append((g,e,m,p))
 assert ws and (len(ws)==1 or abs(ws[0][0]-ws[1][0])==1)
 return max(ws)
def want(*ranges):
 out=bytearray(old)
 for off,n,step in ranges:out[off:off+n]=bytes((37*i+(i>>7)+step*19+11)%251+1 for i in range(off,off+n))
 return bytes(out)
def exact(path,w,mixed=False):
 raw=read(path);exp=bytearray(seed)
 for i,p in enumerate(plan):
  new=w[i*B:(i+1)*B];a=raw[p:p+B];prior=old[i*B:(i+1)*B]
  assert a==new or mixed and a==prior,(i,mixed)
  exp[p:p+B]=a
 exp[base:base+J]=raw[base:base+J];assert raw==exp
 assert mapping(path,'stream.bin')==runs and mapping(path,'.rustntfs-journal')==jr
 return raw
def cert(raw,ep,first,start,cap,off,w):
 c=marker(raw,ep);assert sealed(c,b'RNTFPC01');header(c,b'RNTFPC01')
 n=cap//32;h=(128+40*n+16*cap+B-1)//B;shape=(ep,first,start,n,cap,h,cap+h)
 assert struct.unpack_from('<QQQIIII',c,64)==shape
 rich=b''.join(pool(raw,start+i) for i in range(h));assert crc(rich)==u32(c,104);header(rich,b'RNTFPH01');assert struct.unpack_from('<QQQIIII',rich,64)==shape
 q=start+h;at=128+40*n
 for i in range(n):
  o=off+i*PART;assert struct.unpack_from('<QQQQI',rich,128+40*i)==(owner,seq,o,PART,32)
  for j in range(32):
   b=w[o+j*B:o+(j+1)*B];assert pool(raw,q)==b and struct.unpack_from('<QII',rich,at)==(plan[o//B+j],crc(b),0)
   q+=1;at+=16
 assert q==start+cap+h and not any(rich[at:])
def sec(p,n=1):return set(range(p//512,p//512+8*n))
def phase_set(ep,start,cap):
 h=(128+40*(cap//32)+16*cap+B-1)//B
 return [set().union(*(sec(base+(16+(start+i)%258)*B) for i in range(cap+h))),sec(base+(2+(ep-1)%14)*B)]
def log(d):return next(d.glob('*.log')).read_text()
def trace(d):
 t=log(d).split('WIDE_TRACE_BEGIN')[1].split('WIDE_TRACE_END')[0]
 fs=[(m.start(),int(m[1])) for m in re.finditer(r'block_rq_complete: \d+,\d+ F\w* \(\) \d+ \+ 0 .*?\[(-?\d+)\]',t)]
 ws=[(m.start(),*map(int,m.groups())) for m in re.finditer(r'block_rq_complete: \d+,\d+ W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t) if int(m[2])]
 return fs,ws
def phases(d,sets):
 fs,ws=trace(d);assert [v for _,v in fs]==[0]*len(sets)
 actual=[set() for _ in sets]
 for pos,p,n,e in ws:
  i=sum(x<pos for x,_ in fs);q=set(range(p,p+n));assert not e and i<len(actual) and not actual[i]&q;actual[i]|=q
 assert actual==sets
 print(d.name,list(map(len,actual)),'FF',len(fs))
def native(d):
 assert 'BUFFERED_WIDE_GUEST=PASS' in log(d) and 'independent native RO after final' in log(d)
short=bytearray(old);short[:B//2]=b'\x6a'*(B//2);short[2*B:3*B]=b'\x7b'*B
d=o.normal/'fast-short';r=exact(d/'volume.img',bytes(short));assert tail(r)[2]==2 and 'SHORT_COPY_RC=2048 errno=0' in log(d) and 'full_new=1 short_fix=1 fill_reads=1' in log(d);native(d)
print('actual confirmed short 2048 prefix + old suffix, full cold second page, exact native')
d=o.normal/'fast-short-read-fail';w=bytearray(old);w[2*B:3*B]=b'\x7b'*B
r=exact(d/'volume.img',bytes(w));assert tail(r)[2]==1
txt=log(d);assert 'SHORT_READ_FAIL_RC=-1 errno=5' in txt and 'full_new=1 short_fix=0 fill_reads=2' in txt and 'no accepted dirty data after short-copy failure' in txt
f,ws=trace(d);assert f==[] and ws==[]
t=txt.split('WIDE_TRACE_BEGIN')[1].split('WIDE_TRACE_END')[0]
reads=[tuple(map(int,m.groups())) for m in re.finditer(r'block_rq_complete: \d+,\d+ R\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t)]
assert reads==[(plan[0]//512,8,-5),(plan[0]//512,8,0)],reads
native(d);print('actual short-copy suffix READ EIO then OLD complete refill; zero WRITE/FF before later valid full page; native exact')
for name,cap in [('wide',128),('max',256)]:
 unit=cap*B;pref=2 if cap==128 else 1;stride=cap+(128+40*(cap//32)+16*cap+B-1)//B
 assert pref*stride==258
 w=want((0,unit,1));d=o.normal/(name+'-clean');r=exact(d/'volume.img',w);assert tail(r)[2]==cap//32;native(d)
 d=o.delayed/(name+'-cut');r=exact(d/'volume.img',old);assert tail(r)[1:]==(0,0,0);cert(r,1,1,0,cap,0,w);phases(d,phase_set(1,0,cap))
 d=o.delayed/(name+'-cut-recover');r=exact(d/'volume.img',w);assert tail(r)[2]==cap//32;native(d)
 length=pref*unit;prior=want((0,length,1));both=want((0,length,1),(length,unit,2))
 home=set().union(*(sec(x) for x in plan[:length//B]));sets=[]
 for i in range(pref):sets+=phase_set(i+1,i*stride,cap)
 d=o.delayed/(name+'-pressure-cut');r=exact(d/'volume.img',prior);assert tail(r)[1:]==(pref,8,258);cert(r,pref+1,9,258,cap,length,both);assert 'actual full-pool writeback capacity wait' in log(d);phases(d,sets+[home,sec(base)]+phase_set(pref+1,258,cap))
 d=o.delayed/(name+'-pressure-recover');r=exact(d/'volume.img',both);assert tail(r)[2]==8+cap//32;native(d)
 d=o.delayed/(name+'-pressure-fail');r=exact(d/'volume.img',prior,mixed=True);assert tail(r)[1:]==(0,0,0)
 for i in range(pref):cert(r,i+1,1+i*cap//32,i*stride,cap,i*unit,prior)
 assert not sealed(marker(r,pref+1),b'RNTFPC01')
 fs,ws=trace(d);assert [v for _,v in fs]==[0]*len(sets)
 actual=[set() for _ in sets];errors=[]
 for pos,p,n,e in ws:
  i=sum(x<pos for x,_ in fs);q=set(range(p,p+n))
  if i<len(sets):assert not e and q<=sets[i] and not actual[i]&q;actual[i]|=q
  else:assert q<=home;errors.append((p,n,e))
 assert actual==sets and any(p<=plan[0]//512<p+n and e==-5 for p,n,e in errors) and 'actual full-pool writeback capacity wait' in log(d)
 d=o.delayed/(name+'-pressure-fail-recover');r=exact(d/'volume.img',prior);assert tail(r)[2]==8;native(d)
 print('wide/max exact raw/cert/CRC, wrap capacity and terminal HOME failure',name)
print('INDEPENDENT_BUFFERED_WIDE_ALL_PASS')
