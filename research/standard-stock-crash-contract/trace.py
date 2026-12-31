#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Bounded parser/oracle for successful QEMU 11.1.4 blklogwrites traces.
No devices, mounts, QMP, privilege changes or application write authority.
All replay outputs are exclusively newly created synthetic regular files.
Based on official QEMU v11.1.4 block/blklogwrites.c.
This records *completed block requests*, not a physical power-loss record.
Reject FUA/discard/mark/unknown flags (virtio guest must report FUA=0).
The capture caller must establish successful guest and no lower errors;
QEMU logs the underlying request even if it failed.
"""
from pathlib import Path
from dataclasses import dataclass
import os,stat,struct,hashlib
B=512
MAGIC=0x6A736677736872
VERSION=1
FLUSH=1
MAX_ENTRIES=8192
MAX_PAYLOAD=64<<20
IMAGE_BYTES=128<<20
class TraceError(ValueError):pass
def need(ok,msg):
 if not ok:raise TraceError(msg)
@dataclass(frozen=True)
class Entry:
 sector:int
 n:int
 flags:int
 data:bytes
 @property
 def off(self):return self.sector*B
 @property
 def size(self):return self.n*B
 @property
 def is_flush(self):return self.flags==FLUSH
def regular(p:Path,size=None):
 st=p.lstat()
 need(stat.S_ISREG(st.st_mode)and st.st_nlink==1 and not p.is_symlink(),'not a private regular file')
 if size is not None:need(st.st_size==size,'wrong image size')
 return st
def parse(p:Path,volume=IMAGE_BYTES):
 st=regular(p);need(volume>0 and volume%B==0 and volume<=IMAGE_BYTES,'volume bounds')
 need(st.st_size>=B and st.st_size<=MAX_PAYLOAD+MAX_ENTRIES*B+B+(128<<20),'trace file bounds')
 with p.open('rb',buffering=0)as fp:
  def take(n):
   need(0<=n<=MAX_PAYLOAD,'read bounds')
   data=fp.read(n);need(len(data)==n,'truncated log');return data
  h=take(B);magic,version,n,sector=struct.unpack_from('<QQQI',h)
  need(magic==MAGIC and version==VERSION and sector==B and not any(h[28:]),'unsupported log super')
  need(0<n<=MAX_ENTRIES,'entry count')
  entries=[];payload=0
  for i in range(n):
   h=take(B);start,count,flags,z=struct.unpack_from('<QQQQ',h)
   need(z==0 and not any(h[32:]),'unsupported entry metadata')
   need(flags in (0,FLUSH),'unsupported flags (FUA/discard/mark rejected)')
   if flags==FLUSH:
    need(start==count==0,'bad flush entry');entries.append(Entry(0,0,FLUSH,b''));continue
   need(count>0 and start<volume//B and count<=volume//B-start,'write range')
   size=count*B;payload+=size;need(payload<=MAX_PAYLOAD,'payload cap')
   entries.append(Entry(start,count,0,take(size)))
  # Capture log is a fresh sparse regular file, never append/reused. A
  # nonzero entry after the recorded super-count is a truncated/uncertain
  # captured history, not a clean trace to use for crash reconstruction.
  while True:
   tail=fp.read(1<<20)
   if not tail:break
   need(not any(tail),'nonzero uncounted log tail')
 return tuple(entries)
def apply(image:bytearray,e:Entry):
 if e.is_flush:return
 need(e.off>=0 and e.size==len(e.data)>0 and e.off<=len(image)-e.size,'write bounds')
 image[e.off:e.off+e.size]=e.data
def replay(seed:bytes,entries,upto=None):
 n=len(entries)if upto is None else upto
 need(0<=n<=len(entries),'prefix bounds')
 out=bytearray(seed)
 for e in entries[:n]:apply(out,e)
 return out
def flushed_prefix(entries,upto):
 need(0<=upto<=len(entries),'prefix bounds')
 return max((i+1 for i,e in enumerate(entries[:upto])if e.is_flush),default=0)
@dataclass(frozen=True)
class Cut:
 kind:str
 prefix:int
 selected:tuple[int,...]=()
 tear:int=0
def image_for(seed,entries,cut:Cut):
 # Ordered-prefix models full persisted preceding requests. A stable-only
 # model discards all writes after the latest observed flush. Selected
 # model explicitly chooses a subset in their recorded order after that
 # flush, never drops an earlier completed flush. Torn-sector model keeps
 # only the specified number of 512-byte sectors at the next write.
 need(0<=cut.prefix<=len(entries),'cut prefix')
 if cut.kind=='prefix':
  need(not cut.selected and not cut.tear,'bad prefix cut');return replay(seed,entries,cut.prefix)
 stable=flushed_prefix(entries,cut.prefix)
 if cut.kind=='stable-only':
  need(not cut.selected and not cut.tear,'bad stable cut');return replay(seed,entries,stable)
 if cut.kind=='selected':
  need(not cut.tear and tuple(sorted(set(cut.selected)))==cut.selected,'bad subset order')
  need(all(stable<=i<cut.prefix and not entries[i].is_flush for i in cut.selected),'subset outside volatile epoch')
  out=replay(seed,entries,stable)
  for i in cut.selected:apply(out,entries[i])
  return out
 if cut.kind=='tear':
  need(not cut.selected and cut.prefix<len(entries),'bad torn cut')
  e=entries[cut.prefix];need(not e.is_flush and 0<cut.tear<e.n,'bad torn length')
  out=replay(seed,entries,cut.prefix);apply(out,Entry(e.sector,cut.tear,0,e.data[:cut.tear*B]));return out
 raise TraceError('unknown cut')
def cases(entries,max_cases=40):
 """Representative crash images, recorded-order cuts, not exhaustive hardware.
 Prioritize all flush boundaries, then every write if under the bound; choose
 one selected volatile and torn prefixes of multi-sector writes. Explicitly
 fail if the required boundary list would exceed the resource cap.
 """
 need(1<=max_cases<=128,'case count cap')
 mandatory=[Cut('prefix',0),Cut('prefix',len(entries))]
 for i,e in enumerate(entries):
  if e.is_flush:mandatory.extend([Cut('prefix',i),Cut('prefix',i+1)])
 mandatory=list(dict.fromkeys(mandatory));need(len(mandatory)<=max_cases,'too many mandatory flush boundaries')
 optional=[]
 # At each epoch end, test a stable-only rollback and one alternate
 # recorded-order subset, and a torn prefix of the first multi-sector write.
 prev=0
 for end in [i for i,e in enumerate(entries)if e.is_flush]+[len(entries)]:
  if end>prev:
   optional.append(Cut('stable-only',end))
   ws=[i for i in range(prev,end)if not entries[i].is_flush]
   if len(ws)>1:optional.append(Cut('selected',end,tuple(ws[1::2])))
   multi=next((i for i in ws if entries[i].n>1),None)
   if multi is not None:optional.append(Cut('tear',multi,tear=1))
  prev=end+1
 optional.extend(Cut('prefix',i+1)for i,e in enumerate(entries)if not e.is_flush)
 combined=list(dict.fromkeys(mandatory+optional))
 return tuple(combined[:max_cases]),len(combined)
def emit_new(path:Path,image:bytes):
 need(len(image)==IMAGE_BYTES,'image size')
 with path.open('xb',buffering=0)as fp:
  need(fp.write(image)==len(image),'short output');os.fsync(fp.fileno())
 regular(path,IMAGE_BYTES)
def digest(b):return hashlib.sha256(b).hexdigest()
