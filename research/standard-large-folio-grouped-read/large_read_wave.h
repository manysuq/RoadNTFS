/* SPDX-License-Identifier: GPL-2.0-only */
/* Synchronous multi-owner read wave over selected, locked VFS folios.
 * Views are 4K blocks; no read beyond each selected complete folio.
 * All owner locks stay held until every actual BIO has completed. */
struct slg_work {
    struct srw_plan plan;
    struct folio *view[SRW_MAX],*owner[SRW_MAX];
    u8 page[SRW_MAX];
    size_t count,owners;
    struct ew_span span[SRW_MAX];
};
static int slg_views_locked(struct inode *inode,struct slg_work *w,bool plan)
{
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    size_t i,j,at=0;
    lockdep_assert_held(&mnt->write_lock);
    if(!w->owners||w->owners>w->count||!w->count||w->count>SRW_MAX)return -EUCLEAN;
    if(plan)w->plan.n=0;
    for(i=0;i<w->owners;i++){
        struct folio *f=w->owner[i];size_t pages;
        if(!f)return -EUCLEAN;
        pages=folio_nr_pages(f);
        if(!slf_bound(inode,f)||folio_test_dirty(f)||folio_test_writeback(f)||folio_test_uptodate(f)||
           at>w->count||pages>w->count-at)return -EUCLEAN;
        for(j=0;j<pages;j++,at++){
            u64 off=folio_pos(f)+j*B,p;
            if(w->view[at]!=f||w->page[at]!=j)return -EUCLEAN;
            if(plan){
                if(slf_block_phys(inode,off,&p)||srw_add(&w->plan,off,p,mnt->profile->logical[0],bdev_nr_bytes(inode->i_sb->s_bdev)))
                    return -EUCLEAN;
            }else if(w->plan.logical[at]!=off)return -EUCLEAN;
        }
    }
    return at==w->count&&w->plan.n==w->count?0:-EUCLEAN;
}
static noinline int slg_read_locked(struct inode *inode,struct slg_work *w,bool *fallback)
{
    struct super_block *sb=inode->i_sb;struct rntfs_sb *mnt=sb->s_fs_info;
    struct rntfs_file_data *d=inode->i_private;struct blk_plug plug;
    size_t at=0,first,n,j,prepared=0,submitted=0;
    int rr,rc=0;bool sent=false;
    lockdep_assert_held(&mnt->write_lock);
    *fallback=false;
    if(standard_fast_error(mnt)||mnt->write_failed||mnt->redo_closing){rc=-EIO;goto out;}
    if(w->count<2||!rdf_topology(sb)||!mnt->redo_scratch){*fallback=true;goto out;}
    if(!mnt->standard_normal_fast_requested||!mnt->standard_session_shadow||
       !mnt->standard_session_shadow->fast||!mnt->standard_work||!mnt->typed_ready||!mnt->redo_buffered||
       !mnt->experimental_overwrite||mnt->census_valid!=1||mnt->census_disabled||
       (mnt->typed_pin&&mnt->typed_pin!=inode)||
       mnt->typed_epoch||mnt->typed_pending||mnt->typed_layout||mnt->sc_layout||
       mnt->ss_serial||mnt->sc_epoch||mnt->sp_crc||mnt->journal||mnt->redo||mnt->redo_async||
       memchr_inv(mnt->range_side,0,RMASK)||!d||!d->parser||d->resident||d->compression_unit||
       typed_map(inode,mnt->typed_epoch)){rc=-EUCLEAN;goto out;}
    rc=slg_views_locked(inode,w,true);if(rc)goto out;
    while((rr=srw_span(&w->plan,&at,&first,&n))>0){
        struct ew_span *s=&w->span[prepared];
        s->first=first;s->n=n;s->bio=bio_kmalloc(n,GFP_NOFS);
        if(!s->bio){*fallback=true;goto out;}
        bio_init_inline(s->bio,sb->s_bdev,n,REQ_OP_READ|REQ_SYNC);prepared++;
        init_completion(&s->complete);s->status=BLK_STS_OK;
        s->bio->bi_iter.bi_sector=w->plan.physical[first]>>SECTOR_SHIFT;
        s->bio->bi_private=s;s->bio->bi_end_io=ew_endio;
        for(j=first;j<first+n;j++)
            if(!bio_add_folio(s->bio,w->view[j],B,(size_t)w->page[j]*B)){*fallback=true;goto out;}
        if(s->bio->bi_iter.bi_size!=n*B){rc=-EUCLEAN;goto out;}
    }
    if(rr<0||!prepared||at!=w->count){rc=-EUCLEAN;goto out;}
    if(standard_fast_error(mnt)||mnt->write_failed||mnt->redo_closing){rc=-EIO;goto out;}
    mnt->slg_waves++;mnt->slg_pages+=w->count;mnt->slg_owners+=w->owners;mnt->slg_bios+=prepared;
    mnt->slg_max=max_t(u64,mnt->slg_max,w->count);
    mnt->slf_read_bios+=prepared;mnt->slf_bio_blocks+=w->count;
    atomic64_add(w->count,&mnt->buffered_fill_reads);
    for(j=0;j<w->owners;j++)if(folio_nr_pages(w->owner[j])>1){
        mnt->slf_read_large++;mnt->slf_read_pages+=folio_nr_pages(w->owner[j]);
    }
    sent=true;submitted=prepared;blk_start_plug(&plug);
    for(j=0;j<prepared;j++)submit_bio(w->span[j].bio);
    blk_finish_plug(&plug);
    for(j=0;j<prepared;j++){
        struct ew_span *s=&w->span[j];
        wait_for_completion(&s->complete);
        if(s->status)rc=blk_status_to_errno(s->status);
    }
    mnt->slg_drained++;
    if(rc)standard_fast_note_io_error(sb,rc);
    if(!rc&&(standard_fast_error(mnt)||mnt->write_failed||mnt->redo_closing))rc=-EIO;
    if(!rc)rc=slg_views_locked(inode,w,false);
    if(!rc)for(j=0;j<w->owners;j++){
        flush_dcache_folio(w->owner[j]);folio_mark_uptodate(w->owner[j]);
    }
out:
    while(prepared){
        struct ew_span *s=&w->span[--prepared];
        bio_uninit(s->bio);kfree(s->bio);s->bio=NULL;
    }
    if(WARN_ON_ONCE(*fallback&&sent)){*fallback=false;rc=-EUCLEAN;}
    if(*fallback){mnt->slg_fallback++;mnt->slg_fallback_pages+=w->count;return 0;}
    if(rc){
        mnt->slg_fail++;
        if(sent){mnt->slg_failed_waves++;mnt->slg_failed_pages+=w->count;mnt->slg_failed_owners+=w->owners;mnt->slg_failed_bios+=submitted;}
        standard_fast_note_error(sb,rc);
        if(rc==-EUCLEAN||standard_fast_error(mnt)||mnt->write_failed){
            rntfs_latch_write_failed_locked(mnt);mapping_set_error(inode->i_mapping,rc);
        }
    }
    return rc;
}
static void slg_execute(struct inode *inode,struct slg_work *w)
{
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    size_t i;bool fallback;
    mutex_lock(&mnt->write_lock);slg_read_locked(inode,w,&fallback);mutex_unlock(&mnt->write_lock);
    for(i=0;i<w->owners;i++){
        if(fallback)slf_fill_locked(w->owner[i],0);
        folio_unlock(w->owner[i]);w->owner[i]=NULL;
    }
    w->count=w->owners=w->plan.n=0;
}
static void slg_readahead(struct readahead_control *rac)
{
    struct inode *inode=rac->mapping->host;
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct slg_work *w=kvzalloc(sizeof(*w),GFP_NOFS);
    struct folio *f;size_t j,pages;
    while((f=readahead_folio(rac))!=NULL){
        pages=folio_nr_pages(f);
        if(folio_test_uptodate(f)){folio_unlock(f);continue;}
        if(!w||!pages||pages>SRW_MAX){
            if(w&&w->count)slg_execute(inode,w);
            atomic64_add(pages,&mnt->slg_alloc_fallback);
            slf_fill_locked(f,0);folio_unlock(f);continue;
        }
        /* Reserve COMPLETE selected folio. No partial owner or rounding. */
        if(pages>SRW_MAX-w->count&&w->count)slg_execute(inode,w);
        w->owner[w->owners++]=f;
        for(j=0;j<pages;j++){
            w->view[w->count]=f;w->page[w->count]=j;w->count++;
        }
        if(w->count==SRW_MAX)slg_execute(inode,w);
    }
    if(w&&w->count)slg_execute(inode,w);
    kvfree(w);
}
