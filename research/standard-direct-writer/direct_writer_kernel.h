/* SPDX-License-Identifier: GPL-2.0-only
 * Separate synthetic-native Standard opt-in. The explicit lab assumption
 * is an exclusive hermetic QEMU workload, not a Linux writable-device
 * lease or an atomic-write capability. No native LogFile writes.
 */
struct direct_meta_delta {u64 physical,offset;u8 after[B];};
enum direct_phase {DIRECT_DIRTY=0,DIRECT_TIMES=1,DIRECT_CLEAN=2};
struct direct_state {
    u8 *live,*scratch;
    size_t len,count,plan_cap,ws,fs;
    struct direct_read_span *plan;
    void *candidate,*future;
    struct direct_meta_delta *pair;
    u64 ids[9],published_rank,published_ticks;
    u64 compare_ns,compare_calls,compare_bytes,compare_pages,hot,fallback,batches;
    u64 prepare_ns,metadata_ns,metadata_pages,metadata_flushes,guards;
    bool dirty,prepared;
    enum direct_phase phase;
};
extern size_t rntfs_direct_candidate_size(void);
extern size_t rntfs_direct_future_size(void);
extern int rntfs_direct_prepare_pair(const u8 *,const u8 *,size_t,const u64 *,
    const struct direct_read_span *,size_t,u32,u64,void *,size_t,void *,size_t,struct direct_meta_delta *);
static void direct_free(struct rntfs_sb *mnt)
{
    struct direct_state *d=mnt->direct_state;
    if(!d)return;
    kvfree(d->live);kvfree(d->plan);kvfree(d->candidate);kvfree(d->future);
    kvfree(d->pair);kfree(d->scratch);kvfree(d);mnt->direct_state=NULL;
}
static const u8 *direct_seed_at(struct direct_state *d,u64 physical,size_t bytes)
{
    const u8 *found=NULL;size_t i;u64 end;
    if(check_add_overflow(physical,(u64)bytes,&end))return NULL;
    for(i=0;i<d->count;i++){
        struct direct_read_span *p=d->plan+i;u64 last,at;
        if(check_add_overflow(p->physical,p->bytes,&last))return NULL;
        if(p->physical<=physical&&end<=last){
            if(found||check_add_overflow(p->offset,physical-p->physical,&at)||
               at>d->len||bytes>d->len-at)return NULL;
            found=direct_seed+at;
        }
    }
    return found;
}
/* Cross-pin the new canonical seed to the original immutable RTL5 grant
 * and its independently resolved native physical group coordinates.
 * Both pins must denote the same boot, control/guard and target homes.
 * This is the old initial byte proof, on the immutable seed only; actual
 * current changed native groups must separately pass full #82 admission.
 */
static int direct_cross_pin(struct rntfs_sb *mnt,struct direct_state *d)
{
    const struct en_state *ep=mnt->profile;const u8 *p;size_t i;
    p=direct_seed_at(d,0,512);if(!p||memcmp(p,ep->boot,512))return -EKEYREJECTED;
    p=direct_seed_at(d,ep->cm,B);if(!p||memcmp(p,ep->control_group,B))return -EKEYREJECTED;
    p=direct_seed_at(d,ep->dm,B);if(!p||memcmp(p,ep->guards,B))return -EKEYREJECTED;
    p=direct_seed_at(d,ep->mm,B);if(!p||memcmp(p,ep->guards+B,B))return -EKEYREJECTED;
    if(ep->count!=2)return -EOPNOTSUPP; /* independently separate native target/reserve groups */
    for(i=0;i<ep->count;i++){
        p=direct_seed_at(d,ep->groups_at[i],B);
        if(!p||memcmp(p,ep->groups+i*B,B))return -EKEYREJECTED;
    }
    return 0;
}
static int direct_mount_capture(struct super_block *sb,struct typed_work *w)
{
    struct rntfs_sb *mnt=sb->s_fs_info;const struct en_state *ep=mnt->profile;
    struct direct_state *d;struct rntfs_info root={};
    size_t initial_ws=rntfs_direct_workspace_size();void *initial=NULL;int rc=-ENOMEM;
    u64 report[12]={},start=ktime_get_ns();u8 digest[SHA256_DIGEST_SIZE];
    lockdep_assert_held(&mnt->write_lock);
    if(!direct_lab_rw(sb)||!direct_seed||!direct_seed_len||!initial_ws||initial_ws>65536)return -EOPNOTSUPP;
    d=kvzalloc(sizeof(*d),GFP_NOFS);if(!d)return -ENOMEM;
    mnt->direct_state=d;
    d->len=direct_seed_len;d->plan_cap=rntfs_direct_plan_capacity();
    d->ws=rntfs_direct_candidate_size();d->fs=rntfs_direct_future_size();
    if(!d->plan_cap||d->plan_cap>512||!d->ws||d->ws>65536||!d->fs||d->fs>8192)return -EOPNOTSUPP;
    d->live=kvmalloc(d->len,GFP_NOFS);d->plan=kvcalloc(d->plan_cap,sizeof(*d->plan),GFP_NOFS);
    d->candidate=kvzalloc(d->ws,GFP_NOFS);d->future=kvzalloc(d->fs,GFP_NOFS);
    d->pair=kvcalloc(2,sizeof(*d->pair),GFP_NOFS);d->scratch=kmalloc(B,GFP_NOFS);
    initial=kvzalloc(initial_ws,GFP_NOFS);
    if(!d->live||!d->plan||!d->candidate||!d->future||!d->pair||!d->scratch||!initial)goto out;
    rc=rntfs_info(sb,mnt->parser,5,w->a,B,&root);if(rc)goto out;
    if(!root.directory||!root.sequence){rc=-EUCLEAN;goto out;}
    d->ids[0]=ep->id[0];d->ids[1]=ep->seq[0];d->ids[2]=5;d->ids[3]=root.sequence;
    d->ids[4]=bdev_nr_bytes(sb->s_bdev)/B;d->ids[5]=ep->id[1];d->ids[6]=ep->seq[1];
    d->ids[7]=ep->id[2];d->ids[8]=ep->seq[2];
    rc=rntfs_direct_capture_verify(sb,direct_seed,direct_pin,d->len,d->live,d->ids,initial,initial_ws,report,
        d->plan,d->plan_cap,&d->count);if(rc)goto out;
    rc=direct_cross_pin(mnt,d);if(rc)goto out;
    // Initial/previous successful clean native revisions allowed only
    // after complete actual clean guard, target and parent tree admission.
    // No disk-derived expected pin and no nonempty log/reset/replay.
    sha256(d->live,d->len,digest);
    pr_info("DIRECT_WRITER_MOUNT initialized=%llu allocated=%llu protected=%llu keys=%llu index=%llu initial=%llu bytes=%zu ns=%llu current_sha=%*phN\n",
        report[0],report[1],report[5],report[8],report[9],report[11],d->len,ktime_get_ns()-start,32,digest);
out:
    kvfree(initial);return rc;
}
static int direct_live_compare(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct direct_state *d=mnt->direct_state;
    struct direct_cmp_stats st={};u64 start=ktime_get_ns();int rc;
    lockdep_assert_held(&mnt->write_lock);
    if(!d||d->prepared||!d->count)return -EUCLEAN;
    rc=direct_compare_plan(sb,d->plan,d->count,d->live,d->len,d->scratch,&st,true);
    d->compare_ns+=ktime_get_ns()-start;d->compare_calls++;d->compare_bytes+=st.bytes;
    d->compare_pages+=st.pages;d->hot+=st.hot;d->fallback+=st.fallback;d->batches+=st.batches;
    return rc;
}
/* No general metadata offsets or arbitrary data accepted by this sink:
 * phase, pair coordinate and full predecessor exclusively from the
 * prepared Rust exact transition in private mount state.
 */
static int direct_prepare(struct super_block *sb,enum direct_phase phase,u64 ticks)
{
    struct rntfs_sb *mnt=sb->s_fs_info;const struct en_state *ep=mnt->profile;
    struct direct_state *d=mnt->direct_state;u64 start=ktime_get_ns();int rc;
    lockdep_assert_held(&mnt->write_lock);
    if(!d||d->prepared||(phase==DIRECT_DIRTY?d->dirty:!d->dirty))return -EUCLEAN;
    rc=rntfs_direct_prepare_pair(direct_seed,d->live,d->len,d->ids,d->plan,d->count,phase,ticks,
        d->candidate,d->ws,d->future,d->fs,d->pair);if(rc)return rc;
    if(phase==DIRECT_TIMES){
        if((d->pair[0].physical!=ep->groups_at[0]&&d->pair[0].physical!=ep->groups_at[1])||
           d->pair[1].physical==ep->groups_at[0]||d->pair[1].physical==ep->groups_at[1]||
           d->pair[1].physical==ep->dm||d->pair[1].physical==ep->mm||d->pair[1].physical==ep->cm)
            return -EUCLEAN;
    }else if(d->pair[0].physical!=ep->dm||d->pair[1].physical!=ep->mm||
             memcmp(d->pair[0].after,d->pair[1].after,B))return -EUCLEAN;
    d->phase=phase;d->prepared=true;d->prepare_ns+=ktime_get_ns()-start;return 0;
}
static int direct_delta_bounds(struct super_block *sb,struct direct_state *d,const struct direct_meta_delta *p)
{
    size_t i;u64 a,b;
    if(!direct_lab_rw(sb)||!p->physical||p->physical%B||
       check_add_overflow(p->physical,(u64)B,&a)||a>bdev_nr_bytes(sb->s_bdev)||
       check_add_overflow(p->offset,(u64)B,&b)||b>d->len)return -EUCLEAN;
    // Reconcile physical AND wire coordinates with the same exact admitted
    // plan, not just independent bounds checks.
    for(i=0;i<d->count;i++){
        const struct direct_read_span *r=d->plan+i;
        if(p->offset>=r->offset&&p->offset-r->offset<=r->bytes&&B<=r->bytes-(p->offset-r->offset)&&
           p->physical==r->physical+p->offset-r->offset)return 0;
    }
    return -EUCLEAN;
}
static int direct_write_delta(struct super_block *sb,struct direct_state *d,unsigned i)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct address_space *mapping=sb->s_bdev->bd_mapping;const struct direct_meta_delta *p;
    struct buffer_head *bh;struct folio *f;pgoff_t index;int rc=-EUCLEAN;
    lockdep_assert_held(&mnt->write_lock);
    if(!d->prepared||i>=2)return -EUCLEAN;
    p=d->pair+i;if(direct_delta_bounds(sb,d,p))return -EUCLEAN;
    index=p->physical>>12;
    bh=sb_bread(sb,index);if(!bh)return -EIO;
    f=bh->b_folio;if(!f){brelse(bh);return -EUCLEAN;}
    folio_get(f);folio_lock(f);
    if(folio_mapping(f)!=mapping||f->index!=index||folio_size(f)!=B||
       folio_test_dirty(f)||folio_test_writeback(f)||!folio_test_private(f)||folio_buffers(f)!=bh)goto release;
    lock_buffer(bh);
    if(census_bh_ok(sb,f,bh,index)&&!memcmp(bh->b_data,d->live+p->offset,B)){
        memcpy(bh->b_data,p->after,B);mark_buffer_dirty(bh);rc=0;
    }
    unlock_buffer(bh);
release:
    folio_unlock(f);folio_put(f);brelse(bh);
    if(rc)return rc;
    // Linux v7.3.8 block/fops.c blkdev_writepages uses
    // block_write_full_folio under BH lock. mark_buffer_dirty marks BOTH
    // BH and folio. Use the actual bounded mapping write-and-wait range,
    // not sync_dirty_buffer alone (leaves dirty folio), and never clear
    // dirty flags by hand. Wait exact native group completion and check
    // error; actual successor is compared again after the group flush.
    rc=filemap_write_and_wait_range(mapping,p->physical,p->physical+B-1);
    if(!rc)d->metadata_pages++;
    return rc;
}
static int direct_apply(struct super_block *sb,enum direct_phase phase)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct direct_state *d=mnt->direct_state;
    struct direct_cmp_stats st={};unsigned i;int rc=-EUCLEAN;u64 start=ktime_get_ns();
    lockdep_assert_held(&mnt->write_lock);
    if(!d||!d->prepared||d->phase!=phase)return -EUCLEAN;
    if(d->pair[0].physical==d->pair[1].physical||d->pair[0].offset==d->pair[1].offset)goto out;
    // Compare every full predecessor before touching either page;
    // direct_write_delta independently rechecks it under the write lock.
    for(i=0;i<2;i++){
        const struct direct_meta_delta *p=d->pair+i;
        rc=direct_delta_bounds(sb,d,p);if(rc)goto out;
        rc=direct_scalar_equal(sb,p->physical,d->live+p->offset,B,d->scratch,&st);
        if(rc!=1){rc=rc?rc:-EUCLEAN;goto out;}
    }
    for(i=0;i<2;i++){rc=direct_write_delta(sb,d,i);if(rc)goto out;}
    rc=fence(sb);if(rc)goto out;d->metadata_flushes++;
    // Only advance the private expected current cohort after every
    // actual native successor byte and successful flush; never stale USA.
    for(i=0;i<2;i++){
        const struct direct_meta_delta *p=d->pair+i;
        rc=direct_scalar_equal(sb,p->physical,p->after,B,d->scratch,&st);
        if(rc!=1){rc=rc?rc:-EUCLEAN;goto out;}
    }
    for(i=0;i<2;i++)memcpy(d->live+d->pair[i].offset,d->pair[i].after,B);
    if(phase!=DIRECT_TIMES){d->dirty=phase==DIRECT_DIRTY;d->guards++;}
    rc=0;
out:
    d->prepared=false;d->metadata_ns+=ktime_get_ns()-start;return rc;
}
static void direct_summary(struct rntfs_sb *mnt,int rc)
{
    struct direct_state *d=mnt->direct_state;
    if(!d)return;
    pr_info("DIRECT_WRITER_SUMMARY rc=%d dirty=%u calls=%llu compare_ns=%llu bytes=%llu pages=%llu hot=%llu fallback=%llu batches=%llu prepare_ns=%llu metadata_ns=%llu metadata_pages=%llu checked_flushes=%llu guard_transitions=%llu\n",
        rc,d->dirty,d->compare_calls,d->compare_ns,d->compare_bytes,d->compare_pages,d->hot,d->fallback,
        d->batches,d->prepare_ns,d->metadata_ns,d->metadata_pages,d->metadata_flushes,d->guards);
}

