/* SPDX-License-Identifier: GPL-2.0-only */
/* Exact #69 grouped comparator, isolated Standard adaptation. */
/* New isolated exact census path. No folio or BH reference persists
 * beyond one bounded comparison call. The original reader remains the
 * authority for any hole, invalidation, contention or noncanonical state.
 */
static bool standard_grouped,standard_log_batch,standard_validation_shadow;
module_param(standard_grouped,bool,0400);
module_param(standard_log_batch,bool,0400);
module_param(standard_validation_shadow,bool,0400);
int rntfs_grouped_census(void *ctx)
{
    struct super_block *sb=ctx;
    struct rntfs_sb *mnt=sb->s_fs_info;
    return standard_grouped&&mnt->typed_ready;
}
static bool census_bh_ok(struct super_block *sb,struct folio *f,struct buffer_head *bh,pgoff_t index)
{
    return bh&&bh->b_this_page==bh&&bh->b_folio==f&&bh->b_bdev==sb->s_bdev&&
        bh->b_blocknr==index&&bh->b_size==4096&&bh_offset(bh)==0&&
        buffer_mapped(bh)&&buffer_uptodate(bh)&&!buffer_dirty(bh)&&!buffer_write_io_error(bh);
}
/* 2 = cannot safely compare this reference, use the original reader.
 * The current mapping membership, folio index/size and single BH are
 * checked under the folio lock; the buffer is then trylocked and checked
 * again before comparing all requested bytes. No persistent pin and no
 * inference of content from a generation, dirty bit, or previous hit. */
static int census_hot_equal(struct super_block *sb,struct address_space *mapping,
          struct folio *f,pgoff_t index,const u8 *expected,size_t len)
{
    struct buffer_head *bh;int rc=2;
    if(!folio_trylock(f))return rc;
    if(folio_mapping(f)!=mapping||f->index!=index||folio_size(f)!=4096||
       folio_test_writeback(f)||!folio_test_private(f))goto out;
    bh=folio_buffers(f);
    if(!census_bh_ok(sb,f,bh,index)||!trylock_buffer(bh))goto out;
    if(census_bh_ok(sb,f,bh,index))rc=!memcmp(bh->b_data,expected,len);
    unlock_buffer(bh);
out:
    folio_unlock(f);return rc;
}
static int census_span_impl(struct super_block *sb,u64 off,const u8 *expected,size_t count)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct address_space *mapping=sb->s_bdev->bd_mapping;
    pgoff_t index=off>>PAGE_SHIFT,last=(off+count-1)>>PAGE_SHIFT;
    int rc=1;size_t left=count;
    while(left){
        struct folio_batch batch;pgoff_t cursor=index;unsigned n,i=0;
        folio_batch_init(&batch);
        n=filemap_get_folios_contig(mapping,&cursor,last,&batch);mnt->census_batches++;
        /* Do not trust the iterator cursor or returned size as coverage.
         * Each ref must equal the next independently calculated index.
         * On a gap or unsuitable ref, release all and compare that exact
         * block with sb_bread before advancing. */
        while(i<n&&left){
            size_t len=min_t(size_t,left,4096);
            rc=census_hot_equal(sb,mapping,batch.folios[i],index,expected,len);
            if(rc==2)break;
            mnt->census_hot++;mnt->census_pages++;
            if(rc!=1)goto release;
            expected+=len;left-=len;index++;i++;
        }
        folio_batch_release(&batch);
        if(!left)return 1;
        if(i==n&&n)continue;
        {
            size_t len=min_t(size_t,left,4096);
            rc=rntfs_compare_native_block(sb,(u64)index<<PAGE_SHIFT,expected,len);
            mnt->census_fallback++;mnt->census_pages++;
            if(rc!=1)return rc;
            expected+=len;left-=len;index++;
        }
        continue;
release:
        folio_batch_release(&batch);return rc;
    }
    return 1;
}
int rntfs_compare_native_span(void *ctx,u64 off,const u8 *expected,size_t count)
{
    struct super_block *sb=ctx;struct rntfs_sb *mnt=sb->s_fs_info;
    u64 end;int rc;
    if(!mnt->typed_ready||!standard_grouped||!expected||!count||count>64*4096||
       sb->s_blocksize!=4096||PAGE_SIZE!=4096||!IS_ALIGNED(off,4096)||
       check_add_overflow(off,(u64)count,&end)||end>bdev_nr_bytes(sb->s_bdev))return -EUCLEAN;
    lockdep_assert_held(&mnt->write_lock);
    mnt->census_spans++;rc=census_span_impl(sb,off,expected,count);
    if(rc<0)return rc;
    if(standard_validation_shadow){
        int scalar=1;size_t i;
        for(i=0;i<count;i+=4096){
            scalar=rntfs_compare_native_block(sb,off+i,expected+i,min_t(size_t,count-i,4096));
            if(scalar!=1)break;
        }
        if(scalar!=rc)return -EUCLEAN;
    }
    return rc;
}

/* Log preflight: validated native LOG run, ordinary coherent cached READs.
 * Bound refs, validate every identity, wait all and inspect every byte. */
#define LV_PAGES 32u
int rntfs_standard_empty_log_span(void *ctx,u64 off,size_t pages)
{
    struct super_block *sb=ctx;struct rntfs_sb *mnt=sb->s_fs_info;
    struct buffer_head *bhs[LV_PAGES];size_t i,refs=0;u64 end;int rc=-EUCLEAN;
    if(!standard_log_batch||!mnt->standard_work||mnt->typed_ready||
       !pages||pages>LV_PAGES||off%4096||sb->s_blocksize!=4096||PAGE_SIZE!=4096||
       check_add_overflow(off,(u64)pages*4096,&end)||end>bdev_nr_bytes(sb->s_bdev))return -EUCLEAN;
    for(i=0;i<pages;i++){
        struct buffer_head *bh=sb_getblk(sb,(off>>12)+i);
        if(!bh){rc=-ENOMEM;goto out;}
        bhs[refs++]=bh;
        if(bh->b_bdev!=sb->s_bdev||bh->b_blocknr!=(off>>12)+i||bh->b_size!=4096||
           !buffer_mapped(bh)||buffer_dirty(bh)||buffer_write_io_error(bh))goto out;
    }
    bh_read_batch(pages,bhs);
    rc=0;
    for(i=0;i<pages;i++){
        wait_on_buffer(bhs[i]);
        if(!buffer_uptodate(bhs[i])||buffer_dirty(bhs[i])||buffer_write_io_error(bhs[i]))rc=-EIO;
    }
    if(rc)goto out;
    for(i=0;i<pages;i++){
        struct buffer_head *bh=bhs[i];
        lock_buffer(bh);
        if(bh->b_bdev!=sb->s_bdev||bh->b_blocknr!=(off>>12)+i||bh->b_size!=4096||
           !buffer_mapped(bh)||!buffer_uptodate(bh)||buffer_dirty(bh)||buffer_write_io_error(bh))rc=-EIO;
        else if(memchr_inv(bh->b_data,0xff,4096))rc=-EOPNOTSUPP;
        unlock_buffer(bh);
        if(rc)goto out;
    }
    mnt->log_pages+=pages;mnt->log_batches++;
out:
    while(refs)brelse(bhs[--refs]);
    return rc;
}
