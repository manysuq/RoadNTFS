/* SPDX-License-Identifier: GPL-2.0-only
 * One synthetic regular inode. Serialized advisory routing of small O_DSYNC
 * writes. The selected downstream protocol remains its own disk authority.
 */
static ssize_t unified_admit(struct kiocb *io,struct iov_iter *from)
{
    struct inode *inode=file_inode(io->ki_filp);
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;struct typed_work *w=NULL;
    size_t count=iov_iter_count(from),i,first,slots;bool fixed=false;
    ssize_t rc=-EOPNOTSUPP;
    mutex_lock(&mnt->unified_admission);
    if(!(io->ki_flags&IOCB_DSYNC)||inode->i_ino!=SWAP_TARGET||!is_sync_kiocb(io)||
       io->ki_pos<0||!count||count>FX_MAX*B||count%B||
       !fx_bounds(io->ki_pos,count/B))goto buffered;
    w=kvzalloc(sizeof(*w),GFP_NOFS);if(!w){rc=-ENOMEM;goto done;}
    /* Every user write in auto mode goes through unified_admission; writeback
     * does not. Drain deferred dirty data first and account file-specific
     * writeback errors; never turn a prior failed write into a fixed success. */
    inode_lock(inode);
    rc=file_write_and_wait_range(io->ki_filp,0,LLONG_MAX);
    if(rc){inode_unlock(inode);goto done;}
    mutex_lock(&mnt->write_lock);
    if(mnt->write_failed||mnt->redo_closing||!mnt->typed_ready){rc=-EIO;goto decided;}
    rc=typed_map(inode,mnt->typed_epoch);if(rc)goto decided;
    /* Check full baseline-native templates for both current FILE records.
     * Only a *candidate* that doesn't fit is an alternate-family reason. */
    memcpy(w->prior,mnt->range_side,RMASK);memcpy(w->next,w->prior,RMASK);
    rc=expected(mnt,w,mnt->typed_epoch);if(rc)goto decided;
    first=(u64)io->ki_pos/B;slots=count/B;
    for(i=first;i<first+slots;i++)w->next[i/8]^=1u<<(i%8);
    rc=expected(mnt,w,mnt->typed_epoch);
    if(rc==-EOPNOTSUPP){fixed=true;rc=0;}
    if(!rc)pr_info("UNIFIED_ADMIT family=%c epoch=%llu first=%zu pages=%zu\n",
                   fixed?'F':'S',mnt->typed_epoch,first,slots);
decided:
    mutex_unlock(&mnt->write_lock);inode_unlock(inode);
    if(rc)goto done;
    if(fixed){rc=fx_write(io,from);goto done;}
buffered:
    rc=typed_buffered_write_iter(io,from);
done:
    kvfree(w);mutex_unlock(&mnt->unified_admission);return rc;
}
