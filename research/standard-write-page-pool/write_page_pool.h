/* SPDX-License-Identifier: GPL-2.0-only */
/* Optional, bounded allocation transport. NOT an I/O or authority optimization:
 * only replace the cold order-0 allocation part of filemap_grab_folio.
 *
 * Each slot owns one unbound order-0 reference. Only the actual write_begin
 * requested page can insert one through filemap_add_folio (memcg/xarray/LRU/
 * locked-folio rules). Ordinary user copy/short-copy repair and dirty/WB
 * logic are unchanged. No prefault, no larger folios, no speculative cache
 * insertions or dirtying, no lifetime past the synchronous VFS write.
 *
 * The existing pinned-inode exclusive lock serializes the whole scope.
 * Restrict to a sole possible/online NUMA node and no task policy/spread;
 * otherwise use the exact original path, including any allocation failure.
 */
static bool sdp_policy(struct address_space *mapping)
{
    if(mapping_min_folio_order(mapping)||mapping_max_folio_order(mapping)||
       num_possible_nodes()!=1||num_online_nodes()!=1||
       cpuset_do_page_mem_spread()||
       (mapping_gfp_mask(mapping)&(__GFP_NOFAIL|__GFP_MEMALLOC)))return false;
#ifdef CONFIG_NUMA
    if(READ_ONCE(current->mempolicy))return false;
#endif
    return true;
}
static void sdp_release(struct rntfs_sb *mnt)
{
    unsigned i;
    for(i=0;i<SDP_MAX;i++)if(mnt->sdp.page[i]){
        put_page(mnt->sdp.page[i]);mnt->sdp.page[i]=NULL;mnt->sdp.released++;
    }
    mnt->sdp.n=0;
}
static int sdp_start(struct kiocb *iocb, size_t count)
{
    struct inode *inode=file_inode(iocb->ki_filp);
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    if(!standard_write_pool_pages||!mnt->standard_work||!mnt->standard_normal_fast_requested)return 0;
    lockdep_assert_held_write(&inode->i_rwsem);
    if(mnt->sdp.owner||mnt->sdp.n)return -EUCLEAN;
    mnt->sdp.requests++;
    if(count<2*PAGE_SIZE||!sdp_policy(inode->i_mapping)){
        mnt->sdp.policy_or_small++;return 0;
    }
    /* The existing preflight checked exact fixed initialized DATA and bounds. */
    mnt->sdp.owner=iocb;mnt->sdp.task=current;
    mnt->sdp.start=iocb->ki_pos;mnt->sdp.end=iocb->ki_pos+count;
    mnt->sdp.active++;
    return 0;
}
static void sdp_finish(struct kiocb *iocb)
{
    struct inode *inode=file_inode(iocb->ki_filp);
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    if(!standard_write_pool_pages)return;
    lockdep_assert_held_write(&inode->i_rwsem);
    if(!mnt->sdp.owner)return;
    if(WARN_ON_ONCE(mnt->sdp.owner!=iocb||mnt->sdp.task!=current))return;
    sdp_release(mnt);
    mnt->sdp.owner=NULL;mnt->sdp.task=NULL;
    mnt->sdp.start=mnt->sdp.end=0;
}
static struct folio *sdp_grab(const struct kiocb *iocb,struct address_space *mapping,
                             loff_t pos,unsigned len)
{
    struct rntfs_sb *mnt=mapping->host->i_sb->s_fs_info;
    pgoff_t index=pos>>PAGE_SHIFT;
    struct folio *f,*probe_old=NULL;
    gfp_t gfp=mapping_gfp_mask(mapping);
    unsigned long n,want;
    int err;
    if(!standard_write_pool_pages)
        return filemap_grab_folio(mapping,index);
    lockdep_assert_held_write(&mapping->host->i_rwsem);
    if(mnt->sdp.owner!=iocb||mnt->sdp.task!=current)
        return filemap_grab_folio(mapping,index);
    mnt->sdp.grabs++;
    if(len!=PAGE_SIZE||pos<0||!IS_ALIGNED(pos,PAGE_SIZE)||
       pos<mnt->sdp.start||pos>=mnt->sdp.end||
       PAGE_SIZE>mnt->sdp.end-pos||!sdp_policy(mapping)){
        /* Policy might change across a sleeping call. Do not retain unused
         * preallocations across a newly unsupported use. */
        sdp_release(mnt);
        mnt->sdp.fallback++;return filemap_grab_folio(mapping,index);
    }
    /* Exact original cache lookup/lock/access semantics with no allocation. */
    f=__filemap_get_folio(mapping,index,FGP_LOCK|FGP_ACCESSED,gfp);
    if(!IS_ERR(f)){mnt->sdp.hits++;return f;}
    if(PTR_ERR(f)!=-ENOENT){mnt->sdp.fallback++;return filemap_grab_folio(mapping,index);}
    mnt->sdp.misses++;
    if(!mnt->sdp.n){
        want=min_t(unsigned long,standard_write_pool_pages,(mnt->sdp.end-pos)>>PAGE_SHIFT);
        if(standard_write_pool_probe==1){
            /* Synthetic only: an empty optional pool is the same fallback
             * as allocation returning zero, not a real OOM. */
            mnt->sdp.probe_empty++;mnt->sdp.fallback++;
            return filemap_grab_folio(mapping,index);
        }
        mnt->sdp.alloc_calls++;mnt->sdp.requested+=want;
        /* Respect the mapping's GFP/memory-init/cpuset rules. Optional
         * preallocation must not trigger extra direct reclaim/OOM. Any
         * short/empty result leaves the original blocking fallback. */
        n=alloc_pages_bulk((gfp&~__GFP_DIRECT_RECLAIM)|__GFP_NOWARN,want,mnt->sdp.page);
        if(WARN_ON_ONCE(n>want)){sdp_release(mnt);return ERR_PTR(-EUCLEAN);}
        mnt->sdp.allocated+=n;mnt->sdp.n=n;
        if(n<want)mnt->sdp.short_alloc++;
        mnt->sdp.max_live=max_t(u64,mnt->sdp.max_live,n);
        if(!n){mnt->sdp.fallback++;return filemap_grab_folio(mapping,index);}
    }
    /* Use only the actual requested index. Drop ownership from pool before
     * insertion: caller owns one ref on success, our put on failure. */
    f=page_folio(mnt->sdp.page[--mnt->sdp.n]);
    mnt->sdp.page[mnt->sdp.n]=NULL;
    __folio_set_referenced(f);
    if(standard_write_pool_probe==2){
        /* Test-only actual collision, using original clean cache insertion.
         * Do not fabricate an EEXIST or alter bytes. */
        probe_old=filemap_grab_folio(mapping,index);
        if(!IS_ERR(probe_old)){
            folio_unlock(probe_old);mnt->sdp.probe_collision++;
        }else probe_old=NULL;
    }
    err=filemap_add_folio(mapping,f,index,gfp);
    if(probe_old)folio_put(probe_old);
    if(!err){mnt->sdp.inserted++;return f;}
    if(err==-EEXIST)mnt->sdp.collisions++;
    else mnt->sdp.add_errors++;
    folio_put(f);mnt->sdp.released++;mnt->sdp.fallback++;
    return filemap_grab_folio(mapping,index);
}
