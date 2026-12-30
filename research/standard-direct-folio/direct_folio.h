/* SPDX-License-Identifier: GPL-2.0-only */
/* Extra opt-in ONLY within the already synthetic conditional NORMAL
 * fixed-DATA writer. Not a new authority or durability mode.
 *
 * The original sink validated the exact per-page physical plan and
 * duplicate rejection before calling here. A direct route is allowed
 * only when every byte of those ranges has no bdev pagecache folio and
 * the relevant namespace/cache insertion paths are excluded for these
 * synchronous BIOs. Any noneligibility before submission leaves the
 * original coherent sink entirely unchanged. */
#include "direct_ranges.h"
static bool standard_direct_folio;
module_param(standard_direct_folio,bool,0400);

enum rdf_fallback_reason {
    RDF_TOPOLOGY=0,RDF_OPENERS,RDF_LOCK,RDF_CACHE,RDF_FALLBACK_REASONS
};

static int rdf_cache_state(struct address_space *mapping,const struct ew_work *w,size_t n,u64 limit)
{
    size_t i=0;
    u64 first,last;
    int rr;
    while((rr=rdf_next_range(w->order,n,&i,limit,&first,&last))>0)
        if(filemap_range_has_page(mapping,first,last))return 1;
    return rr<0?-EUCLEAN:0;
}

/* Source reference + WB lifetime is owned by typed_buffered_commit, not
 * the BIO. The enclosing checked fence and publication still happen before
 * the caller ends WB or puts even one borrowed file folio. */
static int rdf_sources(struct super_block *sb,const struct rntfs_buffered_batch *batch)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct inode *inode=mnt->typed_pin;
    struct address_space *mapping;
    u64 previous=0;
    size_t i;
    if(!mnt->standard_normal_fast_requested||!mnt->standard_session_shadow||
       mnt->standard_admitted!=batch||
       !batch->borrowed||batch->tail_valid||!inode||inode->i_sb!=sb||
       !batch->count||!mnt->extent_io)return -EUCLEAN;
    mapping=inode->i_mapping;
    if(!mapping||mapping->host!=inode||mapping==sb->s_bdev->bd_mapping)return -EUCLEAN;
    for(i=0;i<batch->count;i++){
        struct folio *f=batch->folios[i];u64 off,end;
        if(!f||f->mapping!=mapping||folio_size(f)!=B||!folio_test_writeback(f)||
           !folio_test_uptodate(f)||folio_test_dirty(f))return -EUCLEAN;
        off=folio_pos(f);
        if(off%B||off<previous||check_add_overflow(off,(u64)B,&end)||
           end>mnt->profile->logical[0]||
           batch->plan[i]!=mnt->extent_io->phys[i])return -EUCLEAN;
        previous=end;
    }
    return 0;
}

static bool rdf_topology(struct super_block *sb)
{
    struct block_device *bdev=sb->s_bdev;
    struct gendisk *disk=bdev->bd_disk;
    struct address_space *mapping=bdev->bd_mapping;
    return IS_ENABLED(CONFIG_BUFFER_HEAD)&&sb->s_bdev_file&&
        file_bdev(sb->s_bdev_file)==bdev&&sb->s_bdev_file->f_mapping==mapping&&
        mapping&&mapping->host&&mapping->host->i_mapping==mapping&&
        I_BDEV(mapping->host)==bdev&&bdev==bdev_whole(bdev)&&
        !bdev_is_partition(bdev)&&disk->part0==bdev&&
        bdev_nr_bytes(bdev)==SWAP_VOLUME&&bdev_logical_block_size(bdev)==512&&
        bdev_physical_block_size(bdev)==B&&
        !strcmp(disk->disk_name,"vda")&&disk_to_dev(disk)->parent&&
        !strcmp(dev_driver_string(disk_to_dev(disk)->parent),"virtio_blk");
}

/* No fallback after the direct route is selected. In particular a genuine
 * blk_status_to_errno() == -EAGAIN is still failure, not a routing hint.
 * All fallbacks are separately indicated with !handled and rc == 0.
 *
 * Do not block acquiring any of the three NEW locks while holding the
 * mount writer. The trylock order matches block open/partition rescan and
 * set_blocksize -> inode -> invalidate_lock. The virtio submit/completion
 * path does not acquire any of these locks. Real devices/hotplug and
 * arbitrary external kernel I/O are deliberately not qualified here. */
static noinline int rdf_data(struct super_block *sb,const struct rntfs_buffered_batch *batch,
                             bool *handled)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct block_device *bdev=sb->s_bdev;
    struct gendisk *disk=bdev->bd_disk;
    struct address_space *mapping=bdev->bd_mapping;
    struct ew_work *w=mnt->extent_io;
    size_t n=batch->count,i,j,prepared=0;
    unsigned long part=1;
    bool disk_locked=false,inode_locked=false,invalidate_locked=false,sent=false;
    int fallback=-1,rc;
    struct blk_plug plug;
    lockdep_assert_held(&mnt->write_lock);
    *handled=true;mnt->direct_attempts++;
    rc=rdf_sources(sb,batch);if(rc)goto out;
    if(!rdf_topology(sb)){fallback=RDF_TOPOLOGY;goto out;}
    /* Allocate and completely construct each BIO before bdev locking;
     * no source bytes are changed, and no buffer cache is created. */
    for(i=0;i<n;){
        struct ew_span *span=&w->span[prepared];size_t end=i+1;
        while(end<n&&end-i<BIO_MAX_VECS&&w->phys[end]==w->phys[i]+(end-i)*B)end++;
        span->first=i;span->n=end-i;
        span->bio=bio_kmalloc(span->n,GFP_NOFS);
        if(!span->bio){rc=-ENOMEM;goto out;}
        bio_init_inline(span->bio,bdev,span->n,REQ_OP_WRITE|REQ_SYNC);prepared++;
        init_completion(&span->complete);span->status=BLK_STS_OK;
        span->bio->bi_iter.bi_sector=w->phys[i]>>SECTOR_SHIFT;
        span->bio->bi_private=span;span->bio->bi_end_io=ew_endio;
        for(j=i;j<end;j++){
            if(!bio_add_folio(span->bio,batch->folios[j],B,0)){rc=-EOPNOTSUPP;goto out;}
        }
        if(span->bio->bi_iter.bi_size!=span->n*B){rc=-EUCLEAN;goto out;}
        i=end;
    }
    if(!mutex_trylock(&disk->open_mutex)){fallback=RDF_LOCK;goto out;}
    disk_locked=true;
    if(!rdf_topology(sb)||!disk_live(disk)){fallback=RDF_TOPOLOGY;goto out;}
    if(disk_openers(disk)!=1||disk->open_partitions){fallback=RDF_OPENERS;goto out;}
    if(xa_find(&disk->part_tbl,&part,ULONG_MAX,XA_PRESENT)){fallback=RDF_TOPOLOGY;goto out;}
    if(!inode_trylock(mapping->host)){fallback=RDF_LOCK;goto out;}
    inode_locked=true;
    if(!down_write_trylock(&mapping->invalidate_lock)){fallback=RDF_LOCK;goto out;}
    invalidate_locked=true;
    rc=rdf_cache_state(mapping,w,n,SWAP_VOLUME);
    if(rc>0){fallback=RDF_CACHE;goto out;}
    if(rc<0)goto out;
    /* All original native/session/physical guards remain outside this
     * transport. Recheck source identity and terminal observation after
     * our eligibility locks and immediately before the first submit. */
    rc=rdf_sources(sb,batch);if(rc)goto out;
    for(i=0;i<n;i++)flush_dcache_folio(batch->folios[i]);
    if(standard_fast_error(mnt)||bdev_read_only(bdev)||!disk_live(disk)){
        rc=-EIO;goto out;
    }
    mnt->direct_selected++;mnt->direct_pages+=n;mnt->direct_bios+=prepared;
    sent=true;
    blk_start_plug(&plug);
    for(i=0;i<prepared;i++)submit_bio(w->span[i].bio);
    blk_finish_plug(&plug);
    rc=0;
    for(i=0;i<prepared;i++){
        struct ew_span *sp=&w->span[i];
        wait_for_completion(&sp->complete);
        if(sp->status)rc=blk_status_to_errno(sp->status);
    }
    mnt->direct_drained++;
    /* No bdev target page may have unexpectedly appeared while the
     * direct BIOs were outstanding. Fail closed after draining if this
     * invariant or source identity is ever contradicted. No retry. */
    if(rdf_cache_state(mapping,w,n,SWAP_VOLUME)){
        mnt->direct_post_fail++;if(!rc)rc=-EUCLEAN;
    }
    if(rdf_sources(sb,batch)||!rdf_topology(sb)||!disk_live(disk)||
       bdev_read_only(bdev)||standard_fast_error(mnt)){
        if(!rc)rc=-EIO;
    }
out:
    if(invalidate_locked)filemap_invalidate_unlock(mapping);
    if(inode_locked)inode_unlock(mapping->host);
    if(disk_locked)mutex_unlock(&disk->open_mutex);
    while(prepared){
        struct ew_span *sp=&w->span[--prepared];
        bio_uninit(sp->bio);kfree(sp->bio);sp->bio=NULL;
    }
    if(fallback>=0){
        if(WARN_ON_ONCE(sent||fallback>=RDF_FALLBACK_REASONS))return -EUCLEAN;
        mnt->direct_fallback[fallback]++;*handled=false;return 0;
    }
    if(rc){mnt->direct_fail++;if(sent)pr_err_ratelimited("direct borrowed DATA completion returned %d\n",rc);}
    return rc;
}
