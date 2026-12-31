/* SPDX-License-Identifier: GPL-2.0-only */
/* Optional direct-to-demanded-order0 folio for exact fixed NORMAL DATA.
 * No pending redo, no physical-range expansion, no lifetime across mount
 * writer or owner lock. Scalar fallback only before submit, same checks
 * remain for any dirty/writeback/short-copy path. */
static noinline int slg_one_fill_locked(struct folio *f)
{
    struct inode *inode=f->mapping->host;
    struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct bio *bio=NULL;u64 p=0;int rc=0;bool fallback=false;
    atomic64_inc(&mnt->slg_one_requested);
    mutex_lock(&mnt->write_lock);
    if(standard_fast_error(mnt)||mnt->write_failed||mnt->redo_closing){rc=-EIO;goto out;}
    if(folio_nr_pages(f)!=1||!rdf_topology(sb)||!mnt->redo_scratch){fallback=true;goto out;}
    rc=slg_identity_locked(inode);if(rc)goto out;
    if(!slf_bound(inode,f)||folio_test_dirty(f)||folio_test_writeback(f)||folio_test_uptodate(f)){
        rc=-EUCLEAN;goto out;
    }
    rc=slf_block_phys(inode,folio_pos(f),&p);if(rc)goto out;
    if(p>bdev_nr_bytes(sb->s_bdev)-B){rc=-EUCLEAN;goto out;}
    bio=bio_kmalloc(1,GFP_NOFS);
    if(!bio){fallback=true;goto out;}
    bio_init_inline(bio,sb->s_bdev,1,REQ_OP_READ|REQ_SYNC);
    bio->bi_iter.bi_sector=p>>SECTOR_SHIFT;
    if(!bio_add_folio(bio,f,B,0)){fallback=true;goto out;}
    if(bio->bi_iter.bi_size!=B){rc=-EUCLEAN;goto out;}
    if(standard_fast_error(mnt)||mnt->write_failed||mnt->redo_closing){rc=-EIO;goto out;}
    atomic64_inc(&mnt->slg_one_direct);
    atomic64_inc(&mnt->buffered_fill_reads);
    rc=submit_bio_wait(bio);
    if(rc)standard_fast_note_io_error(sb,rc);
    if(!rc&&(standard_fast_error(mnt)||mnt->write_failed||mnt->redo_closing))rc=-EIO;
    if(!rc&&(!slf_bound(inode,f)||folio_test_dirty(f)||folio_test_writeback(f)||folio_test_uptodate(f)))rc=-EUCLEAN;
    if(!rc){flush_dcache_folio(f);folio_mark_uptodate(f);}
out:
    if(bio){bio_uninit(bio);kfree(bio);}
    if(rc){
        atomic64_inc(&mnt->slg_one_fail);
        standard_fast_note_error(sb,rc);
        if(rc==-EUCLEAN||standard_fast_error(mnt)||mnt->write_failed){
            rntfs_latch_write_failed_locked(mnt);mapping_set_error(inode->i_mapping,rc);
        }
    }
    mutex_unlock(&mnt->write_lock);
    if(fallback){atomic64_inc(&mnt->slg_one_fallback);return rntfs_buffered_fill_locked(f,0);}
    return rc;
}
