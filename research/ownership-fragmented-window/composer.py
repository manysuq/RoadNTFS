#!/usr/bin/env python3
from pathlib import Path
import sys,struct,os,shutil
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'ownership-native-discovery'))
import discovery as disc
e=disc.e;fg=e.fg;rg=e.rg;nt=rg.nt;B=4096;R=fg.R
TAGS=[b'RNFWMD01',b'RNFWHD01',b'RNFWCK01']
def wire(cookie,kind,*a,**kw):
 x=bytearray(fg.wire(cookie,kind,*a,**kw));x[:8]=TAGS[kind];struct.pack_into('<I',x,B-4,rg.typed.crc(x[:-4]));return bytes(x)
def prepare(t,split,v,res,shape):
 f=disc.prepare(t,split,v,res,shape);img=f['image']
 with img.open('r+b')as fp:
  for kind,n in [(1,0),(0,4),(2,8)]:fp.seek(f['ranges'][2]+n*B);fp.write(wire(f['cookie'],kind,0,0)*2)
  fp.flush();os.fsync(fp.fileno())
 return f
def build(dst):
 disc.setup(dst);shutil.copyfile(D/'window.rs',dst/'window_ownership.rs')
 p=dst/'pool_map.rs';p.write_text(p.read_text()+'\n'+(D/'adapter.rs').read_text())
 p=dst/'native_origins.rs';s=p.read_text();p.write_text(R(s,'{Error, Map, PairEncoder','{Error, WindowMap as Map, PairEncoder'))
 p=dst/'guest_swap_rust.rs';s=p.read_text();i=s.index('fn ps_map(bytes:');j=s.index('#[inline(never)]\nfn range_record',i);p.write_text(s[:i]+(D/'wire_ffi.rs').read_text()+'\n'+s[j:])
 p=dst/'pool_map.h';p.write_text((D/'lookup.h').read_text())
 p=dst/'guest_swap_kernel.h';s=p.read_text();i=s.index('    memcpy(w->prior,mnt->range_side,RMASK);memcpy(w->next,w->prior,RMASK);');j=s.index('    rc=expected(mnt,w,epoch);',i)
 s=s[:i]+'''    memcpy(w->prior,mnt->range_side,RMASK);
    {size_t start=folio_pos(batch->folios[0])/B;if(!batch->count||batch->count>PS_K||start>=PS_N||batch->count>PS_N-start){rc=-EOPNOTSUPP;goto out;}
     for(i=0;i<batch->count;i++)if(folio_pos(batch->folios[i])/B!=start+i){rc=-EUCLEAN;goto out;}
     rc=rntfs_window_propose(w->prior,start,batch->count,w->next);if(rc)goto out;}
'''+s[j:]
 i=s.index('    for(i=0;i<batch->count;i++){\n        size_t v=folio_pos(batch->folios[i])/B;\n        rc=rntfs_write_disk_raw');j=s.index('    pr_info("RANGE_DATA',i)
 s=s[:i]+'    rc=wf_data(sb,w->next,batch);if(rc)goto out;\n'+s[j:]
 s=R(s,'struct_size(mnt->buffered_work,data,SWAP_BYTES)','struct_size(mnt->buffered_work,data,PS_K*B)');s=R(s,'mnt->buffered_work->capacity=RNTFS_ARENA_WB_PAGES;','mnt->buffered_work->capacity=PS_K;');p.write_text(s)
 p=dst/'vfs.c';s=p.read_text();q='if(b->count==b->capacity || (!adjacent && b->nr==b->member_capacity))';p.write_text(R(s,q,'if(b->count==b->capacity || (b->count && folio_pos(b->folios[b->count-1])+RNTFS_SCRATCH!=pos) || (!adjacent && b->nr==b->member_capacity))'))
 p=dst/'session_wire.h';s=p.read_text()
 for a,b in zip(fg.TAGS,TAGS):assert s.count(a.decode())==2;s=s.replace(a.decode(),b.decode())
 p.write_text(s)
if __name__=='__main__':
 import tempfile
 with tempfile.TemporaryDirectory()as tmp:
  p=Path(tmp)/'src';build(p);rg.base.build(p,Path(os.environ['RK_SWAP_MODULES']))
 print('FRAGMENTED_WINDOW_BUILD_PASS')
