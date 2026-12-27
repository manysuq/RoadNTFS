/* SPDX-License-Identifier: GPL-2.0-only */
static int typed_drain_locked(struct rntfs_sb *mnt,const char *who);
static int typed_map(struct inode *inode,u64 epoch);
static ssize_t fx_write(struct kiocb *iocb,struct iov_iter *from)
{
    struct inode *inode=file_inode(iocb->ki_filp);struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;struct address_space *mapping=inode->i_mapping;
    struct rntfs_file_data *data=inode->i_private;struct typed_choice selected={},s={};
    struct fx_range r={};struct typed_work *w=NULL;u8 *input=NULL;u64 epoch,at;
    size_t i,bytes=iov_iter_count(from);ssize_t rc=-EOPNOTSUPP;
    bool consumed=false,mutating=false,invalidating=false,locked=false,clean=false;
    if(inode->i_ino!=SWAP_TARGET||inode->i_generation!=SWAP_TARGET_SEQ||!data||!data->parser||
       data->resident||data->compression_unit||data->parser_charge||inode->i_nlink!=1||
       i_size_read(inode)!=SWAP_BYTES||!is_sync_kiocb(iocb)||iocb->ki_pos<0||
       iocb->private||iocb->ki_write_stream||
       !bytes||bytes%B||bytes>FX_MAX*B||
       (iocb->ki_flags & ~(IOCB_WRITE|IOCB_SYNC|IOCB_DSYNC)))return rc;
    r.off=iocb->ki_pos;r.n=bytes/B;if(!fx_bounds(r.off,r.n))return rc;
    if(r.off+bytes>rlimit(RLIMIT_FSIZE))return -EFBIG;
    w=kvzalloc(sizeof(*w),GFP_NOFS);input=kvmalloc(bytes,GFP_NOFS);
    if(!w||!input){rc=-ENOMEM;goto free;}
    if(!copy_from_iter_full(input,bytes,from)){rc=-EFAULT;goto free;}
    consumed=true;inode_lock(inode);
    if(READ_ONCE(mnt->write_failed)||READ_ONCE(mnt->redo_closing)||sb_rdonly(sb)||bdev_read_only(sb->s_bdev)){rc=-EIO;goto out;}
    /* Keep new user S writers out (inode_lock), but DO NOT hold write_lock
     * while waiting for existing dirty folios: their WB requires write_lock.
     * Drained folios and page invalidation precede acquiring the volume lock.
     * Block refaults from caching pre-F data until HOME is complete. */
    filemap_invalidate_lock(mapping);invalidating=true;
    /* Commit all earlier buffered S pages and report writeback errors as
     * before. F changes neither i_size nor the native runlist. Only these
     * proven 1..4 fixed DATA pages can acquire different logical bytes;
     * evicting unrelated clean pages punishes ordinary warm readers. */
    rc=filemap_write_and_wait(mapping);
    if(!rc)rc=invalidate_inode_pages2_range(mapping,r.off/B,r.off/B+r.n-1);
    if(rc)goto out;
    mutex_lock(&mnt->write_lock);locked=true;
    if(mnt->write_failed||mnt->redo_closing||!mnt->typed_ready){rc=-EIO;goto out;}
    if((mnt->typed_pin&&mnt->typed_pin!=inode)||typed_map(inode,mnt->typed_epoch)){rc=-EUCLEAN;goto out;}
    /* Buffered fsync may already have ACKed a new in-memory parser while
     * the worker has not materialized the new native MFT homes yet. */
    rc=typed_drain_locked(mnt,"before-fixed");if(rc)goto out;
    rc=fence(sb);if(rc)goto out;
    rc=select_marker(sb,w,&selected);if(rc)goto out;
    if(selected.state==GUARD||selected.state==ACTIVE||selected.state==FIX_GUARD||selected.state==FIX_ACTIVE||
       selected.attempt>=LIMIT_EPOCH){rc=-EUCLEAN;goto out;}
    rc=prepare_view(sb,w,&selected,&clean);if(rc||!clean){if(!rc)rc=-EUCLEAN;goto out;}
    epoch=current_epoch(&selected);
    if(epoch!=mnt->typed_epoch || memcmp(mnt->range_side,selected.state==CLEAN_NEW?w->next:w->prior,RMASK)){rc=-EUCLEAN;goto out;}
    rc=fx_plan(sb,w,epoch,&r);if(rc)goto out;
    if(memcmp(w->mv.target_side,mnt->range_side,RMASK)){rc=-EUCLEAN;goto out;}
    rc=stabilize(sb,w,&selected);if(rc)goto out;
    for(i=0;i<r.n;i++){
        rc=rntfs_read_disk(sb,r.phys[i],fx_old(w,i),B);if(rc)goto out;
        memcpy(fx_new(w,&r,i),input+i*B,B);
    }
    s=(struct typed_choice){.seq=selected.seq+1,.attempt=selected.attempt+1,.old_epoch=epoch,.state=FIX_GUARD};
    fx_header(w->desc,w,&r,s.seq,s.attempt,epoch);
    s.digest=typed_crc(w->desc,fx_used(&r));at=desc_at(s.attempt);mutating=true;
    for(i=0;i<1+2*r.n;i++){rc=rntfs_write_disk_raw(sb,at+i*B,w->desc+i*B,B);if(rc)goto out;}
    rc=fence(sb);if(rc)goto out;
    rc=pair(sb,w,&s);if(rc)goto out;swap_pause(30);
    rc=guard_write(sb,w,true,false);if(rc)goto out;swap_pause(31);
    s.seq++;s.state=FIX_ACTIVE;rc=pair(sb,w,&s);if(rc)goto out;swap_pause(32);
    rc=fx_finish(sb,w,&s,true);if(rc)goto out;
    iocb->ki_pos+=bytes;rc=bytes;
out:
    if(locked&&rc<0&&(mutating||rc==-EUCLEAN||rc==-EIO)){WRITE_ONCE(mnt->write_failed,true);mapping_set_error(mapping,rc);}
    if(locked)mutex_unlock(&mnt->write_lock);
    if(invalidating)filemap_invalidate_unlock(mapping);
    inode_unlock(inode);
free:
    if(rc<0&&consumed)iov_iter_revert(from,bytes);
    kvfree(w);kvfree(input);return rc;
}
