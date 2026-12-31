/* SPDX-License-Identifier: GPL-2.0-only
 * Separate physically read-only cohort experiment. The immutable mapped
 * target is proved by the existing independent cohort and two map views.
 * No write authority, no buffered fallback and no additional BIO callback.
 */
#define RDIO_PAGES 32u
static bool ro_iomap;
module_param(ro_iomap,bool,0400);
struct rdio_plan {
    struct inode *inode;
    struct block_device *bdev;
    u64 start,end;
    unsigned int nr;
    u64 physical[RDIO_PAGES];
};
static bool rdio_identity(struct inode *inode)
{
    const struct super_block *sb=inode->i_sb;
    const struct rntfs_sb *mnt=sb->s_fs_info;
    const struct rntfs_file_data *d=inode->i_private;
    lockdep_assert_held(&mnt->write_lock);
    return ro_iomap && sb_rdonly(sb) && bdev_read_only(sb->s_bdev) &&
        PAGE_SIZE==B && sb->s_blocksize==B && bdev_logical_block_size(sb->s_bdev)==512 &&
        bdev_physical_block_size(sb->s_bdev)==B && bdev_nr_bytes(sb->s_bdev)==SWAP_VOLUME &&
        mnt->profile && mnt->standard_work && mnt->parser && mnt->census_valid==1 && !mnt->census_disabled &&
        !mnt->experimental_overwrite && !mnt->typed_ready && !mnt->typed_pin && !mnt->typed_pending &&
        !mnt->typed_epoch && !mnt->typed_layout && !mnt->sc_layout && !mnt->ss_serial && !mnt->sc_epoch && !mnt->sp_crc &&
        !mnt->journal && !mnt->redo && !mnt->redo_async && !mnt->redo_buffered && !mnt->write_failed && !mnt->redo_closing &&
        !memchr_inv(mnt->range_side,0,RMASK) && S_ISREG(inode->i_mode) && inode->i_nlink &&
        inode->i_ino==mnt->profile->id[0] && inode->i_generation==mnt->profile->seq[0] &&
        i_size_read(inode)==mnt->profile->logical[0] && !(mnt->profile->logical[0]%B) &&
        d && d->parser && !d->resident && !d->compression_unit;
}
static int rdio_prove(struct rdio_plan *p,bool compare)
{
    struct inode *inode=p->inode;
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct rntfs_file_data *d=inode->i_private;
    unsigned int i;
    lockdep_assert_held(&mnt->write_lock);
    if(!rdio_identity(inode) || p->bdev!=inode->i_sb->s_bdev || !p->nr ||
       p->nr>RDIO_PAGES || p->start%B || p->end<=p->start || p->end-p->start!=p->nr*B ||
       p->end>i_size_read(inode))return -EUCLEAN;
    for(i=0;i<p->nr;i++){
        u64 at=p->start+(u64)i*B,actual=rphys(mnt,mnt->range_side,at/B),other=0,span=0;
        int rc=rntfs_map_direct_span(mnt->parser,d->parser,at,B,&other,&span);
        if(rc!=1||!actual||actual==U64_MAX||actual%B||actual>bdev_nr_bytes(p->bdev)-B||other!=actual||span<B)
            return -EUCLEAN;
        if(compare){if(p->physical[i]!=actual)return -EUCLEAN;}else p->physical[i]=actual;
    }
    return 0;
}
static int rdio_next(const struct iomap_iter *iter,struct iomap *iomap,struct iomap *srcmap)
{
    const struct rdio_plan *p=iter->private;
    struct rntfs_sb *mnt=iter->inode->i_sb->s_fs_info;
    unsigned int first,last;
    int rc;
    /* The initial iterator has no previous mapping to finish. Calling
     * the continuation helper on an empty map stops before any progress. */
    if(iomap->length){rc=iomap_iter_continue(iter,iomap,srcmap,0);if(rc<=0)return rc;}
    if(!p||p->inode!=iter->inode||p->bdev!=iter->inode->i_sb->s_bdev||
       !sb_rdonly(iter->inode->i_sb)||!bdev_read_only(p->bdev)||iter->flags!=IOMAP_DIRECT||
       iter->pos<0||(u64)iter->pos<p->start||(u64)iter->pos>=p->end||
       iter->pos%B||!iter->len||iter->len%B||iter->len>p->end-iter->pos||
       READ_ONCE(mnt->write_failed))return -EUCLEAN;
    first=(iter->pos-p->start)/B;last=first+1;
    if(first>=p->nr)return -EUCLEAN;
    while(last<p->nr && (u64)(last-first)*B<iter->len &&
          p->physical[last]==p->physical[first]+(u64)(last-first)*B)last++;
    iomap->addr=p->physical[first];iomap->offset=iter->pos;
    iomap->length=(last-first)*B;iomap->type=IOMAP_MAPPED;iomap->bdev=p->bdev;
    atomic64_inc(&mnt->rdio_maps);
    return 1;
}
static const struct iomap_ops rdio_ops={.iomap_next=rdio_next};
static ssize_t rdio_read(struct kiocb *iocb,struct iov_iter *to)
{
    struct inode *inode=file_inode(iocb->ki_filp);
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct rdio_plan *p=NULL;
    size_t count=iov_iter_count(to);
    loff_t at=iocb->ki_pos;
    ssize_t rc;
    atomic64_inc(&mnt->rdio_calls);
    if(!ro_iomap || !is_sync_kiocb(iocb) || !user_backed_iter(to) || iov_iter_rw(to)!=READ ||
       (iocb->ki_filp->f_mode&FMODE_WRITE) || (iocb->ki_flags&(IOCB_NOWAIT|IOCB_HIPRI|IOCB_WRITE))){rc=-EOPNOTSUPP;goto refused;}
    if(at<0 || at%B || count%B || count>RDIO_PAGES*B || (iov_iter_alignment(to)&(B-1))){rc=-EINVAL;goto refused;}
    if(!count)return 0;
    p=kzalloc(sizeof(*p),GFP_NOFS);if(!p){rc=-ENOMEM;goto refused;}
    inode_lock_shared(inode);
    mutex_lock(&mnt->write_lock);
    if(!rdio_identity(inode)){rc=mnt->write_failed?-EIO:-EOPNOTSUPP;goto pre_fail;}
    if(at>=i_size_read(inode)){rc=0;goto pre_fail;}
    /* Do not silently shorten requests across EOF or uninitialized ranges. */
    if(count>i_size_read(inode)-at){rc=-EINVAL;goto pre_fail;}
    p->inode=inode;p->bdev=inode->i_sb->s_bdev;p->start=at;p->end=at+count;p->nr=count/B;
    rc=rdio_prove(p,false);if(rc)goto pre_fail;
    atomic64_add(p->nr,&mnt->rdio_pages);
    mutex_unlock(&mnt->write_lock);
    /* VFS file/inode lifetime and shared inode lock keep the plan bound.
     * Physical RO backend and disabled writer keep native maps immutable.
     * No mount mutex across GUP, iomap or actual I/O. Force synchronous
     * completion; the plan and all pages remain owned until return. */
    rc=iomap_dio_rw(iocb,to,&rdio_ops,NULL,IOMAP_DIO_FORCE_WAIT|IOMAP_DIO_FSBLOCK_ALIGNED,p,0);
    mutex_lock(&mnt->write_lock);
    if(rdio_prove(p,true))rc=-EUCLEAN;
    if(rc==-ENOTBLK)rc=-EOPNOTSUPP;
    if(rc>=0 && (rc!=count || iocb->ki_pos!=p->end))rc=-EIO;
    if(rc<0){atomic64_inc(&mnt->rdio_errors);if(rc==-EUCLEAN||rc==-EIO)rntfs_latch_write_failed_locked(mnt);}
    else{atomic64_inc(&mnt->rdio_completed);atomic64_add(rc,&mnt->rdio_bytes);}
    mutex_unlock(&mnt->write_lock);
    inode_unlock_shared(inode);kfree(p);return rc;
pre_fail:
    if(rc==-EUCLEAN)rntfs_latch_write_failed_locked(mnt);
    mutex_unlock(&mnt->write_lock);inode_unlock_shared(inode);kfree(p);
    if(!rc)return 0;
refused:
    atomic64_inc(&mnt->rdio_declined);return rc;
}
