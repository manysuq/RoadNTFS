/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated ordinary TIMES experiment. Unlike naive bh_submit on a dirty
 * page, the exact clean block-cache folios are pinned and held locked as
 * one coherent transaction. No folio/BH dirty tags are set or cleared.
 * Direct checked BIO completion on these same cache pages; no alias I/O.
 * Existing DATA path already uses explicit coherent block-cache BIOs.
 */
struct direct_wave_slot {
    struct direct_pair_slot q;
    struct bio *bio;
    struct completion done;
    blk_status_t status;
};
static void direct_wave_endio(struct bio *bio)
{
    struct direct_wave_slot *s=bio->bi_private;
    s->status=bio->bi_status;complete(&s->done);
}
static bool direct_wave_identity(struct super_block *sb,struct direct_pair_slot *q)
{
    struct folio *f=q->f;struct buffer_head *bh=q->bh;
    return f&&bh&&folio_mapping(f)==sb->s_bdev->bd_mapping&&f->index==q->index&&
        folio_size(f)==B&&!folio_test_dirty(f)&&!folio_test_writeback(f)&&folio_test_private(f)&&
        folio_buffers(f)==bh&&census_bh_ok(sb,f,bh,q->index)&&!buffer_async_write(bh);
}
/* fallback is allowed ONLY for trylock contention before touching either
 * page. A changed identity, predecessor, or any I/O failure is terminal.
 * No completion handler holds a pointer beyond the synchronous join.
 */
static int direct_wave_try(struct super_block *sb,struct direct_state *d,bool *fallback)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct address_space *mapping=sb->s_bdev->bd_mapping;
    struct direct_wave_slot s[2]={};unsigned order[2]={0,1},nfolio=0,nbh=0,i;
    int rc=-EUCLEAN;u64 t;struct blk_plug plug;unsigned int noio;
    lockdep_assert_held(&mnt->write_lock);
    *fallback=false;
    if(!ordinary_meta_wave||!ordinary_pair_writeback||!d->prepared||!d->dirty||
       d->phase!=DIRECT_TIMES||!d->projection_bound||!d->locator_ready||
       d->pair[0].physical==d->pair[1].physical||d->pair[0].offset==d->pair[1].offset)return rc;
    d->wave_attempts++;t=ktime_get_ns();
    noio=memalloc_noio_save();
    rc=filemap_check_wb_err(mapping,d->pair_wb_err);if(rc)goto release;
    for(i=0;i<2;i++){
        struct direct_wave_slot *x=s+i;
        rc=direct_pair_pin(sb,d,i,&x->q);if(rc)goto release;
        /* Before locking, the pinned folio alone authorizes building
         * a descriptor, never submission. Final identity is checked
         * under BOTH locks before any modification.
         */
        if(folio_size(x->q.f)!=B){rc=-EUCLEAN;goto release;}
        x->bio=bio_kmalloc(1,GFP_NOIO);if(!x->bio){rc=-ENOMEM;goto release;}
        bio_init_inline(x->bio,sb->s_bdev,1,REQ_OP_WRITE|REQ_SYNC);
        init_completion(&x->done);x->status=BLK_STS_OK;
        x->bio->bi_iter.bi_sector=x->q.p->physical>>SECTOR_SHIFT;
        x->bio->bi_private=x;x->bio->bi_end_io=direct_wave_endio;
        if(!bio_add_folio(x->bio,x->q.f,B,0)||x->bio->bi_iter.bi_size!=B){rc=-EUCLEAN;goto release;}
    }
    if(s[0].q.f==s[1].q.f||s[0].q.bh==s[1].q.bh){rc=-EUCLEAN;goto release;}
    if(s[0].q.index>s[1].q.index){order[0]=1;order[1]=0;}
    /* Two sorted nonblocking locks avoid waiting on another folio while
     * holding one. Then lock the two buffers in the same order. No memory
     * allocation by this function once these locks have been taken.
     */
    for(i=0;i<2;i++){
        if(!folio_trylock(s[order[i]].q.f)){*fallback=true;rc=0;goto release;}
        nfolio++;
    }
    for(i=0;i<2;i++){
        if(!trylock_buffer(s[order[i]].q.bh)){*fallback=true;rc=0;goto release;}
        nbh++;
    }
    for(i=0;i<2;i++){
        struct direct_pair_slot *q=&s[i].q;
        if(!direct_wave_identity(sb,q)||direct_delta_bounds(sb,d,q->p)||
           memcmp(q->bh->b_data,d->live+q->p->offset,B)){rc=-EUCLEAN;goto release;}
    }
    rc=filemap_check_wb_err(mapping,d->pair_wb_err);if(rc)goto release;
    d->wave_pin_ns+=ktime_get_ns()-t;
    /* All allocation, lock acquisition, bounds and predecessor checks
     * completed. Whole-page images; mark unavailable to cache readers
     * until actual BIO completion. No dirty/writeback flag manipulation.
     */
    t=ktime_get_ns();
    for(i=0;i<2;i++){
        struct direct_pair_slot *q=&s[i].q;
        clear_buffer_uptodate(q->bh);folio_clear_uptodate(q->f);
        memcpy(q->bh->b_data,q->p->after,B);flush_dcache_folio(q->f);
    }
    d->wave_copy_ns+=ktime_get_ns()-t;
    t=ktime_get_ns();
    blk_start_plug(&plug);
    for(i=0;i<2;i++){
        if(i&&!completion_done(&s[0].done))d->wave_pending_at_second++;
        d->wave_submits++;submit_bio(s[i].bio);
    }
    blk_finish_plug(&plug);
    d->wave_submit_ns+=ktime_get_ns()-t;
    t=ktime_get_ns();rc=0;
    for(i=0;i<2;i++){
        wait_for_completion(&s[i].done);d->wave_waits++;
        if(s[i].status)direct_pair_first_error(&rc,blk_status_to_errno(s[i].status));
    }
    /* All submitted BIOs are done. No false cache success for failed
     * participants, and propagate actual errors to the bdev mapping too.
     */
    for(i=0;i<2;i++){
        struct direct_pair_slot *q=&s[i].q;
        if(!s[i].status){set_buffer_uptodate(q->bh);folio_mark_uptodate(q->f);}
        else{
            set_buffer_write_io_error(q->bh);clear_buffer_uptodate(q->bh);folio_clear_uptodate(q->f);
            mapping_set_error(mapping,blk_status_to_errno(s[i].status));
        }
    }
    direct_pair_first_error(&rc,filemap_check_wb_err(mapping,d->pair_wb_err));
    if(!rc){
        for(i=0;i<2;i++){
            struct direct_pair_slot *q=&s[i].q;
            if(!direct_wave_identity(sb,q)||memcmp(q->bh->b_data,q->p->after,B)){rc=-EUCLEAN;break;}
        }
    }
    d->wave_join_ns+=ktime_get_ns()-t;
    if(!rc){d->wave_completed++;d->metadata_pages+=2;}
release:
    /* A BIO either wasn't submitted yet or has completed; the callbacks
     * use only status/completion and acquire neither lock. All memory and
     * references remain alive through this point.
     */
    while(nbh)unlock_buffer(s[order[--nbh]].q.bh);
    while(nfolio)folio_unlock(s[order[--nfolio]].q.f);
    for(i=0;i<2;i++){
        if(s[i].bio){bio_uninit(s[i].bio);kfree(s[i].bio);}
        direct_pair_put(&s[i].q);
    }
    if(*fallback)d->wave_fallbacks++;
    if(rc)d->wave_errors++;
    memalloc_noio_restore(noio);
    return rc;
}
