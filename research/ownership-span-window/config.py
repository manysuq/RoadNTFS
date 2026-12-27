#!/usr/bin/env python3
"""Positive whole-interval policy; no raw media or host devices accepted."""
from pathlib import Path
import tempfile,sys,struct,os
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-wide'))
import wide_gate as w
sl=w.sl;rg=sl.rg;nt=sl.nt;R=sl.R;K=256;B=4096
M=(b'RNSWMF02',b'RNSWHD02',b'RNSWCK02')
def gen(t,split,v,res):
 assert len(res)==K*B
 f=sl.pg.sg.generate(t,split,v,res)
 with f['image'].open('r+b') as out:
  for kind,n in [(1,0),(0,4),(2,8)]:
   x=bytearray(sl.wire(f['cookie'],kind,0,0));x[:8]=M[kind];struct.pack_into('<I',x,B-4,rg.typed.crc(x[:-4]))
   out.seek(f['ranges'][2]+n*B);out.write(x*2)
  out.flush();os.fsync(out.fileno())
 return f
def newmap():
 s=(sl.HERE/'sliding.rs').read_text();s=R(s,'pub const K: usize = 64;',f'pub const K: usize = {K};')
 i=s.index('    fn rebuild(');j=s.index('    pub fn phys(',i);s=s[:i]+(HERE/'span_impl.rs').read_text()+'\n'+s[j:]
 if '#[cfg(test)]' in s:s=s[:s.index('#[cfg(test)]')]
 return s
def setup(dst,f):
 w.instrument(dst,f);(dst/'pool_map.rs').write_text(newmap())
 p=dst/'guest_swap_rust.rs';s=p.read_text();i=s.index('#[no_mangle]\npub unsafe extern "C" fn rntfs_sl_plan');j=s.index('#[inline(never)]\nfn range_record',i);s=s[:i]+(HERE/'ffi_span.rs').read_text()+'\n'+s[j:]
 s=R(s,'if i==1{64*B as u64}', 'if i==1{256*B as u64}');p.write_text(s)
 p=dst/'pool_map.h';s=p.read_text().replace('#define PS_K 64u','#define PS_K 256u').replace('rntfs_sl_plan(const u8 *,const u16 *,size_t,u8 *)','rntfs_sl_span(const u8 *,size_t,size_t,u8 *)')
 p.write_text(s)
 p=dst/'guest_swap_kernel.h';s=p.read_text()
 i=s.index('    {u16 touched[PS_K];');j=s.index('    rc=expected(mnt,w,epoch);',i)
 s=s[:i]+'''    {size_t first=folio_pos(batch->folios[0])/B;
     if(!batch->count||batch->count>wb_pages||first>=PS_N||batch->count>PS_N-first){rc=-EOPNOTSUPP;goto out;}
     for(i=0;i<batch->count;i++)if(folio_pos(batch->folios[i])/B!=first+i){rc=-EOPNOTSUPP;goto out;}
     rc=rntfs_sl_span(w->prior,first,batch->count,w->next);if(rc)goto out;}
'''+s[j:]
 i=s.index('static int typed_buffered_setup(');s=s[:i]+'''static unsigned int wb_pages=256;
module_param(wb_pages,uint,0444);
'''+s[i:]
 s=R(s,'mnt->buffered_work=kvzalloc(struct_size(mnt->buffered_work,data,PS_K*B),GFP_NOFS);','if(wb_pages!=64 && wb_pages!=256)return -EINVAL;\n    mnt->buffered_work=kvzalloc(struct_size(mnt->buffered_work,data,wb_pages*B),GFP_NOFS);')
 s=R(s,'mnt->buffered_work->capacity=PS_K;','mnt->buffered_work->capacity=wb_pages;')
 p.write_text(s);p=dst/'vfs.c';s=p.read_text()
 q='if(b->count==b->capacity || (!adjacent && b->nr==b->member_capacity))'
 s=R(s,q,'if(b->count==b->capacity || (b->count && folio_pos(b->folios[b->count-1])+RNTFS_SCRATCH!=pos) || (!adjacent && b->nr==b->member_capacity))')
 p.write_text(s);p=dst/'session_wire.h';s=p.read_text()
 for a,b in zip(sl.M,M):assert s.count(a.decode())==2;s=s.replace(a.decode(),b.decode())
 p.write_text(s)
def goal(orig,res,group,layout,c,cap):
 n,k=4096,K;T=list(range(n));Q=list(range(n,n+k));target=bytearray(orig);spare=bytearray(res);pending={};sizes=[]
 for e in range(c):
  off=(0 if layout=="repeat" else (e//2*3+e%2) if layout=="gaps" else e)*32
  for i in range(32):
   pending[off+i]=bytes((e*61+i*37+b*11)&255 for b in range(256))*(B//256)
  if (e+1)%group:continue
  order=sorted(pending)
  windows=[];pages=[]
  for v in order:
   if len(pages)==cap or (pages and pages[-1]+1!=v):windows.append(pages);pages=[]
   pages.append(v)
  if pages:windows.append(pages)
  for pages in windows:
   sizes.append(len(pages));a=pages[0];nn=len(pages)
   spare[:nn*B]=target[a*B:(a+nn)*B];target[a*B:(a+nn)*B]=b''.join(pending[v] for v in pages)
   T[a:a+nn],Q[:nn]=Q[:nn],T[a:a+nn]
  pending.clear()
 assert not pending and sorted(T+Q)==list(range(n+k))
 return bytes(target),bytes(spare),T,Q,sizes
def body():
 s=(HERE.parent/'ownership-wide'/'body.c').read_text()
 s=R(s,'wide_vector=1":"typed_delay_ms=60000 wide_vector=0','wide_vector=1 wb_pages=256":"typed_delay_ms=60000 wide_vector=1 wb_pages=64')
 s=R(s,'native?"stock":vector?"vector":"scalar"','native?"stock":vector?"span256":"span64"')
 s=R(s,'int repeat=access("/repeat",F_OK)==0;','int repeat=access("/repeat",F_OK)==0;int gaps=access("/gaps",F_OK)==0;')
 s=R(s,'(repeat?0:e)*sizeof(in[e])','(repeat?0:gaps?(e/2*3+e%2):e)*sizeof(in[e])')
 return s
