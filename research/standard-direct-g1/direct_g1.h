/* SPDX-License-Identifier: GPL-2.0-only
 * Separate opt-in synthetic fixed DATA WRITE-only O_DIRECT g1 experiment.
 * Full native proof before/after request and explicit checked fence. */
#define WDIO_PAGES 32u
struct wdio_plan;
struct wdio_slot {struct wdio_plan *plan;struct bio *bio;void *old_private;bio_end_io_t *old_end;u32 mask;unsigned int bytes;bool done;};
struct wdio_plan {struct inode *inode;struct block_device *bdev;u64 start,end;unsigned int nr;u64 physical[WDIO_PAGES];spinlock_t hook_lock;wait_queue_head_t hook_wait;struct wdio_slot slot[WDIO_PAGES];unsigned int slots,inflight,callbacks,next_page;u32 submitted,finished;bool protocol,io_error,waiting;};
struct wdio_dev_lease {struct gendisk *disk;struct address_space *mapping;bool disk_locked,inode_locked,invalidate_locked;};
static bool wdio_cache_empty(struct inode *inode)
{
    struct address_space *mapping=inode->i_mapping;
    return mapping&&mapping->host==inode&&mapping!=inode->i_sb->s_bdev->bd_mapping&&
        !READ_ONCE(mapping->nrpages)&&!mapping_mapped(mapping)&&
        !mapping_tagged(mapping,PAGECACHE_TAG_DIRTY)&&!mapping_tagged(mapping,PAGECACHE_TAG_WRITEBACK);
}
static bool wdio_identity(struct inode *inode)
{
    const struct super_block *sb=inode->i_sb;
    const struct rntfs_sb *mnt=sb->s_fs_info;
    const struct rntfs_file_data *d=inode->i_private;
    lockdep_assert_held(&mnt->write_lock);
    return standard_direct_g1&&mnt->direct_ready&&!mnt->direct_closing&&mnt->experimental_overwrite&&
        !sb_rdonly(sb)&&!bdev_read_only(sb->s_bdev)&&rdf_topology(inode->i_sb)&&
        census_mode==2&&joint_s_layout==2&&
        PAGE_SIZE==B&&sb->s_blocksize==B&&mnt->profile&&mnt->standard_work&&mnt->parser&&
        mnt->census_valid==1&&!mnt->census_disabled&&!mnt->standard_normal_fast_requested&&!mnt->standard_normal_shadow_requested&&
        !mnt->standard_session_shadow&&!mnt->typed_ready&&!mnt->typed_pin&&!mnt->typed_pending&&
        !mnt->typed_epoch&&!mnt->typed_layout&&!mnt->sc_layout&&!mnt->ss_serial&&!mnt->sc_epoch&&!mnt->sp_crc&&
        !mnt->standard_admitted&&!mnt->journal&&!mnt->redo&&!mnt->redo_async&&!mnt->redo_buffered&&!mnt->write_failed&&!mnt->redo_closing&&
        !memchr_inv(mnt->range_side,0,RMASK)&&inode->i_mode==(S_IFREG|0644)&&inode->i_nlink==1&&
        !IS_IMMUTABLE(inode)&&!IS_APPEND(inode)&&!IS_ENCRYPTED(inode)&&!IS_SWAPFILE(inode)&&!IS_SYNC(inode)&&
        inode->i_ino==mnt->profile->id[0]&&inode->i_generation==mnt->profile->seq[0]&&
        i_size_read(inode)==mnt->profile->logical[0]&&!(mnt->profile->logical[0]%B)&&
        (!mnt->direct_pin||mnt->direct_pin==inode)&&d&&d->parser&&!d->resident&&!d->compression_unit&&wdio_cache_empty(inode);
}
static int wdio_full(struct inode *inode)
{
    struct super_block *sb=inode->i_sb;struct rntfs_sb *mnt=sb->s_fs_info;
    struct standard_work *sw=mnt->standard_work;int rc;
    lockdep_assert_held(&mnt->direct_outer);lockdep_assert_held(&mnt->write_lock);
    if(!wdio_identity(inode)||typed_map(inode,0)){pr_err("DIRECT_G1_PROOF identity/map\n");return -EUCLEAN;}
    /* Keep same full live validation as original Standard admitted DATA
     * sink; never omit native census or reuse a pending fast cert. */
    rc=standard_home(sb,sw);if(rc){pr_err("DIRECT_G1_PROOF home rc=%d\n",rc);return rc;}
    rc=standard_controls(sb,sw,false);if(rc){pr_err("DIRECT_G1_PROOF controls rc=%d\n",rc);return rc;}
    rc=origin_audit(sb,&sw->work);if(rc){pr_err("DIRECT_G1_PROOF census rc=%d\n",rc);return rc;}
    if(!wdio_identity(inode)||typed_map(inode,0)){pr_err("DIRECT_G1_PROOF identity/map\n");return -EUCLEAN;}
    mnt->direct_full_checks++;return 0;
}
static int wdio_prove(struct wdio_plan *p,bool compare)
{
    struct inode *inode=p->inode;struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct rntfs_file_data *d=inode->i_private;unsigned int i,j;
    lockdep_assert_held(&mnt->write_lock);
    if(!wdio_identity(inode)||p->bdev!=inode->i_sb->s_bdev||!p->nr||p->nr>WDIO_PAGES||
       p->start%B||p->end<=p->start||p->end-p->start!=p->nr*B||p->end>i_size_read(inode))return -EUCLEAN;
    for(i=0;i<p->nr;i++){
        u64 at=p->start+(u64)i*B,actual=rphys(mnt,mnt->range_side,at/B),live=0,left=0,other=0,span=0;
        int rc=standard_session_cached_piece(mnt,d,at,&live,&left);
        if(rc!=1||!actual||actual==U64_MAX||actual%B||actual>bdev_nr_bytes(p->bdev)-B||live!=actual||left<B){pr_err("DIRECT_G1_PROOF map_c rc=%d page=%u\n",rc,i);return -EUCLEAN;}
        rc=rntfs_map_direct_span(mnt->parser,d->parser,at,B,&other,&span);
        if(rc!=1||other!=actual||span<B){pr_err("DIRECT_G1_PROOF map_rust rc=%d page=%u\n",rc,i);return -EUCLEAN;}
        for(j=0;j<i;j++)if(p->physical[j]==actual)return -EUCLEAN;
        if(compare){if(p->physical[i]!=actual)return -EUCLEAN;}else p->physical[i]=actual;
    }
    return 0;
}
static bool wdio_dev_valid(struct wdio_plan *p,struct wdio_dev_lease *l)
{
    unsigned long part=1;unsigned int i;struct super_block *sb=p->inode->i_sb;
    if(!rdf_topology(sb)||p->bdev!=sb->s_bdev||bdev_read_only(p->bdev)||!disk_live(l->disk)||
       p->bdev->bd_holder!=sb||p->bdev->bd_holders<=0||atomic_read(&p->bdev->bd_fsfreeze_count)>0||
       disk_openers(l->disk)!=1||l->disk->open_partitions||xa_find(&l->disk->part_tbl,&part,ULONG_MAX,XA_PRESENT)||
       !wdio_cache_empty(p->inode))return false;
    for(i=0;i<p->nr;i++)if(filemap_range_has_page(l->mapping,p->physical[i],p->physical[i]+B-1))return false;
    return true;
}
static void wdio_dev_drop(struct wdio_dev_lease *l)
{
    if(l->invalidate_locked)filemap_invalidate_unlock(l->mapping);
    if(l->inode_locked)inode_unlock(l->mapping->host);
    if(l->disk_locked)mutex_unlock(&l->disk->open_mutex);
}
/* Same whole-device opener + bdev inode + invalidate lock order as the
 * existing direct-to-folio transport; no fallback to cached sink. All
 * DATA physical pages must be absent in bdev and file pagecache. */
static int wdio_dev_hold(struct wdio_plan *p,struct wdio_dev_lease *l)
{
    struct super_block *sb=p->inode->i_sb;
    if(!rdf_topology(sb)||p->bdev!=sb->s_bdev)return -EOPNOTSUPP;
    l->disk=p->bdev->bd_disk;l->mapping=p->bdev->bd_mapping;
    if(!mutex_trylock(&l->disk->open_mutex))return -EBUSY;
    l->disk_locked=true;
    if(!inode_trylock(l->mapping->host))return -EBUSY;
    l->inode_locked=true;
    if(!down_write_trylock(&l->mapping->invalidate_lock))return -EBUSY;
    l->invalidate_locked=true;
    return wdio_dev_valid(p,l)?0:-EOPNOTSUPP;
}
static int wdio_next(const struct iomap_iter *iter,struct iomap *iomap,struct iomap *srcmap)
{
    const struct wdio_plan *p=iter->private;
    struct rntfs_sb *mnt=iter->inode->i_sb->s_fs_info;
    unsigned int first,last;int rc;
    if(iomap->length){rc=iomap_iter_continue(iter,iomap,srcmap,0);if(rc<=0)return rc;}
    if(!p||p->inode!=iter->inode||p->bdev!=iter->inode->i_sb->s_bdev||
       sb_rdonly(iter->inode->i_sb)||bdev_read_only(p->bdev)||iter->flags!=(IOMAP_DIRECT|IOMAP_WRITE|IOMAP_OVERWRITE_ONLY)||
       iter->pos<0||(u64)iter->pos<p->start||(u64)iter->pos>=p->end||iter->pos%B||!iter->len||iter->len%B||
       iter->len>p->end-iter->pos||READ_ONCE(mnt->write_failed))return -EUCLEAN;
    first=(iter->pos-p->start)/B;last=first+1;if(first>=p->nr)return -EUCLEAN;
    while(last<p->nr&&(u64)(last-first)*B<iter->len&&p->physical[last]==p->physical[first]+(u64)(last-first)*B)last++;
    iomap->addr=p->physical[first];iomap->offset=iter->pos;iomap->length=(last-first)*B;iomap->type=IOMAP_MAPPED;iomap->bdev=p->bdev;
    return 1;
}
static const struct iomap_ops wdio_ops={.iomap_next=wdio_next};
#include "write_hook.h"
static void wdio_fail(struct rntfs_sb *mnt,struct inode *inode,int rc)
{
    lockdep_assert_held(&mnt->write_lock);
    rntfs_latch_write_failed_locked(mnt);mapping_set_error(inode->i_mapping,rc);errseq_set(&inode->i_sb->s_wb_err,rc);mnt->direct_errors++;
    pr_err("DIRECT_G1_FAIL rc=%d pending=%u\n",rc,mnt->direct_pending);
}
static ssize_t wdio_write(struct kiocb *iocb,struct iov_iter *from)
{
    struct inode *inode=file_inode(iocb->ki_filp);struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct wdio_plan *p;struct inode *drop=NULL;struct wdio_dev_lease dev={};
    size_t count=iov_iter_count(from);loff_t at=iocb->ki_pos;ssize_t rc;unsigned int noio;
    if(!standard_direct_g1||!is_sync_kiocb(iocb)||!user_backed_iter(from)||iov_iter_rw(from)!=WRITE||
       !(iocb->ki_flags&IOCB_DIRECT)||(iocb->ki_flags&~(IOCB_WRITE|IOCB_DIRECT))||iocb_is_dsync(iocb)||
       iocb->private||iocb->ki_write_stream||!(iocb->ki_filp->f_mode&FMODE_WRITE))return -EOPNOTSUPP;
    if(at<0||at%B||count%B||count>WDIO_PAGES*B||(iov_iter_alignment(from)&(B-1)))return -EINVAL;
    if(!count)return 0;
    p=kzalloc(sizeof(*p),GFP_NOFS);if(!p)return -ENOMEM;
    spin_lock_init(&p->hook_lock);init_waitqueue_head(&p->hook_wait);
    inode_lock(inode);mutex_lock(&mnt->direct_outer);
    rc=generic_write_checks(iocb,from);
    if(rc<0||rc!=count||iocb->ki_pos!=at||iov_iter_count(from)!=count){if(rc>=0)rc=-EINVAL;goto outer;}
    mutex_lock(&mnt->write_lock);
    if(mnt->write_failed){rc=-EIO;goto out;}
    if(mnt->direct_pending){rc=-EBUSY;goto out;}
    if(!mnt->profile||inode->i_ino!=mnt->profile->id[0]||at>=i_size_read(inode)||count>i_size_read(inode)-at){rc=-EOPNOTSUPP;goto out;}
    if(!wdio_identity(inode)||mnt->direct_pin){rc=-EUCLEAN;goto fail;}
    rc=wdio_full(inode);if(rc)goto fail;
    p->inode=inode;p->bdev=inode->i_sb->s_bdev;p->start=at;p->end=at+count;p->nr=count/B;
    rc=wdio_prove(p,false);if(rc)goto fail;
    mnt->direct_pin=igrab(inode);if(!mnt->direct_pin){rc=-ESTALE;goto fail;}
    rc=wdio_dev_hold(p,&dev);if(rc){pr_err("DIRECT_G1_PROOF dev rc=%d\n",rc);wdio_dev_drop(&dev);goto fail;}
    mnt->direct_cache_pre++;
    /* No filesystem mutex over GUP or actual I/O. The same whole-device
     * topology/reader exclusion locks as qualified direct-folio sink hold
     * across actual I/O. NOIO reclaim restriction avoids recursion into
     * filesystem/device allocation. No target mappings/user raw alias. */
    mutex_unlock(&mnt->write_lock);
    noio=memalloc_noio_save();
    rc=iomap_dio_rw(iocb,from,&wdio_ops,&wdio_hook_ops,IOMAP_DIO_FORCE_WAIT|IOMAP_DIO_FSBLOCK_ALIGNED|IOMAP_DIO_OVERWRITE_ONLY,p,0);
    memalloc_noio_restore(noio);
    if(rc<0)pr_err("DIRECT_G1_CORE rc=%zd slots=%u\n",rc,p->slots);
    rc=wdio_hook_finish(p,rc);
    if(!wdio_dev_valid(p,&dev))rc=-EUCLEAN;else mnt->direct_cache_post++;
    wdio_dev_drop(&dev); /* release before native metadata postproof */
    mutex_lock(&mnt->write_lock);
    if(wdio_full(inode)||wdio_prove(p,true))rc=-EUCLEAN;
    if(rc==-ENOTBLK)rc=-EOPNOTSUPP;
    if(rc>=0&&(rc!=count||iocb->ki_pos!=p->end))rc=-EIO;
    if(rc<0)goto fail;
    if(mnt->direct_seq==U64_MAX){rc=-EUCLEAN;goto fail;}
    mnt->direct_pending=true;mnt->direct_seq++;mnt->direct_start=p->start;mnt->direct_end=p->end;mnt->direct_nr=p->nr;
    memcpy(mnt->direct_phys,p->physical,p->nr*sizeof(u64));mnt->direct_completed++;mnt->direct_bytes+=count;
    /* Successful ordinary request acceptance only. Device durability
     * acknowledged by the separate explicit checked fsync fence. */
    goto out;
fail:
    wdio_fail(mnt,inode,rc);drop=mnt->direct_pin;mnt->direct_pin=NULL;
out:
    mutex_unlock(&mnt->write_lock);if(drop)iput(drop);
outer:
    mutex_unlock(&mnt->direct_outer);inode_unlock(inode);kfree(p);return rc;
}
static int wdio_fence_locked(struct rntfs_sb *mnt,struct inode **drop,bool explicit)
{
    struct inode *inode=mnt->direct_pin;struct wdio_plan *p;struct wdio_dev_lease dev={};int rc;unsigned int noio;
    lockdep_assert_held(&mnt->direct_outer);lockdep_assert_held(&mnt->write_lock);
    if(mnt->write_failed)return -EIO;
    if(!mnt->direct_pending){if(mnt->direct_pin||mnt->direct_durable!=mnt->direct_seq){rntfs_latch_write_failed_locked(mnt);return -EUCLEAN;}return 0;}
    if(!inode||!mnt->direct_ready||mnt->direct_nr==0||mnt->direct_nr>WDIO_PAGES||mnt->direct_seq==0||mnt->direct_durable!=mnt->direct_seq-1){rntfs_latch_write_failed_locked(mnt);return -EUCLEAN;}
    p=kzalloc(sizeof(*p),GFP_NOFS);if(!p){rc=-ENOMEM;goto fail_nop;}
    p->inode=inode;p->bdev=inode->i_sb->s_bdev;p->start=mnt->direct_start;p->end=mnt->direct_end;p->nr=mnt->direct_nr;memcpy(p->physical,mnt->direct_phys,p->nr*sizeof(u64));
    rc=wdio_full(inode);if(rc)goto fail;
    rc=wdio_prove(p,true);if(rc)goto fail;
    rc=wdio_dev_hold(p,&dev);if(rc){pr_err("DIRECT_G1_PROOF dev rc=%d\n",rc);wdio_dev_drop(&dev);goto fail;}
    mnt->direct_flush_attempts++;noio=memalloc_noio_save();rc=blkdev_issue_flush(p->bdev);memalloc_noio_restore(noio);
    if(!wdio_dev_valid(p,&dev))rc=-EUCLEAN;
    wdio_dev_drop(&dev);
    if(rc)goto fail;
    rc=wdio_full(inode);if(rc)goto fail;
    rc=wdio_prove(p,true);if(rc)goto fail;
    mnt->direct_fences++;if(explicit)mnt->direct_acks++;else mnt->direct_implicit++;
    mnt->direct_durable=mnt->direct_seq;mnt->direct_pending=false;*drop=inode;mnt->direct_pin=NULL;kfree(p);return 0;
fail:
    kfree(p);
fail_nop:
    wdio_fail(mnt,inode,rc);return rc;
}
static int wdio_fsync(struct file *file,loff_t start,loff_t end,int datasync)
{
    struct inode *inode=file_inode(file);struct rntfs_sb *mnt=inode->i_sb->s_fs_info;struct inode *drop=NULL;int rc;
    if(!mnt->profile||inode->i_ino!=mnt->profile->id[0]||!(file->f_mode&FMODE_WRITE))return -EOPNOTSUPP;
    mutex_lock(&mnt->direct_outer);mutex_lock(&mnt->write_lock);
    if(mnt->direct_pin&&mnt->direct_pin!=inode){rc=-EUCLEAN;wdio_fail(mnt,inode,rc);}else rc=wdio_fence_locked(mnt,&drop,true);
    mutex_unlock(&mnt->write_lock);if(drop)iput(drop);mutex_unlock(&mnt->direct_outer);return rc;
}
static int wdio_sync_fs(struct super_block *sb,int wait)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct inode *drop=NULL;int rc=0;
    if(!mnt||!mnt->direct_ready)return mnt&&(mnt->write_failed||mnt->direct_pending)?-EIO:0;
    if(!wait)return READ_ONCE(mnt->write_failed)?-EIO:0;
    mutex_lock(&mnt->direct_outer);mutex_lock(&mnt->write_lock);rc=wdio_fence_locked(mnt,&drop,false);
    mutex_unlock(&mnt->write_lock);if(drop)iput(drop);mutex_unlock(&mnt->direct_outer);return rc;
}
static void wdio_shutdown(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct inode *drop=NULL,*pin;int rc;
    if(!mnt||!mnt->direct_ready)return;
    mutex_lock(&mnt->direct_outer);mutex_lock(&mnt->write_lock);rc=wdio_fence_locked(mnt,&drop,false);
    mnt->direct_closing=true;mnt->direct_ready=false;pin=mnt->direct_pin;mnt->direct_pin=NULL;
    if(rc)pr_err("DIRECT_G1_TERMINAL_CLOSE rc=%d pending=%u\n",rc,mnt->direct_pending);
    mutex_unlock(&mnt->write_lock);if(drop)iput(drop);if(pin)iput(pin);mutex_unlock(&mnt->direct_outer);
}
static int wdio_fadvise(struct file *file,loff_t off,loff_t len,int advice){return -EOPNOTSUPP;}
