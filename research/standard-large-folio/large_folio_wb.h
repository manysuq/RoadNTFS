/* SPDX-License-Identifier: GPL-2.0-only */
/* Large folio writeback: VFS selects/locks a complete owner; our independent
 * dirty map selects exactly the modified 4K blocks. A complete owner fits
 * one checked batch, never split across fences. No new DATA authority.
 */
static int slf_append_locked(struct inode *inode,struct rntfs_buffered_batch *b,
                             struct folio *folio,u16 mask,const struct lfv_shape *shape,bool *captured)
{
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct rntfs_file_data *d=inode->i_private;
    size_t i,pages=folio_nr_pages(folio),first=b->count,base=folio_pos(folio)/B;
    int rc=0;
    lockdep_assert_held(&mnt->buffered_wb_lock);
    *captured=false;
    /* All capacity/membership proved before mutating this batch. The only
     * post-mutation failure is an internal invariant; already selected
     * owners must then be completed with error, never submitted/acked. */
    if(shape->slots>b->capacity||shape->members>b->member_capacity||
       shape->slots<=b->count||shape->members<b->nr||
       shape->owners!=b->source_owners+1||b->source_owners>=ARRAY_SIZE(b->owners))
        return -EUCLEAN;
    for(i=0;i<pages;i++)if(mask&(1u<<i)){
        u64 pos=(base+i)*(u64)B;
        struct rntfs_epoch_member *last=b->nr?&b->items[b->nr-1]:NULL;
        bool adjacent=last&&last->slots<RNTFS_BUFFERED_MEMBER_PAGES&&last->off+last->len==pos;
        if(adjacent){last->len+=B;last->slots++;}
        else {
            last=&b->items[b->nr++];*last=(struct rntfs_epoch_member){
                .file_state=d->parser,.owner=inode->i_ino,.off=pos,.len=B,
                .plan=b->plan+b->count,.slots=1,.input=NULL,.sequence=inode->i_generation,
            };
        }
        b->folios[b->count]=folio;b->source_page[b->count]=i;
        b->source_first[b->count]=b->count==first;b->count++;
    }
    b->owners[b->source_owners++]=(struct rntfs_source_owner){.folio=folio,.mask=mask};
    folio_get(folio);
    b->shape=*shape;
    /* Hold owner WB before unlocking. No mutator of this folio can proceed
     * until original checked completions/fence release its one WB ref. */
    folio_start_writeback(folio);*captured=true;
    for(i=0;i<pages;i++)if(mask&(1u<<i))
        if(!test_and_clear_bit(base+i,mnt->slf_dirty))rc=-EUCLEAN;
    if(b->count!=shape->slots||b->nr!=shape->members||b->source_owners!=shape->owners||
       !b->nr||b->items[b->nr-1].slots!=shape->last_slots)rc=-EUCLEAN;
    mnt->slf_wb_owners++;mnt->slf_wb_blocks+=b->count-first;
    if((b->count-first)<pages)mnt->slf_partial_owners++;
    folio_unlock(folio);
    /* Post-capture error still owns WB/ref and is handled by batch release. */
    return rc;
}
static noinline int slf_writepages(struct address_space *mapping,struct writeback_control *wbc)
{
    struct inode *inode=mapping->host;
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct rntfs_file_data *d=inode->i_private;
    struct rntfs_buffered_batch *b=mnt->buffered_work;
    struct folio *folio=NULL;
    int error=0,saved=0;
    unsigned nofs=memalloc_nofs_save();
    mutex_lock(&mnt->buffered_wb_lock);
    if(WARN_ON_ONCE(!b||b->count||b->nr||b->source_owners||b->shape.slots||!b->borrowed||
       !b->capacity||b->capacity>ARRAY_SIZE(b->folios)||!b->member_capacity||
       b->member_capacity>ARRAY_SIZE(b->items))){
        saved=-EUCLEAN;mutex_lock(&mnt->write_lock);
        rntfs_buffered_error_locked(mnt,mapping,saved);mutex_unlock(&mnt->write_lock);
    }
    while((folio=writeback_iter(mapping,wbc,folio,&error))){
        size_t pages=folio_nr_pages(folio),i,base=0;
        u16 mask=0;
        struct lfv_shape next;
        int decision=LFV_INVALID;bool captured=false;
        if(!saved&&(READ_ONCE(mnt->write_failed)||READ_ONCE(mnt->redo_closing)||standard_fast_error(mnt)))saved=-EIO;
        if(!saved&&(!d||!READ_ONCE(d->write_verified)||!slf_bound(inode,folio)||
           !folio_test_uptodate(folio)||folio_test_dirty(folio)||folio_test_writeback(folio)))saved=-EUCLEAN;
        if(!saved){
            base=folio_pos(folio)/B;
            if(base>=PS_N||pages>PS_N-base||base+pages>EN_MAX_TARGET_PAGES||
               b->shape.slots!=b->count||b->shape.members!=b->nr||
               b->shape.owners!=b->source_owners||
               (b->nr&&(b->shape.last_slots!=b->items[b->nr-1].slots||
                b->shape.logical_end*B!=b->items[b->nr-1].off+b->items[b->nr-1].len)))saved=-EUCLEAN;
        }
        if(!saved){
            /* The folio lock prevents another writer changing these bits. */
            for(i=0;i<pages;i++)if(test_bit(base+i,mnt->slf_dirty))mask|=1u<<i;
            decision=lfv_append(&b->shape,base,pages,mask,PS_N,b->capacity,b->member_capacity,RNTFS_BUFFERED_MEMBER_PAGES,&next);
            if(decision==LFV_RETRY){
                saved=rntfs_buffered_commit(mapping,b);
                if(!saved)decision=lfv_append(&b->shape,base,pages,mask,PS_N,b->capacity,b->member_capacity,RNTFS_BUFFERED_MEMBER_PAGES,&next);
            }
            if(!saved&&decision!=LFV_OK)saved=-EUCLEAN;
        }
        if(saved){
            /* writeback_iter has cleared dirty-for-IO; terminal error,
             * no dirty-bit laundering or successful later fsync. */
            mutex_lock(&mnt->write_lock);rntfs_buffered_error_locked(mnt,mapping,saved);mutex_unlock(&mnt->write_lock);
            folio_start_writeback(folio);folio_unlock(folio);folio_end_writeback(folio);
            error=saved;continue;
        }
        /* Complete owner preflight succeeded; append cannot allocate.
         * slf_append_locked takes exactly one WB ref and unlocks on capture. */
        saved=slf_append_locked(inode,b,folio,mask,&next,&captured);
        if(saved){
            mutex_lock(&mnt->write_lock);rntfs_buffered_error_locked(mnt,mapping,saved);mutex_unlock(&mnt->write_lock);
            if(!captured){folio_start_writeback(folio);folio_unlock(folio);folio_end_writeback(folio);}
            error=saved;continue;
        }
        if(b->count==b->capacity){saved=rntfs_buffered_commit(mapping,b);if(saved)error=saved;}
    }
    if(b&&b->count){
        if(saved||error){
            if(!saved)saved=error;
            mutex_lock(&mnt->write_lock);rntfs_buffered_error_locked(mnt,mapping,saved);mutex_unlock(&mnt->write_lock);
            rntfs_buffered_release_batch(b);
        }else saved=rntfs_buffered_commit(mapping,b);
    }
    mutex_unlock(&mnt->buffered_wb_lock);memalloc_nofs_restore(nofs);
    return saved?saved:error;
}
