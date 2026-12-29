/* SPDX-License-Identifier: GPL-2.0-only
 * The ordinary synthetic writer alone may overlap its two independent
 * timestamp home groups. Keep the guard phases and DATA order untouched.
 * No raw bio, no range spanning the gap, no hand-cleared dirty bits.
 */
static bool ordinary_pair_writeback;
module_param(ordinary_pair_writeback,bool,0400);

struct direct_pair_slot {
    struct buffer_head *bh;
    struct folio *f;
    const struct direct_meta_delta *p;
    pgoff_t index;
    bool touched;
};
static int direct_pair_pin(struct super_block *sb,struct direct_state *d,
                           unsigned i,struct direct_pair_slot *q)
{
    if(i>=2||!d->prepared||direct_delta_bounds(sb,d,d->pair+i))return -EUCLEAN;
    q->p=d->pair+i;
    q->index=q->p->physical>>12;
    q->bh=sb_bread(sb,q->index);
    if(!q->bh)return -EIO;
    q->f=q->bh->b_folio;
    if(!q->f)return -EUCLEAN;
    folio_get(q->f);
    return 0;
}
static void direct_pair_put(struct direct_pair_slot *q)
{
    if(q->f)folio_put(q->f);
    if(q->bh)brelse(q->bh);
}
/* All calls have an actual pinned folio and BH, but identity is still
 * checked afresh under both locks. Only one folio lock held at a time.
 * No allocation or synchronous writeback while holding either lock.
 */
static int direct_pair_check(struct super_block *sb,struct direct_state *d,
        struct direct_pair_slot *q,bool successor,bool change)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct address_space *mapping=sb->s_bdev->bd_mapping;
    struct folio *f=q->f;struct buffer_head *bh=q->bh;
    const struct direct_meta_delta *p=q->p;
    int rc=-EUCLEAN;
    lockdep_assert_held(&mnt->write_lock);
    if(!f||!bh||!p||direct_delta_bounds(sb,d,p))return rc;
    folio_lock(f);
    if(folio_mapping(f)!=mapping||f->index!=q->index||folio_size(f)!=B||
       folio_test_dirty(f)||folio_test_writeback(f)||!folio_test_private(f)||folio_buffers(f)!=bh)goto out;
    lock_buffer(bh);
    if(census_bh_ok(sb,f,bh,q->index)&&!buffer_async_write(bh)&&
       !folio_test_dirty(f)&&!folio_test_writeback(f)&&
       !memcmp(bh->b_data,successor?p->after:d->live+p->offset,B)){
        if(change){
            memcpy(bh->b_data,p->after,B);
            mark_buffer_dirty(bh);
            q->touched=true;
        }
        rc=0;
    }
    unlock_buffer(bh);
out:
    folio_unlock(f);
    return rc;
}
static void direct_pair_first_error(int *rc,int err)
{
    if(!*rc&&err)*rc=err;
}
/* Split submit / completion join, retaining the existing address-space
 * writeback implementation so folio and BH state move together.
 * A fdatawrite_range WB_SYNC_ALL can itself wait on a folio that was
 * already under writeback; overlap is possible, not assumed.
 */
static int direct_pair_writeback(struct super_block *sb,struct direct_state *d)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct address_space *mapping=sb->s_bdev->bd_mapping;
    struct direct_pair_slot q[2]={};
    u64 t;unsigned i;int rc=0,err;
    lockdep_assert_held(&mnt->write_lock);
    if(!ordinary_pair_writeback||!d->dirty||!d->prepared||
       d->phase!=DIRECT_TIMES||!d->projection_bound||!d->locator_ready||
       d->pair[0].physical==d->pair[1].physical||
       d->pair[0].offset==d->pair[1].offset)return -EUCLEAN;
    d->pair_epochs++;
    t=ktime_get_ns();
    /* Retain the mount's prewrite errseq cursor; sampling again after
     * submission could overlook a completed/error-reported BIO.
     */
    rc=filemap_check_wb_err(mapping,d->pair_wb_err);
    if(rc)goto release;
    for(i=0;i<2;i++){
        rc=direct_pair_pin(sb,d,i,&q[i]);if(rc)goto release;
        rc=direct_pair_check(sb,d,&q[i],false,false);if(rc)goto release;
    }
    if(q[0].f==q[1].f||q[0].bh==q[1].bh){rc=-EUCLEAN;goto release;}
    d->pair_pin_ns+=ktime_get_ns()-t;
    t=ktime_get_ns();
    /* Recheck immediately before each dirtying. A failure after the
     * first dirtying is NOT a rollback; the durable dirty guard remains.
     */
    for(i=0;i<2;i++){
        rc=direct_pair_check(sb,d,&q[i],false,true);
        if(rc)break;
    }
    d->pair_dirty_ns+=ktime_get_ns()-t;
    if(rc)goto join;
    t=ktime_get_ns();
    for(i=0;i<2;i++){
        u64 at=q[i].p->physical;
        if(i&&folio_test_writeback(q[0].f))d->pair_pending_at_second++;
        d->pair_submits++;
        rc=filemap_fdatawrite_range(mapping,at,at+B-1);
        if(rc)break; /* do not deliberately start new I/O after known error */
    }
    d->pair_submit_ns+=ktime_get_ns()-t;
join:
    t=ktime_get_ns();
    /* Even with a previous failure, observe all already touched targets;
     * bg writeback can have started independently. Never redirty, manually
     * clear flags, or pretend an unsuccessful target is durable. A still
     * dirty folio on an aborted epoch is VM-owned, not a successful write.
     */
    for(i=0;i<2;i++)if(q[i].touched){
        u64 at=q[i].p->physical;
        d->pair_waits++;
        err=filemap_fdatawait_range_keep_errors(mapping,at,at+B-1);
        direct_pair_first_error(&rc,err);
        folio_wait_writeback(q[i].f);
        wait_on_buffer(q[i].bh);
    }
    direct_pair_first_error(&rc,filemap_check_wb_err(mapping,d->pair_wb_err));
    for(i=0;i<2;i++)if(q[i].touched){
        err=direct_pair_check(sb,d,&q[i],true,false);
        direct_pair_first_error(&rc,err);
    }
    d->pair_join_ns+=ktime_get_ns()-t;
    if(!rc){
        if(!q[0].touched||!q[1].touched)rc=-EUCLEAN;
        else {d->metadata_pages+=2;d->pair_completed++;}
    }
release:
    /* All normal I/O owns its own BH/folio lifetime; no completion ever
     * retains a pointer to q or the Rust private successor buffers.
     */
    direct_pair_put(&q[1]);direct_pair_put(&q[0]);
    if(rc)d->pair_errors++;
    return rc;
}
