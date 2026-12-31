/* SPDX-License-Identifier: GPL-2.0-only */
/* Large mutable folio experiment: fixed initialized DATA, opt-in NORMAL only.
 * No writable mmap, resize or external raw writer; same mounted identity.
 * Entire folio uptodate is earned before partial dirtying. Actual dirty 4K
 * blocks are tracked separately and later leased to one WB owner.
 */
#define SLF_MAX 16u
struct slf_read_work { u64 phys[SLF_MAX];struct ew_span span[SLF_MAX]; };
static bool slf_bound(struct inode *inode,struct folio *f)
{
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    loff_t base=folio_pos(f),size=i_size_read(inode);
    size_t n=folio_size(f),pages=folio_nr_pages(f);
    return standard_large_folio_pages&&mnt->standard_normal_fast_requested&&mnt->standard_work&&
        mnt->profile&&inode->i_ino==mnt->profile->id[0]&&
        (!mnt->typed_pin||mnt->typed_pin==inode)&&mnt->typed_ready&&
        f->mapping==inode->i_mapping&&folio_test_locked(f)&&
        pages&&pages<=standard_large_folio_pages&&pages<=SLF_MAX&&
        n==pages*B&&base>=0&&size==mnt->profile->logical[0]&&
        IS_ALIGNED(base,n)&&base<size&&n<=size-base;
}
static int slf_block_phys(struct inode *inode,u64 off,u64 *phys)
{
    struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct rntfs_file_data *d=inode->i_private;
    u64 p=rphys(mnt,mnt->range_side,off/B),live=0,left=0,other=0,span=0;
    int rc;
    if(!p||p==U64_MAX||p%B||p>SWAP_VOLUME-B)return -EUCLEAN;
    rc=standard_session_cached_piece(mnt,d,off,&live,&left);
    if(rc!=1||p!=live||left<B)return -EUCLEAN;
    rc=rntfs_map_direct_span(mnt->parser,d->parser,off,B,&other,&span);
    if(rc!=1||other!=p||span<B)return -EUCLEAN;
    *phys=p;return 0;
}
/* All spans prepared before submit. Once sent, drain all completions.
 * If allocation failed before submit, scalar fill remains available while
 * the same owner is locked and mount writer still serializes visibility. */
static noinline int slf_bio_read_locked(struct inode *inode,struct folio *folio,
                                       struct slf_read_work *w,bool *fallback)
{
    struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;
    size_t i,j,pages=folio_nr_pages(folio),prepared=0;
    int rc=0;
    struct blk_plug plug;
    lockdep_assert_held(&mnt->write_lock);
    *fallback=false;
    for(i=0;i<pages;){
        struct ew_span *s=&w->span[prepared];size_t end=i+1;
        while(end<pages&&w->phys[end]==w->phys[i]+(end-i)*B)end++;
        s->first=i;s->n=end-i;s->bio=bio_kmalloc(s->n,GFP_NOFS);
        if(!s->bio){*fallback=true;goto out;}
        bio_init_inline(s->bio,sb->s_bdev,s->n,REQ_OP_READ|REQ_SYNC);prepared++;
        init_completion(&s->complete);s->status=BLK_STS_OK;
        s->bio->bi_iter.bi_sector=w->phys[i]>>SECTOR_SHIFT;
        s->bio->bi_private=s;s->bio->bi_end_io=ew_endio;
        for(j=i;j<end;j++)
            if(!bio_add_folio(s->bio,folio,B,j*B)){*fallback=true;goto out;}
        if(s->bio->bi_iter.bi_size!=s->n*B){rc=-EUCLEAN;goto out;}
        i=end;
    }
    if(!prepared||i!=pages){rc=-EUCLEAN;goto out;}
    if(standard_fast_error(mnt)||mnt->write_failed||mnt->redo_closing){rc=-EIO;goto out;}
    mnt->slf_read_bios+=prepared;mnt->slf_bio_blocks+=pages;
    atomic64_add(pages,&mnt->buffered_fill_reads);
    blk_start_plug(&plug);
    for(i=0;i<prepared;i++)submit_bio(w->span[i].bio);
    blk_finish_plug(&plug);
    for(i=0;i<prepared;i++){
        wait_for_completion(&w->span[i].complete);
        if(w->span[i].status)rc=blk_status_to_errno(w->span[i].status);
    }
    if(rc)standard_fast_note_io_error(sb,rc);
    if(!rc&&(standard_fast_error(mnt)||mnt->write_failed||mnt->redo_closing))rc=-EIO;
out:
    while(prepared){
        struct ew_span *s=&w->span[--prepared];
        bio_uninit(s->bio);kfree(s->bio);s->bio=NULL;
    }
    return rc;
}
/* Fill all untouched bytes while folio locked. preserve is the actual
 * successful prefix of a cold full-folio overwrite; zero means read all.
 * The old order-zero refill path stays intact. No kmap across I/O. */
static noinline int slf_fill_locked(struct folio *folio,size_t preserve)
{
    struct inode *inode=folio->mapping->host;
    struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct rntfs_file_data *d=inode->i_private;
    size_t pages=folio_nr_pages(folio),i;
    struct slf_read_work *w;
    int rc=0;bool fallback=true;
    if(pages==1)return rntfs_buffered_fill_locked(folio,preserve);
    w=!preserve?kzalloc(sizeof(*w),GFP_NOFS):NULL;
    mutex_lock(&mnt->write_lock);
    if(standard_fast_error(mnt)||mnt->write_failed||mnt->redo_closing){rc=-EIO;goto out;}
    if(!slf_bound(inode,folio)||!d||!d->parser||d->resident||d->compression_unit||
       folio_test_dirty(folio)||folio_test_writeback(folio)||folio_test_uptodate(folio)||
       preserve>folio_size(folio)||!mnt->redo_scratch||
       mnt->typed_epoch||mnt->typed_pending||mnt->typed_layout||mnt->sc_layout||
       mnt->ss_serial||mnt->sc_epoch||mnt->sp_crc||mnt->journal||mnt->redo||mnt->redo_async||
       memchr_inv(mnt->range_side,0,RMASK)||typed_map(inode,mnt->typed_epoch)){
        rc=-EUCLEAN;goto out;
    }
    /* Every logical 4K block independently proved before any transfer. */
    for(i=0;i<pages;i++){
        u64 phys;
        rc=slf_block_phys(inode,folio_pos(folio)+i*B,&phys);if(rc)goto out;
        if(w)w->phys[i]=phys;
    }
    mnt->slf_read_large++;mnt->slf_read_pages+=pages;
    if(w&&rdf_topology(sb)){
        rc=slf_bio_read_locked(inode,folio,w,&fallback);if(rc)goto out;
    }
    if(fallback){
        for(i=0;i<pages;i++){
            size_t skip=preserve>i*B?min_t(size_t,B,preserve-i*B):0;
            if(skip==B)continue;
            atomic64_inc(&mnt->buffered_fill_reads);mnt->slf_scalar_blocks++;
            rc=rntfs_cached_read(sb,mnt->parser,d->parser,d->resident,folio_pos(folio)+i*B,mnt->redo_scratch,B);
            if(rc!=B){if(rc>=0)rc=-EIO;goto out;}
            memcpy_to_folio(folio,i*B+skip,mnt->redo_scratch+skip,B-skip);
        }
        rc=0;
    }
    if(!slf_bound(inode,folio)||folio_test_dirty(folio)||folio_test_writeback(folio)||
       folio_test_uptodate(folio)){rc=-EUCLEAN;goto out;}
    if(standard_fast_error(mnt)||mnt->write_failed||mnt->redo_closing){rc=-EIO;goto out;}
    flush_dcache_folio(folio);folio_mark_uptodate(folio);
out:
    if(rc){
        standard_fast_note_error(sb,rc);
        if(rc==-EUCLEAN||standard_fast_error(mnt)||mnt->write_failed){
            rntfs_latch_write_failed_locked(mnt);mapping_set_error(inode->i_mapping,rc);
        }
    }
    mutex_unlock(&mnt->write_lock);kfree(w);return rc;
}
static int slf_read_folio(struct file *file,struct folio *folio)
{
    int rc=slf_fill_locked(folio,0);
    folio_unlock(folio);return rc;
}
static void slf_readahead(struct readahead_control *rac)
{
    struct folio *f;
    while((f=readahead_folio(rac))!=NULL){
        if(!folio_test_uptodate(f))slf_fill_locked(f,0);
        folio_unlock(f);
    }
}
static const char slf_full_marker;
static int slf_write_begin(const struct kiocb *iocb,struct address_space *mapping,
                           loff_t pos,unsigned len,struct folio **foliop,void **fsdata)
{
    struct inode *inode=mapping->host;
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct rntfs_file_data *d=inode->i_private;
    struct folio *folio;
    size_t off,n;
    unsigned nofs;
    int rc=0;
    if(!iocb||file_inode(iocb->ki_filp)!=inode||!mnt->redo_buffered||!d||
       !READ_ONCE(d->write_verified)||pos<0||!len||len>standard_large_folio_pages*B||
       pos>i_size_read(inode)||len>i_size_read(inode)-pos)return -EINVAL;
    if(READ_ONCE(mnt->write_failed)||READ_ONCE(mnt->redo_closing))return -EIO;
    nofs=memalloc_nofs_save();
    /* Same cache lookup/access flags; allow core to try a supported order
     * derived from requested length and alignment, with native fallback. */
    folio=__filemap_get_folio(mapping,pos>>PAGE_SHIFT,
        FGP_LOCK|FGP_ACCESSED|FGP_CREAT|fgf_set_order(len),mapping_gfp_mask(mapping));
    memalloc_nofs_restore(nofs);
    if(IS_ERR(folio))return PTR_ERR(folio);
    if(!slf_bound(inode,folio)||pos<folio_pos(folio)||
       pos-folio_pos(folio)>=folio_size(folio)){rc=-EUCLEAN;goto fail;}
    folio_wait_writeback(folio);
    if(READ_ONCE(mnt->write_failed)||READ_ONCE(mnt->redo_closing)){rc=-EIO;goto fail;}
    off=pos-folio_pos(folio);n=min_t(size_t,len,folio_size(folio)-off);
    *fsdata=NULL;
    if(!folio_test_uptodate(folio)){
        if(folio_test_dirty(folio)){rc=-EUCLEAN;goto fail;}
        if(!off&&n==folio_size(folio))*fsdata=(void *)&slf_full_marker;
        else {rc=slf_fill_locked(folio,0);if(rc)goto fail;}
    }
    mnt->slf_write_begins++;if(folio_nr_pages(folio)>1)mnt->slf_write_large++;
    mnt->slf_max_pages=max_t(u64,mnt->slf_max_pages,folio_nr_pages(folio));
    *foliop=folio;return 0;
fail:
    if(rc==-EUCLEAN){
        mutex_lock(&mnt->write_lock);rntfs_latch_write_failed_locked(mnt);
        mapping_set_error(mapping,rc);mutex_unlock(&mnt->write_lock);
    }
    folio_unlock(folio);folio_put(folio);return rc;
}
static int slf_write_end(const struct kiocb *iocb,struct address_space *mapping,
                         loff_t pos,unsigned len,unsigned copied,struct folio *folio,void *fsdata)
{
    struct inode *inode=mapping->host;
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    size_t offset,first,last,i;
    int rc=copied;
    if(!iocb||file_inode(iocb->ki_filp)!=inode||!slf_bound(inode,folio)||
       pos<folio_pos(folio)||pos-folio_pos(folio)>=folio_size(folio)||
       len>folio_size(folio)-(pos-folio_pos(folio))||copied>len||
       (fsdata&&fsdata!=(void *)&slf_full_marker)){rc=-EUCLEAN;goto out;}
    offset=pos-folio_pos(folio);
    if(fsdata==(void *)&slf_full_marker){
        if(offset||len!=folio_size(folio)||folio_test_uptodate(folio)||folio_test_dirty(folio)){rc=-EUCLEAN;goto out;}
        if(copied==folio_size(folio)){
            flush_dcache_folio(folio);folio_mark_uptodate(folio);
            atomic64_add(folio_nr_pages(folio),&mnt->buffered_full_new);
        }else if(copied){
            rc=slf_fill_locked(folio,copied);if(rc)goto out;
            atomic64_inc(&mnt->buffered_short_fix);rc=copied;
        }
    }
    if(copied){
        if(!folio_test_uptodate(folio)){rc=-EUCLEAN;goto out;}
        /* Actual copied bytes only, including a partial first/last 4K.
         * Folio lock plus preceding checked WB wait gives one current owner.
         * Other owners may update disjoint bitmap bits concurrently. */
        first=pos/B;last=(pos+copied-1)/B;
        if(last>=PS_N||last>=EN_MAX_TARGET_PAGES){rc=-EUCLEAN;goto out;}
        for(i=first;i<=last;i++)set_bit(i,mnt->slf_dirty);
        folio_mark_dirty(folio);
    }
out:
    if(rc==-EUCLEAN){
        mutex_lock(&mnt->write_lock);rntfs_latch_write_failed_locked(mnt);
        mapping_set_error(mapping,rc);mutex_unlock(&mnt->write_lock);
    }
    folio_unlock(folio);folio_put(folio);return rc;
}
