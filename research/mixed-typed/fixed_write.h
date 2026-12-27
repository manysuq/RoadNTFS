/* SPDX-License-Identifier: GPL-2.0-only */
static ssize_t fx_write(struct kiocb *iocb,struct iov_iter *from)
{
    struct inode *inode=file_inode(iocb->ki_filp);struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;struct address_space *mapping=inode->i_mapping;
    struct rntfs_file_data *data=inode->i_private;struct typed_choice selected={},s={};
    struct typed_work *w;u8 *input;u64 epoch,at,phys=0;size_t i;ssize_t rc=-EOPNOTSUPP;
    bool consumed=false,mutating=false,invalidating=false,clean=false;
    if(inode->i_ino!=SWAP_TARGET||inode->i_generation!=SWAP_TARGET_SEQ||!data||!data->parser||
       data->resident||data->compression_unit||data->parser_charge||inode->i_nlink!=1||
       i_size_read(inode)!=SWAP_BYTES||!is_sync_kiocb(iocb)||iocb->ki_pos!=FX_OFF||
       iov_iter_count(from)!=B||(iocb->ki_flags & ~(IOCB_WRITE|IOCB_SYNC|IOCB_DSYNC)))return rc;
    w=kvzalloc(sizeof(*w),GFP_NOFS);input=kmalloc(B,GFP_NOFS);if(!w||!input){rc=-ENOMEM;goto free;}
    if(!copy_from_iter_full(input,B,from)){rc=-EFAULT;goto free;}
    consumed=true;inode_lock(inode);mutex_lock(&mnt->write_lock);
    if(mnt->write_failed||sb_rdonly(sb)||bdev_read_only(sb->s_bdev)){rc=-EIO;goto out;}
    filemap_invalidate_lock(mapping);invalidating=true;
    rc=filemap_write_and_wait(mapping);if(!rc)rc=invalidate_inode_pages2(mapping);if(rc)goto out;
    rc=fence(sb);if(rc)goto out;
    rc=select_marker(sb,w,&selected);if(rc)goto out;
    if(selected.state==GUARD||selected.state==ACTIVE||selected.state==FIX_GUARD||selected.state==FIX_ACTIVE||
       selected.attempt>=LIMIT_EPOCH){rc=-EUCLEAN;goto out;}
    rc=prepare_view(sb,w,&selected,&clean);if(rc||!clean){if(!rc)rc=-EUCLEAN;goto out;}
    epoch=current_epoch(&selected);rc=fx_plan(sb,w,epoch,&phys);if(rc)goto out;
    rc=stabilize(sb,w,&selected);if(rc)goto out;
    memset(w->desc,0,DES_BYTES);rc=rntfs_read_disk(sb,phys,FX_OLD(w),B);if(rc)goto out;
    memcpy(FX_NEW(w),input,B);
    s=(struct typed_choice){.seq=selected.seq+1,.attempt=selected.attempt+1,.old_epoch=epoch,.state=FIX_GUARD};
    fx_header(w->desc,s.seq,s.attempt,epoch,phys,typed_crc(FX_OLD(w),B),typed_crc(FX_NEW(w),B));
    s.digest=typed_crc(w->desc,DES_BYTES);at=desc_at(s.attempt);mutating=true;
    for(i=0;i<DES_PAGES;i++){rc=rntfs_write_disk_raw(sb,at+i*B,w->desc+i*B,B);if(rc)goto out;}
    rc=fence(sb);if(rc)goto out;
    rc=pair(sb,w,&s);if(rc)goto out;swap_pause(30);
    rc=guard_write(sb,w,true,false);if(rc)goto out;swap_pause(31);
    s.seq++;s.state=FIX_ACTIVE;rc=pair(sb,w,&s);if(rc)goto out;swap_pause(32);
    rc=fx_finish(sb,w,&s,true);if(rc)goto out;
    iocb->ki_pos+=B;rc=B;
    pr_info("MIXED_FIXED_COMMIT tx=%llu layout=%llu logical=%llu\n",s.attempt,epoch,FX_OFF);
out:
    if(rc<0&&(mutating||rc==-EUCLEAN||rc==-EIO)){WRITE_ONCE(mnt->write_failed,true);mapping_set_error(mapping,rc);}
    if(invalidating)filemap_invalidate_unlock(mapping);
    mutex_unlock(&mnt->write_lock);inode_unlock(inode);
free:
    if(rc<0&&consumed)iov_iter_revert(from,B);
    kvfree(w);kfree(input);return rc;
}
