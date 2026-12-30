/* SPDX-License-Identifier: GPL-2.0-only */
/* Separate synchronous wave in the fixed Standard NORMAL reader.
 * VFS already selects and locks these folios (read_pages on the original
 * aops calls read_folio once per folio). We consume exactly that list,
 * not a wider speculative range. No write permission/certificate here. */
#include "read_plan.h"
static_assert(SRW_PAGE==B);
static_assert(SRW_MAX<=BIO_MAX_VECS);
struct srw_work {
    size_t count;
    struct folio *folios[SRW_MAX];
    struct srw_plan plan;
    struct ew_span span[SRW_MAX];
};

/* Caller owns all locked/ref'd file pages and mount write_lock. A
 * mapping inconsistency is terminal, not a scalar optimization miss. */
static int srw_plan_locked(struct inode *inode,struct srw_work *w)
{
    struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct rntfs_file_data *d=inode->i_private;
    size_t i;
    lockdep_assert_held(&mnt->write_lock);
    if(!mnt->standard_normal_fast_requested||!mnt->standard_session_shadow||
       !mnt->standard_session_shadow->fast||!mnt->typed_ready||!mnt->redo_buffered||
       !mnt->experimental_overwrite||mnt->census_valid!=1||mnt->census_disabled||
       (mnt->typed_pin&&mnt->typed_pin!=inode)||
       mnt->typed_epoch||mnt->typed_pending||mnt->typed_layout||mnt->sc_layout||
       mnt->ss_serial||mnt->sc_epoch||mnt->sp_crc||mnt->journal||mnt->redo||mnt->redo_async||
       memchr_inv(mnt->range_side,0,RMASK)||!d||!d->parser||
       mnt->profile->logical[0]<B||!w->count||w->count>SRW_MAX||typed_map(inode,mnt->typed_epoch))return -EUCLEAN;
    w->plan.n=0;
    for(i=0;i<w->count;i++){
        struct folio *f=w->folios[i];u64 off,p,live=0,left=0,other=0,span=0;
        int rc;
        if(!f||f->mapping!=inode->i_mapping||!folio_test_locked(f)||
           folio_size(f)!=B||folio_test_dirty(f)||folio_test_writeback(f)||
           folio_test_uptodate(f))return -EUCLEAN;
        off=folio_pos(f);
        if(off%B||off>mnt->profile->logical[0]-B)return -EUCLEAN;
        /* Independent C original enrolled extent and validated Rust exact
         * allocated/initialized piece; also the ordinary direct-read
         * parser resolver, no use of a writable session token. */
        p=rphys(mnt,mnt->range_side,off/B);
        rc=standard_session_cached_piece(mnt,d,off,&live,&left);
        if(rc!=1||!p||p!=live||left<B)return -EUCLEAN;
        rc=rntfs_map_direct_span(mnt->parser,d->parser,off,B,&other,&span);
        if(rc!=1||other!=p||span<B||
           srw_add(&w->plan,off,p,mnt->profile->logical[0],bdev_nr_bytes(sb->s_bdev)))
            return -EUCLEAN;
    }
    return w->plan.n==w->count?0:-EUCLEAN;
}

/* Source/identity validation and all DATA reads are serialized with the
 * established writer. Original scalar read already takes this same lock
 * (file folio -> mount writer), but once per page. No page lock acquired
 * here. All BIOs allocated before any submission, all actual callbacks
 * drained before returning. Nothing is marked uptodate until EVERY span
 * succeeds. We deliberately do not expand beyond selected VFS pages. */
static noinline int srw_read_locked(struct inode *inode,struct srw_work *w,bool *fallback)
{
    struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct blk_plug plug;
    size_t at=0,first,n,j,prepared=0;
    int rr,rc=0;
    bool sent=false;
    lockdep_assert_held(&mnt->write_lock);
    *fallback=false;mnt->srw_attempts++;
    if(standard_fast_error(mnt)||mnt->write_failed||mnt->redo_closing){rc=-EIO;goto out;}
    /* Keep scalar demanded/one-page path and any other topology exactly
     * as before. Full cache absence is not required for a READ: original
     * full-page cached_read uses synchronous bdev_rw_virt(READ) already;
     * under this NORMAL contract all our earlier writes completed while
     * holding write_lock, and there is no outside raw/metadata writer. */
    if(w->count<2||!rdf_topology(sb)||!mnt->redo_scratch||
       !IS_ALIGNED((unsigned long)mnt->redo_scratch,bdev_logical_block_size(sb->s_bdev))||
       is_vmalloc_addr(mnt->redo_scratch)){
        *fallback=true;goto out;
    }
    rc=srw_plan_locked(inode,w);if(rc)goto out;
    while((rr=srw_span(&w->plan,&at,&first,&n))>0){
        struct ew_span *s=&w->span[prepared];
        s->first=first;s->n=n;s->bio=bio_kmalloc(n,GFP_NOFS);
        if(!s->bio){*fallback=true;goto out;}
        bio_init_inline(s->bio,sb->s_bdev,n,REQ_OP_READ|REQ_SYNC);prepared++;
        init_completion(&s->complete);s->status=BLK_STS_OK;
        s->bio->bi_iter.bi_sector=w->plan.physical[first]>>SECTOR_SHIFT;
        s->bio->bi_private=s;s->bio->bi_end_io=ew_endio;
        for(j=first;j<first+n;j++)
            if(!bio_add_folio(s->bio,w->folios[j],B,0)){*fallback=true;goto out;}
        if(s->bio->bi_iter.bi_size!=n*B){rc=-EUCLEAN;goto out;}
    }
    if(rr<0||!prepared||at!=w->count){rc=-EUCLEAN;goto out;}
    if(standard_fast_error(mnt)||mnt->write_failed||mnt->redo_closing){rc=-EIO;goto out;}
    mnt->srw_submitted++;mnt->srw_pages+=w->count;mnt->srw_bios+=prepared;
    mnt->srw_max_pages=max_t(u64,mnt->srw_max_pages,w->count);
    atomic64_add(w->count,&mnt->buffered_fill_reads);
    sent=true;
    /* read_pages already owns a block plug. The block layer explicitly
     * flushes pending plugs when the submitter blocks; nested start/end
     * is permitted and the synchronous completion waits do not leave
     * any outstanding request/folio when this callback returns. */
    blk_start_plug(&plug);
    for(j=0;j<prepared;j++)submit_bio(w->span[j].bio);
    blk_finish_plug(&plug);
    for(j=0;j<prepared;j++){
        struct ew_span *s=&w->span[j];
        wait_for_completion(&s->complete);
        if(s->status)rc=blk_status_to_errno(s->status);
    }
    mnt->srw_drained++;
    if(rc)standard_fast_note_io_error(sb,rc);
    if(!rc&&(standard_fast_error(mnt)||mnt->write_failed||mnt->redo_closing))rc=-EIO;
    if(!rc){
        for(j=0;j<w->count;j++){
            struct folio *f=w->folios[j];
            if(f->mapping!=inode->i_mapping||!folio_test_locked(f)||
               folio_test_dirty(f)||folio_test_writeback(f)||folio_test_uptodate(f)||
               folio_pos(f)!=w->plan.logical[j]||folio_size(f)!=B){
                rc=-EUCLEAN;break;
            }
        }
        if(!rc)for(j=0;j<w->count;j++){
            flush_dcache_folio(w->folios[j]);
            folio_mark_uptodate(w->folios[j]);
        }
    }
out:
    while(prepared){
        struct ew_span *s=&w->span[--prepared];
        bio_uninit(s->bio);kfree(s->bio);s->bio=NULL;
    }
    if(WARN_ON_ONCE(*fallback&&sent)){*fallback=false;rc=-EUCLEAN;}
    if(*fallback){
        mnt->srw_fallback++;mnt->srw_scalar_pages+=w->count;return 0;
    }
    if(rc){
        mnt->srw_fail++;
        standard_fast_note_error(sb,rc);
        if(rc==-EUCLEAN||standard_fast_error(mnt)||mnt->write_failed){
            rntfs_latch_write_failed_locked(mnt);mapping_set_error(inode->i_mapping,rc);
        }
    }
    return rc;
}

static void srw_execute(struct readahead_control *rac,struct srw_work *w)
{
    struct inode *inode=rac->mapping->host;
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    bool fallback;size_t i;int rc;
    mutex_lock(&mnt->write_lock);
    rc=srw_read_locked(inode,w,&fallback);
    mutex_unlock(&mnt->write_lock);
    /* Any real failure leaves all new folios not-uptodate, unlocked,
     * and gate latched for the normal demanded read_folio retry. That
     * scalar retry returns EIO before touching disk. */
    for(i=0;i<w->count;i++){
        struct folio *f=w->folios[i];
        if(fallback&&!rc)rntfs_buffered_read_folio(rac->file,f);
        else folio_unlock(f);
        folio_put(f);w->folios[i]=NULL;
    }
    w->count=0;
}
static void srw_readahead(struct readahead_control *rac)
{
    struct rntfs_sb *mnt=rac->mapping->host->i_sb->s_fs_info;
    struct srw_work *w;
    struct folio *f;
    /* The callback owns exactly the VFS-selected locked folios.
     * readahead_folio puts the VFS's allocation ref; take a separate
     * explicit ref while the mapping and folio lock guarantee lifetime. */
    if(readahead_count(rac)<=1){
        while((f=readahead_folio(rac))!=NULL){
            atomic64_inc(&mnt->srw_single_pages);
            rntfs_buffered_read_folio(rac->file,f);
        }
        return;
    }
    w=kzalloc(sizeof(*w),GFP_NOFS);
    while((f=readahead_folio(rac))!=NULL){
        if(!w){
            atomic64_inc(&mnt->srw_alloc_scalar_pages);
            rntfs_buffered_read_folio(rac->file,f);
            continue;
        }
        folio_get(f);w->folios[w->count++]=f;
        if(w->count==SRW_MAX)srw_execute(rac,w);
    }
    if(w&&w->count)srw_execute(rac,w);
    kfree(w);
}
