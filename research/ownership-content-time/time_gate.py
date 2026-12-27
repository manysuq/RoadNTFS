#!/usr/bin/env python3
"""Bind a successful write revision and its wall time to the same DATA choice."""
from pathlib import Path
import tempfile,sys,struct,os
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'ownership-write-times'))
import observe
w=observe.w;sl=w.sl;rg=sl.rg;B=4096;R=sl.R
TAGS=(b'RNTMMF01',b'RNTMHD01',b'RNTMCK01')
def wire(cookie,kind,*a,**kw):
 d=bytearray(sl.wire(cookie,kind,*a,**kw));d[:8]=TAGS[kind];struct.pack_into('<I',d,B-4,rg.typed.crc(d[:-4]));return bytes(d)
def gen(t,split,v,res):
 f=sl.gen(t,split,v,res)
 with f['image'].open('r+b')as fp:
  for kind,n in [(1,0),(0,4),(2,8)]:fp.seek(f['ranges'][2]+n*B);fp.write(wire(f['cookie'],kind,0,0)*2)
  fp.flush();os.fsync(fp.fileno())
 return f
def instrument(dst,f):
 w.instrument(dst,f)
 p=dst/'vfs.c';s=p.read_text()
 s=R(s,'    u8 range_side[512];','    struct rntfs_dirtystamp {u64 rank,ticks;} *time_folio;\n    struct rntfs_dirtystamp time_call; /* protected by inode write lock */\n    u8 range_side[512];')
 s=R(s,'    size_t capacity,member_capacity,count,nr;','    struct rntfs_dirtystamp time_batch;\n    size_t capacity,member_capacity,count,nr;')
 s=R(s,'    if (copied)folio_mark_dirty(folio);','''    if (copied){
        /* The folio lock binds its exact successful mutation to the timestamp.
         * The writer also holds inode_lock until generic_perform_write ends. */
        if(mnt->typed_ready){
            struct timespec64 now=rntfs_ntfs_timestamp(mnt->time_call.ticks);
            mnt->time_folio[folio_pos(folio)/RNTFS_SCRATCH]=mnt->time_call;
            inode_set_mtime_to_ts(mapping->host,now);inode_set_ctime_to_ts(mapping->host,now);
        }
        folio_mark_dirty(folio);
    }''')
 s=R(s,'    b->count=0;b->nr=0;','    b->count=0;b->nr=0;b->time_batch=(struct rntfs_dirtystamp){};')
 s=R(s,'        addr=kmap_local_folio(folio,0);memcpy(b->data+', '''        if(mnt->typed_ready){struct rntfs_dirtystamp mark=mnt->time_folio[pos/RNTFS_SCRATCH];
         if(mark.rank>b->time_batch.rank)b->time_batch=mark;}
        addr=kmap_local_folio(folio,0);memcpy(b->data+''')
 s=R(s,'    if(mnt->buffered_work) {','    kvfree(mnt->time_folio);mnt->time_folio=NULL;\n    if(mnt->buffered_work) {')
 p.write_text(s)
 p=dst/'guest_swap_kernel.h';s=p.read_text()
 s=R(s,'    if(!mnt->buffered_work||!mnt->redo_scratch)return -ENOMEM;','''    mnt->time_folio=kvcalloc(PS_N,sizeof(*mnt->time_folio),GFP_NOFS);
    if(!mnt->time_folio||!mnt->buffered_work||!mnt->redo_scratch)return -ENOMEM;
    mnt->time_call.rank=get_unaligned_le64(mnt->range_side+496);''')
 s=R(s,'    WRITE_ONCE(data->write_verified,true);','''    if(mnt->time_call.rank==U64_MAX){rc=-EOVERFLOW;goto out;}
    rc=rntfs_ticks(current_time(inode),&mnt->time_call.ticks);if(rc)goto out;
    ++mnt->time_call.rank;
    WRITE_ONCE(data->write_verified,true);''')
 s=R(s,'    rc=expected(mnt,w,epoch);if(rc)goto out;','''    {
        u64 prev=get_unaligned_le64(w->prior+496);
        if(!batch->time_batch.rank){rc=-EUCLEAN;goto out;}
        if(prev>batch->time_batch.rank)memcpy(w->next+496,w->prior+496,16);
        else{put_unaligned_le64(batch->time_batch.rank,w->next+496);
             put_unaligned_le64(batch->time_batch.ticks,w->next+504);}
    }
    rc=expected(mnt,w,epoch);if(rc)goto out;''')
 p.write_text(s)
 p=dst/'session_wire.h';s=p.read_text()
 for a,b in zip(sl.M,TAGS):assert s.count(a.decode())==2;s=s.replace(a.decode(),b.decode())
 p.write_text(s)
 p=dst/'pool_map.rs';s=p.read_text();s=R(s,'if b.iter().all(|n| *n == 0)', 'if b[..496].iter().all(|n| *n == 0)');s=R(s,'if b[at..].iter().any(|x| *x != 0)', 'if b[at..496].iter().any(|x| *x != 0)');p.write_text(s)
 p=dst/'times_write.rs';p.write_text(R(p.read_text(),'fn si_location(record:', 'pub(crate) fn si_location(record:'))
 p=dst/'guest_swap_rust.rs';s=p.read_text()
 s=R(s,' pool_map::Map::parse(bytes).map_err(|_|EUCLEAN)',''' let rank=u64_at(bytes,496)?;let ticks=u64_at(bytes,504)?;
 if (rank==0&&ticks!=0)||ticks>i64::MAX as u64{return Err(EUCLEAN);}
 pool_map::Map::parse(bytes).map_err(|_|EUCLEAN)''')
 s=R(s,'let old=ps_map(a)?;let new=ps_map(b)?;old.exact_successor','''let old=ps_map(a)?;let new=ps_map(b)?;
 let r0=u64_at(a,496)?;let r1=u64_at(b,496)?;
 if r1==0||r1<r0||(r1==r0&&a[504..]!=b[504..]){return Err(EUCLEAN);}
 old.exact_successor''')
 idx=s.index('fn range_record(');off=s.index('    let at=usize::from(u16_at(rec,4)?);',idx)
 s=s[:off]+'''    if owner==0 && u64_at(mask,496)?!=0 {
        let t=u64_at(mask,504)?;let at=namespace::times_write::si_location(rec,u16_at(rec,16)?)?;
        let stamp=t.to_le_bytes();rec.get_mut(at+8..at+16).ok_or(EUCLEAN)?.copy_from_slice(&stamp);rec.get_mut(at+16..at+24).ok_or(EUCLEAN)?.copy_from_slice(&stamp);
    }
'''+s[off:];p.write_text(s)
if __name__=='__main__':
 v,res=rg.payload();k=Path(os.environ['RK_SWAP_MODULES'])
 with tempfile.TemporaryDirectory()as tmp:
  t=Path(tmp);f=gen(t,True,v,res[:64*B]);instrument(t/'src',f);rg.base.build(t/'src',k)
 print('CONTENT_STAMP_MODULE_BUILT')
