/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated scratch-extent fixture: only targets that were re-derived and
 * proved by the calling single-writer Rust/C admission. Each window has
 * four BIOs of up to 256 pages, all submitted before waiting. The bdev BH
 * cache follows actual completion (never dirtied ahead of release).
 */
#define SX_BIOS 4U
#define SX_PAGES 256U
#define SX_WINDOW ((size_t)SX_BIOS*SX_PAGES*SWAP_BLOCK)
struct sx_request { struct bio *bio; struct completion done; blk_status_t status; };
static void sx_endio(struct bio *bio){
    struct sx_request *r=bio->bi_private;r->status=bio->bi_status;complete(&r->done);
}
static int sx_window(struct super_block *sb,u64 start,u64 verified,size_t relative,
                     unsigned epoch,const u8 *src,bool *submitted)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct sx_request req[SX_BIOS]={};
    struct buffer_head **bh=NULL;struct blk_plug plug;size_t i,j,ref=0,locked=0;
    u64 off,end,allowed_end;int rc=-EIO;*submitted=false;
    if(!mnt||!mnt->experimental_overwrite||mnt->write_failed||sb_rdonly(sb)||bdev_read_only(sb->s_bdev)||
       epoch<1||epoch>3||start!=verified||verified!=swap_ranges[epoch%2]||
       !IS_ALIGNED(start,SWAP_BLOCK)||relative%SX_WINDOW||relative>SWAP_BYTES-SX_WINDOW||
       check_add_overflow(start,(u64)relative,&off)||check_add_overflow(off,(u64)SX_WINDOW,&end)||
       check_add_overflow(start,(u64)SWAP_BYTES,&allowed_end)||end>allowed_end||end>bdev_nr_bytes(sb->s_bdev))return -EUCLEAN;
    lockdep_assert_held(&mnt->write_lock);
    if(PAGE_SIZE!=SWAP_BLOCK||sb->s_blocksize!=SWAP_BLOCK||BIO_MAX_VECS<SX_PAGES||
       !IS_ALIGNED((unsigned long)src,PAGE_SIZE))return -EOPNOTSUPP;
    bh=kcalloc(SX_BIOS*SX_PAGES,sizeof(*bh),GFP_NOFS);
    if(!bh)return -ENOMEM;
    for(i=0;i<SX_BIOS;i++){
        struct sx_request *r=&req[i];init_completion(&r->done);
        r->bio=bio_alloc(sb->s_bdev,SX_PAGES,REQ_OP_WRITE|REQ_SYNC,GFP_NOFS);
        if(!r->bio){rc=-ENOMEM;goto done;}
        r->bio->bi_iter.bi_sector=(off+(u64)i*SX_PAGES*SWAP_BLOCK)>>SECTOR_SHIFT;
        r->bio->bi_end_io=sx_endio;r->bio->bi_private=r;
        for(j=0;j<SX_PAGES;j++){
            const void *p=src+(i*SX_PAGES+j)*PAGE_SIZE;struct page *pg;
            pg=is_vmalloc_addr(p)?vmalloc_to_page(p):(virt_addr_valid(p)?virt_to_page(p):NULL);
            if(!pg||bio_add_page(r->bio,pg,PAGE_SIZE,0)!=PAGE_SIZE){rc=-EOPNOTSUPP;goto done;}
        }
        if(r->bio->bi_iter.bi_size!=SX_PAGES*PAGE_SIZE){rc=-EOPNOTSUPP;goto done;}
    }
    /* Full window planned and every cache reference acquired BEFORE locking
     * or touching a target. Always increasing physical order. */
    for(i=0;i<SX_BIOS*SX_PAGES;i++){
        bh[i]=sb_getblk(sb,(off>>sb->s_blocksize_bits)+i);
        if(!bh[i]){rc=-ENOMEM;goto done;}ref++;
    }
    for(i=0;i<ref;i++){
        lock_buffer(bh[i]);locked++;
        if(buffer_dirty(bh[i])){rc=-EIO;goto done;}
        if(folio_size(bh[i]->b_folio)!=PAGE_SIZE||folio_test_uptodate(bh[i]->b_folio)||
           bh[i]->b_size!=SWAP_BLOCK||offset_in_page(bh[i]->b_data)){rc=-EOPNOTSUPP;goto done;}
    }
    for(i=0;i<ref;i++)clear_buffer_uptodate(bh[i]);
    *submitted=true;blk_start_plug(&plug);
    for(i=0;i<SX_BIOS;i++)submit_bio(req[i].bio);
    blk_finish_plug(&plug);rc=0;
    for(i=0;i<SX_BIOS;i++){wait_for_completion(&req[i].done);if(req[i].status!=BLK_STS_OK)rc=-EIO;}
    if(!rc){
        for(i=0;i<ref;i++){
            memcpy(bh[i]->b_data,src+i*SWAP_BLOCK,SWAP_BLOCK);
            clear_buffer_write_io_error(bh[i]);set_buffer_uptodate(bh[i]);
        }
    }else{
        /* ALL completion callbacks joined. Leave ALL target BHs invalid.
         * Do not turn this into an EOPNOTSUPP retry or a publication. */
        pr_err("SX_POST_SUBMIT_EIO window=%zu bios=%u joined=%u\n",relative/SX_WINDOW,SX_BIOS,SX_BIOS);
    }
done:
    while(locked)unlock_buffer(bh[--locked]);
    while(ref)brelse(bh[--ref]);
    for(i=0;i<SX_BIOS;i++)if(req[i].bio)bio_put(req[i].bio);
    kfree(bh);return rc;
}
