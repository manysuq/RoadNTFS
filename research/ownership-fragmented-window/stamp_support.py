# SPDX-License-Identifier: GPL-2.0-only
"""Shared VFS, DATA-snapshot and native STANDARD_INFORMATION stamp engine.
Derived from the qualified content-time-ledger path. Each physical native FILE
group remains a single complete update; no second, unjournalled HOME writer.
"""
def add_capture(dst,R):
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
