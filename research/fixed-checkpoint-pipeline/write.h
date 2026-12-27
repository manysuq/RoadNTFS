/* SPDX-License-Identifier: GPL-2.0-only */
static ssize_t p2_write(struct kiocb *io,struct iov_iter *from)
{
    struct inode *inode=file_inode(io->ki_filp);struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;struct address_space *mapping=inode->i_mapping;
    struct rntfs_file_data *data=inode->i_private;struct typed_work *old=NULL,*w=NULL;
    struct p2_hold *next=NULL,*prev=NULL;struct p2_mark selected={},x={},new={};
    struct fx_range rr={},prior={};u8 *input=NULL;size_t bytes=iov_iter_count(from);
    u64 at,start,end;u32 i;ssize_t rc=-EOPNOTSUPP;bool consumed=false,il=false,ml=false,mutating=false,clean=false;
    if(inode->i_ino!=SWAP_TARGET||inode->i_generation!=SWAP_TARGET_SEQ||!data||!data->parser||
       data->resident||data->compression_unit||data->parser_charge||inode->i_nlink!=1||
       i_size_read(inode)!=SWAP_BYTES||!is_sync_kiocb(io)||io->ki_pos<0||io->private||io->ki_write_stream||
       !bytes||(io->ki_flags&~(IOCB_WRITE|IOCB_SYNC|IOCB_DSYNC)))return rc;
    start=(u64)io->ki_pos;if(start>=SWAP_BYTES||bytes>SWAP_BYTES-start)return rc;
    end=start+bytes;rr.off=round_down(start,(u64)B);
    if(end-rr.off>FX_MAX*B)return rc;
    rr.n=DIV_ROUND_UP(end-rr.off,B);if(!fx_bounds(rr.off,rr.n))return rc;
    if(end>rlimit(RLIMIT_FSIZE))return -EFBIG;
    old=kvzalloc(sizeof(*old),GFP_NOFS);w=kvzalloc(sizeof(*w),GFP_NOFS);
    next=kzalloc(sizeof(*next),GFP_NOFS);input=kvmalloc(bytes,GFP_NOFS);
    if(!w||!old||!next||!input){rc=-ENOMEM;goto free;}
    if(!copy_from_iter_full(input,bytes,from)){rc=-EFAULT;goto free;}consumed=true;
    inode_lock(inode);filemap_invalidate_lock(mapping);il=true;
    rc=file_write_and_wait_range(io->ki_filp,0,LLONG_MAX);if(rc)goto out;
    rc=invalidate_inode_pages2_range(mapping,rr.off/B,rr.off/B+rr.n-1);if(rc)goto out;
    mutex_lock(&mnt->write_lock);ml=true;
    if(mnt->write_failed||mnt->redo_closing||!mnt->typed_ready||sb_rdonly(sb)||bdev_read_only(sb->s_bdev)){rc=-EIO;goto out;}
    if(typed_map(inode,0)){rc=-EUCLEAN;goto out;}
    if(!mnt->typed_pin){mnt->typed_pin=igrab(inode);if(!mnt->typed_pin){rc=-ESTALE;goto out;}}
    if(mnt->typed_pin!=inode){rc=-EUCLEAN;goto out;}
    rc=p2_select(sb,w,&selected);if(rc)goto out;prev=mnt->p2_pending;
    if(!p2_eq(&selected,&mnt->p2_mark)||((selected.state==P2_ACTIVE)!=!!prev)||
       (prev&&!p2_eq(&selected,&prev->m))){rc=-EUCLEAN;goto out;}
    if(selected.tx>=LIMIT_EPOCH||selected.seq+3>3ULL*LIMIT_EPOCH){rc=-ENOSPC;goto out;}
    rc=p2_profile(sb,w);if(rc)goto out;rc=fx_plan(sb,w,0,&rr);if(rc)goto out;
    if(memchr_inv(w->mv.target_side,0,RMASK)){rc=-EUCLEAN;goto out;}
    rc=guard_check(sb,w,prev!=NULL,prev==NULL,&clean);if(rc)goto out;
    if(prev){
        rc=p2_load(sb,old,&selected,&prior);if(rc)goto out;
        if(prior.off!=prev->r.off||prior.n!=prev->r.n||memcmp(old->desc,prev->w->desc,fx_used(&prior))){rc=-EUCLEAN;goto out;}
    }
    for(i=0;i<rr.n;i++){
        u64 pos=rr.off+(u64)i*B;
        if(prev&&pos>=prior.off&&pos<prior.off+(u64)prior.n*B)
            memcpy(fx_old(w,i),fx_new(old,&prior,(pos-prior.off)/B),B);
        else{rc=rntfs_read_disk(sb,rr.phys[i],fx_old(w,i),B);if(rc)goto out;}
        /* Preserve the rest of each physical page from the current logical
         * AFTER-image (possibly pending WAL), not from out-of-date native HOME. */
        {u64 lo=max(start,pos),hi=min(end,pos+B);u8 *dst=fx_new(w,&rr,i);
         if(lo>=hi){rc=-EUCLEAN;goto out;}
         memcpy(dst,fx_old(w,i),B);memcpy(dst+(lo-pos),input+(lo-start),hi-lo);}
    }
    mutating=true;
    if(!prev){
        if(!clean||!(selected.state==P2_INIT||selected.state==P2_CLOSED)){rc=-EUCLEAN;goto out;}
        x=(struct p2_mark){.state=P2_OPEN,.seq=selected.seq+1,.tx=selected.tx};
        rc=p2_publish(sb,w,&selected,&x);if(rc)goto out;selected=x;mnt->p2_mark=x;
        rc=guard_write(sb,w,true,false);if(rc)goto out;
    }
    new=(struct p2_mark){.state=P2_ACTIVE,.seq=selected.seq+1,.tx=selected.tx+1};
    p2_body_header(w->desc,w,&rr,&new);new.digest=typed_crc(w->desc,fx_used(&rr));at=desc_at(new.tx);
    /* Native HOME of the PREVIOUS, already acknowledged bytes. Overlap was
     * sampled above from that logical record, never stale native bytes. */
    if(prev){rc=p2_home(sb,old,&prior,false);if(rc)goto out;}
    for(i=0;i<1+2*rr.n;i++){rc=rntfs_write_disk_raw(sb,at+(u64)i*B,w->desc+(size_t)i*B,B);if(rc)goto out;}
    rc=fence(sb);if(rc)goto out;
    if(prev){rc=p2_home(sb,old,&prior,true);if(rc)goto out;}
    for(i=0;i<1+2*rr.n;i++){
        rc=rntfs_read_disk(sb,at+(u64)i*B,w->a,B);if(rc)goto out;
        if(memcmp(w->a,w->desc+(size_t)i*B,B)){rc=-EUCLEAN;goto out;}
    }
    rc=p2_publish(sb,w,&selected,&new);if(rc)goto out;
    next->w=w;w=NULL;next->m=new;next->r=rr;mnt->p2_pending=next;next=NULL;
    mnt->p2_mark=new;p2_drop(prev);io->ki_pos+=bytes;rc=bytes;
    pr_info("P2_ACK tx=%llu first=%llu pages=%u previous_home=%llu\n",new.tx,rr.off/B,rr.n,selected.state==P2_ACTIVE?selected.tx:0);
out:
    if(ml&&rc<0&&(mutating||rc==-EUCLEAN||rc==-EIO)){WRITE_ONCE(mnt->write_failed,true);mapping_set_error(mapping,rc);}
    if(ml)mutex_unlock(&mnt->write_lock);
    if(il)filemap_invalidate_unlock(mapping);
    inode_unlock(inode);
free:
    if(rc<0&&consumed)iov_iter_revert(from,bytes);
    kvfree(old);kvfree(w);kvfree(input);p2_drop(next);return rc;
}
