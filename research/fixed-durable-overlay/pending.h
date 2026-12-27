/* SPDX-License-Identifier: GPL-2.0-only
 * One typed FIX_ACTIVE may be stable but not HOME. The complete checked NEW
 * bytes must be visible to *every* data path until an exact native HOME.
 * VFS fixture rejects mmap/direct/splice; the buffered fill is the common
 * read and partial-write RMW path. No general multi-inode claim.
 */
static unsigned int typed_delay_ms;
struct fp_pending {
    struct typed_work *published,*fresh;
    struct typed_choice s;
    struct fx_range r;
    u64 reads;
};
static void fp_drop(struct fp_pending *p)
{
    if(p){kvfree(p->published);kvfree(p->fresh);kfree(p);}
}
static int fp_read_locked(struct inode *inode,loff_t pos,size_t n,u8 *out)
{
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;struct fp_pending *p=mnt->fx_pending;
    u64 delta;u32 i;
    lockdep_assert_held(&mnt->write_lock);
    if(!p||inode->i_ino!=SWAP_TARGET)return 0;
    if(inode!=mnt->typed_pin||inode->i_generation!=SWAP_TARGET_SEQ||p->s.state!=FIX_ACTIVE||
       p->s.old_epoch!=mnt->typed_epoch||n!=B||pos<0||!IS_ALIGNED(pos,B))return -EUCLEAN;
    if((u64)pos<p->r.off)return 0;
    delta=(u64)pos-p->r.off;if(delta>=(u64)p->r.n*B)return 0;i=delta/B;
    memcpy(out,fx_new(p->published,&p->r,i),B);p->reads++;
    if(p->reads==1)pr_info("FP_OVERLAY seq=%llu vcn=%llu\n",p->s.seq,(u64)pos/B);
    return B;
}
static int fp_drain(struct rntfs_sb *mnt,const char *who)
{
    struct fp_pending *p=mnt->fx_pending;struct typed_choice seen={};struct inode *inode=mnt->typed_pin;
    struct super_block *sb;bool clean=false;int rc;
    lockdep_assert_held(&mnt->write_lock);
    if(!p)return 0;
    if(mnt->write_failed||mnt->typed_pending||!inode||p->s.state!=FIX_ACTIVE||
       inode->i_ino!=SWAP_TARGET||inode->i_generation!=SWAP_TARGET_SEQ||
       mnt->typed_epoch!=p->s.old_epoch)return -EIO;
    sb=inode->i_sb;
    rc=select_marker(sb,p->fresh,&seen);if(rc)return rc;
    if(!same_choice(&seen,&p->s))return -EUCLEAN;
    rc=fx_prepare(sb,p->fresh,&seen,&clean);if(rc)return rc;
    if(clean||memcmp(p->fresh->desc,p->published->desc,fx_used(&p->r)))return -EUCLEAN;
    rc=fx_finish(sb,p->fresh,&seen,true);if(rc)return rc;
    pr_info("FP_DRAIN actor=%s seq=%llu reads=%llu\n",who,p->s.seq,p->reads);
    mnt->fx_pending=NULL;fp_drop(p);return 0;
}
