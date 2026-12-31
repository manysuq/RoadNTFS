#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Independent bounded raw NTFS 512/4096/1024 fixture audit.
No native driver or parser called. Plain single-record stream mappings only;
unsupported attribute lists are explicitly not a clean verdict.
Scope: boot/MFT USA+active bitmap/cluster owner uniqueness/allocation/dirty
flags and root-parent FILE_NAME links; NOT full filesystem fsck or I30 tree.
"""
import struct,hashlib
B=4096;S=512;R=1024
MAX_RECORDS=8192
MAX_STREAM=32<<20
class AuditError(ValueError):pass
class Unsupported(AuditError):pass
def ck(ok,msg):
 if not ok:raise AuditError(msg)
def get(b,o,fmt):
 ck(o>=0 and o+struct.calcsize('<'+fmt)<=len(b),'field bounds')
 return struct.unpack_from('<'+fmt,b,o)[0]
def decode(b):
 ck(len(b)==R and b[:4]==b'FILE','FILE signature')
 a=bytearray(b);off=get(a,4,'H');n=get(a,6,'H')
 ck(0<off and off+2*n<=S-2 and n==R//S+1,'FILE USA geometry')
 for i in range(1,n):
  at=i*S-2;ck(a[at:at+2]==a[off:off+2],'FILE torn USA')
  a[at:at+2]=a[off+2*i:off+2*i+2]
 return bytes(a)
def attributes(rec):
 p=get(rec,20,'H');used=get(rec,24,'I');alloc=get(rec,28,'I')
 ck(48<=p<=used<=alloc==R,'FILE attribute area')
 out=[]
 while p+4<=used:
  typ=get(rec,p,'I')
  if typ==0xffffffff:return out
  n=get(rec,p+4,'I');ck(n>=24 and n%8==0 and p+n<=used,'attribute length')
  a=rec[p:p+n];nr=a[8];nm=a[9];no=get(a,10,'H')
  ck(nr in (0,1) and (nm==0 or no>=16 and no+nm*2<=n),'attribute header')
  name=a[no:no+nm*2].decode('utf-16le',errors='strict')if nm else ''
  if typ==0x20:raise Unsupported('ATTRIBUTE_LIST outside bounded audit')
  out.append((typ,name,a));p+=n
 raise AuditError('attribute end missing')
def attr(rec,typ,name=''):
 a=[a for t,n,a in attributes(rec)if t==typ and n==name]
 ck(len(a)==1,'attribute count');return a[0]
def resident(a):
 ck(a[8]==0,'not resident');n=get(a,16,'I');o=get(a,20,'H')
 ck(o>=24 and o+n<=len(a),'resident data bounds');return a[o:o+n]
def runs(a,total):
 ck(a[8]==1 and len(a)>=64,'nonresident header')
 first=get(a,16,'Q');last=get(a,24,'Q');pos=get(a,32,'H')
 if first!=0:raise Unsupported('extended stream VCN')
 ck(64<=pos<len(a),'runlist start')
 v=first;l=0;out=[]
 while pos<len(a)and a[pos]:
  h=a[pos];pos+=1;n=h&15;d=h>>4
  ck(1<=n<=8 and d<=8 and pos+n+d<len(a),'runlist pair')
  count=int.from_bytes(a[pos:pos+n],'little');pos+=n;ck(count>0 and count<=total-v,'run length')
  phys=None
  if d:
   l+=int.from_bytes(a[pos:pos+d],'little',signed=True)
   ck(0<=l<total and count<=total-l,'run physical bounds');phys=l
  pos+=d;out.append((v,phys,count));v+=count
 ck(pos<len(a) and not a[pos] and ((out and v==last+1)or(not out and last==(1<<64)-1)),'runlist end')
 init=get(a,56,'Q');size=get(a,48,'Q');alloc=get(a,40,'Q')
 ck(init<=size and size<=v*B,'nonresident size/initialized')
 if not get(a,12,'H') and all(x[1]is not None for x in out):ck(size<=alloc<=v*B,'non-sparse allocated size')
 return out
def stream(raw,a,total,limit=MAX_STREAM):
 if a[8]==0:return resident(a)
 rr=runs(a,total);size=get(a,48,'Q');init=get(a,56,'Q')
 ck(size<=limit,'stream read cap')
 out=bytearray(size)
 for v,l,n in rr:
  off=v*B;length=min(n*B,max(0,init-off))
  if l is not None and length:out[off:off+length]=raw[l*B:l*B+length]
 return bytes(out)
def loc(rr,off,n):
 for v,l,k in rr:
  if v*B<=off and off+n<=(v+k)*B:
   ck(l is not None,'sparse MFT');return l*B+off-v*B
 raise AuditError('MFT slot outside mapped extent')
def bit(raw,n):
 ck(0<=n<len(raw)*8,'bitmap bounds');return bool(raw[n//8]&(1<<(n%8)))
def fnv(b):
 h=14695981039346656037
 for x in b:h=((h^x)*1099511628211)&((1<<64)-1)
 return f'{h:016x}'
class Volume:
 def __init__(self,raw):
  self.raw=raw
  ck(len(raw)==128<<20 and raw[3:11]==b'NTFS    ' and raw[510:512]==b'\x55\xaa','boot')
  ck(get(raw,11,'H')==S and raw[13]*S==B and get(raw,64,'b')==-10,'fixture geometry')
  self.total=get(raw,40,'Q')*S//B
  ck(0<self.total<=len(raw)//B,'volume bounds')
  start=get(raw,48,'Q')*B;mirror=get(raw,56,'Q')*B
  ck(start+R<=len(raw) and mirror+4*R<=len(raw),'MFT starts')
  rec0=decode(raw[start:start+R]);self.mft=runs(attr(rec0,0x80),self.total)
  self.n=get(attr(rec0,0x80),56,'Q')//R
  ck(1<=self.n<=MAX_RECORDS and self.n*R==get(attr(rec0,0x80),56,'Q'),'MFT initialized size')
  self.mbits=stream(raw,attr(rec0,0xb0),self.total)
  self.bitmap=stream(raw,attr(self.record(6),0x80),self.total)
  ck(len(self.bitmap)*8>=self.total and len(self.mbits)*8>=self.n,'bitmap lengths')
  self.owners={};self.names={};self.issues=[];self.active=0;self.allocated=0
  root_seq=get(self.record(5),16,'H')
  for i in range(self.n):
   at=loc(self.mft,i*R,R);wire=raw[at:at+R];inuse=bit(self.mbits,i)
   if not inuse:
    if wire[:4]==b'FILE' and get(wire,22,'H')&1:self.issues.append(['mft-bit-clear-active-header',i])
    continue
   self.active+=1
   try:rec=decode(wire)
   except AuditError as e:self.issues.append(['active-file-invalid',i,str(e)]);continue
   if not get(rec,22,'H')&1:self.issues.append(['mft-bit-set-inactive-header',i])
   if not get(rec,16,'H')or get(rec,44,'I')!=i:self.issues.append(['active-file-identity',i,get(rec,44,'I')])
   for t,n,a in attributes(rec):
    if a[8]:
     for _,l,k in runs(a,self.total):
      if l is None:continue
      for q in range(l,l+k):
       if q in self.owners:self.issues.append(['duplicate-cluster',q,self.owners[q],(i,t,n)])
       else:self.owners[q]=(i,t,n)
       if not bit(self.bitmap,q):self.issues.append(['owned-cluster-free',q,i,t])
    elif t==0x30:
     f=resident(a);ck(len(f)>=66,'FILE_NAME header');parent=get(f,0,'Q')
     if parent&((1<<48)-1)==5:
      name_len=f[64];ck(66+name_len*2<=len(f),'FILE_NAME name length')
      name=f[66:66+name_len*2].decode('utf-16le',errors='strict')
      if parent>>48!=root_seq:self.issues.append(['root-parent-seq',i,name])
      self.names.setdefault(name,set()).add(i)
  self.unowned={i for i in range(self.total)if bit(self.bitmap,i)and i not in self.owners}
  self.allocated=sum(bit(self.bitmap,i)for i in range(self.total))
  primary=resident(attr(self.record(3),0x70));ck(len(primary)>=12,'volume info')
  self.dirty=bool(get(primary,10,'H')&1)
  try:
   m=decode(raw[mirror+3*R:mirror+4*R]);mv=resident(attr(m,0x70));ck(len(mv)>=12,'mirror volume info')
   self.mirror_dirty=bool(get(mv,10,'H')&1)
  except (AuditError,UnicodeError)as e:self.mirror_dirty=None;self.issues.append(['mirror-volume-invalid',str(e)])
 def record(self,i):
  at=loc(self.mft,i*R,R);return decode(self.raw[at:at+R])
 def user(self,name):
  ids=self.names.get(name,set())
  if not ids:return None
  ck(len(ids)==1,'duplicate root FILE_NAME')
  return stream(self.raw,attr(self.record(next(iter(ids))),0x80),self.total,2<<20)
 def report(self,expected_names,seed_unowned=None):
  fs={}
  for n in expected_names:
   b=self.user(n);fs[n]=dict(state='absent')if b is None else dict(state='ok',size=len(b),sha256=hashlib.sha256(b).hexdigest(),fnv=fnv(b))
  return dict(scope='MFT/bitmap/nonresident owners/root FILE_NAME; not full I30 fsck',active=self.active,allocated=self.allocated,owners=len(self.owners),
   dirty=self.dirty,mirror_dirty=self.mirror_dirty,issues=self.issues,unowned_count=len(self.unowned),
   newly_unowned=sorted(self.unowned-seed_unowned)if seed_unowned is not None else [],files=fs)
