/* SPDX-License-Identifier: GPL-2.0-only
 * Complete exact cohort comparator, separate physically read-only prerequisite.
 * Baseline is the private, fully validated initial current capture, not a
 * guessed hash/digest, inode generation or previously-read assertion.
 */
struct direct_read_span {u64 physical,offset,bytes;};
struct direct_cmp_stats {u64 bytes,pages,hot,fallback,batches;};
static unsigned int direct_compare_rounds=64;
module_param(direct_compare_rounds,uint,0400);
extern size_t rntfs_direct_plan_capacity(void);

/* Independent scalar shadow: retains #83's current fully locked copy
 * protocol, then compares every requested byte. No old scalar fallback
 * that would copy/compare a BH without its identity and locks.
 */
static int direct_scalar_equal(struct super_block *sb,u64 off,const u8 *expected,size_t len,
        u8 *scratch,struct direct_cmp_stats *stats)
{
    int rc=rntfs_direct_locked_read(sb,off,scratch,len);
    if(rc)return rc;
    stats->pages++;stats->bytes+=len;
    return !memcmp(scratch,expected,len);
}

/* #69 grouped current folio reference fast path; every individual folio
 * and its sole BH must pass the stricter #83 read-only identity/state
 * checks. 2 means no usable hot ref: scalar exact current read required.
 * A real unequal value is 0, not a reason to retry or waive comparison.
 */
static int direct_hot_equal(struct super_block *sb,struct address_space *mapping,
        struct folio *f,pgoff_t index,const u8 *expected,size_t len)
{
    struct buffer_head *bh;int rc=2;
    if(!folio_trylock(f))return rc;
    if(folio_mapping(f)!=mapping||f->index!=index||folio_size(f)!=4096||
       folio_test_dirty(f)||folio_test_writeback(f)||!folio_test_private(f))goto out;
    bh=folio_buffers(f);
    if(!census_bh_ok(sb,f,bh,index)||!trylock_buffer(bh))goto out;
    if(census_bh_ok(sb,f,bh,index)&&!folio_test_dirty(f)&&!folio_test_writeback(f))
        rc=!memcmp(bh->b_data,expected,len);
    unlock_buffer(bh);
out:
    folio_unlock(f);return rc;
}
static int direct_span_equal(struct super_block *sb,u64 off,const u8 *expected,size_t len,
       u8 *scratch,struct direct_cmp_stats *st,bool grouped)
{
    struct address_space *mapping=sb->s_bdev->bd_mapping;
    pgoff_t index=off>>12,last=(off+len-1)>>12;size_t left=len;
    int rc=1;
    while(left){
        struct folio_batch batch;pgoff_t cursor=index;unsigned n=0,i=0;
        folio_batch_init(&batch);
        if(grouped){
            n=filemap_get_folios_contig(mapping,&cursor,last,&batch);st->batches++;
            while(i<n&&left){
                size_t bytes=min_t(size_t,left,4096);
                rc=direct_hot_equal(sb,mapping,batch.folios[i],index,expected,bytes);
                if(rc==2)break;
                st->hot++;st->pages++;st->bytes+=bytes;
                if(rc!=1)goto release;
                expected+=bytes;left-=bytes;index++;i++;
            }
        }
        folio_batch_release(&batch);
        if(!left)return 1;
        if(grouped&&i==n&&n)continue;
        {
            size_t bytes=min_t(size_t,left,4096);
            rc=direct_scalar_equal(sb,(u64)index<<12,expected,bytes,scratch,st);
            if(grouped)st->fallback++;
            if(rc!=1)return rc;
            expected+=bytes;left-=bytes;index++;
        }
        continue;
release:
        folio_batch_release(&batch);return rc;
    }
    return 1;
}

/* Every plan entry is a previously audited complete native read range.
 * Validate the C-side coordinates again; neither plan nor expected bytes
 * are derived from the current disk without the initial #83 admission.
 * The fast path does not trust a persistent folio ref or stale generation.
 * Match every byte; a mismatch is a failed current cohort, never a hit.
 */
static int direct_compare_plan(struct super_block *sb,const struct direct_read_span *plan,size_t count,
       const u8 *expected,size_t len,u8 *scratch,struct direct_cmp_stats *stats,bool grouped)
{
    struct rntfs_sb *mnt=sb->s_fs_info;size_t i;int rc;
    lockdep_assert_held(&mnt->write_lock);
    if(!sb_rdonly(sb)||!bdev_read_only(sb->s_bdev)||PAGE_SIZE!=4096||sb->s_blocksize!=4096||
       !plan||!count||count>rntfs_direct_plan_capacity()||!expected||!len||len>DIRECT_BUNDLE_MAX||!scratch)
        return -EOPNOTSUPP;
    for(i=0;i<count;i++){
        const struct direct_read_span *p=plan+i;
        u64 end,wire_end;
        if(!p->bytes||p->physical%4096||check_add_overflow(p->physical,p->bytes,&end)||
           end>bdev_nr_bytes(sb->s_bdev)||check_add_overflow(p->offset,p->bytes,&wire_end)||wire_end>len)
            return -EUCLEAN;
        rc=direct_span_equal(sb,p->physical,expected+p->offset,p->bytes,scratch,stats,grouped);
        if(rc!=1)return rc?rc:-EUCLEAN;
    }
    return 0;
}
static int direct_compare_experiment(struct super_block *sb,const struct direct_read_span *plan,size_t count,
    const u8 *expected,size_t len)
{
    u8 *scratch,digest[SHA256_DIGEST_SIZE];u64 total_bytes=0,total_pages=0;
    u64 sum[2]={},minimum[2]={U64_MAX,U64_MAX},maximum[2]={};
    struct direct_cmp_stats total[2]={};size_t i;unsigned int round,pass;int rc;
    // Fixed bounded ordinary workload only; not a new mount mode or writer.
    if(direct_compare_rounds<1||direct_compare_rounds>64||!count||count>rntfs_direct_plan_capacity())
        return -EOPNOTSUPP;
    static_assert(sizeof(struct direct_read_span)==24);
    for(i=0;i<count;i++){
        if(check_add_overflow(total_bytes,plan[i].bytes,&total_bytes)||
           check_add_overflow(total_pages,DIV_ROUND_UP_ULL(plan[i].bytes,4096),&total_pages))
            return -EUCLEAN;
    }
    sha256((const u8 *)plan,count*sizeof(*plan),digest);
    pr_info("DIRECT_PLAN spans=%zu payload=%llu pages=%llu sha=%*phN\n",count,total_bytes,total_pages,32,digest);
    scratch=kmalloc(4096,GFP_NOFS);if(!scratch)return -ENOMEM;
    for(round=0;round<direct_compare_rounds;round++){
        for(pass=0;pass<2;pass++){
            // Alternate order so each policy gets coldest-of-this-round
            // and then hot cache; all native pages were initially captured.
            bool grouped=(round+pass)&1;
            unsigned mode=grouped?1:0;u64 t0=ktime_get_ns(),elapsed;
            struct direct_cmp_stats s={};
            rc=direct_compare_plan(sb,plan,count,expected,len,scratch,&s,grouped);
            elapsed=ktime_get_ns()-t0;
            if(rc)goto out;
            if(s.bytes!=total_bytes||s.pages!=total_pages||
               (grouped?s.hot+s.fallback!=total_pages:s.hot||s.fallback||s.batches)){
                rc=-EUCLEAN;goto out;
            }
            sum[mode]+=elapsed;minimum[mode]=min(minimum[mode],elapsed);maximum[mode]=max(maximum[mode],elapsed);
            total[mode].bytes+=s.bytes;total[mode].pages+=s.pages;total[mode].hot+=s.hot;
            total[mode].fallback+=s.fallback;total[mode].batches+=s.batches;
        }
    }
    for(i=0;i<2;i++)pr_info("DIRECT_COMPARE grouped=%zu rounds=%u ns=%llu min_ns=%llu max_ns=%llu bytes=%llu pages=%llu hot=%llu fallback=%llu batches=%llu\n",
        i,direct_compare_rounds,sum[i],minimum[i],maximum[i],total[i].bytes,total[i].pages,
        total[i].hot,total[i].fallback,total[i].batches);
    rc=0;
out:
    kfree(scratch);return rc;
}

