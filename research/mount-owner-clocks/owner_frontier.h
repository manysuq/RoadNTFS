/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Native (ino,seq) was already checked against its real mapping.  The
 * caller owns both inode lifetimes, captured DATA and mount write_lock.
 * Remember only successfully selected ranks, never an ungated live clock.
 * An evicted inode cannot carry an older writeback into a new incarnation:
 * pages/writeback pin its address_space and clean teardown drains the bank.
 * A remounted inode without dirty pages therefore needs no on-disk rank:
 * its next accepted write begins a new local ordering domain.
 */
static int rntfs_submit_clocks(struct rntfs_sb *mnt, struct inode *a, struct inode *b,
                               struct rntfs_epoch_member *m, size_t n)
{
    struct inode *in[2]={a,b}; struct si_stamp top[2]={};
    struct rntfs_file_data *f[2]={}; bool seen[2]={};
    struct super_block *sb; size_t k,i,nf=b?2:1; int rc;
    lockdep_assert_held(&mnt->write_lock);
    if (!a || !m || !n || n>RNTFS_ARENA_WB_MEMBERS || (b&&a==b))
        return -EINVAL;
    sb=a->i_sb;
    for(k=0;k<nf;k++){
        if(in[k]->i_sb!=sb || sb->s_fs_info!=mnt || !in[k]->i_generation ||
           in[k]->i_generation>U16_MAX || !S_ISREG(in[k]->i_mode))return -EUCLEAN;
        f[k]=in[k]->i_private;if(!f[k]||!f[k]->parser||!f[k]->write_verified)return -EUCLEAN;
        top[k]=f[k]->si_done;
    }
    for(i=0;i<n;i++){
        struct si_stamp s={.rank=m[i].si_rank,.ticks=m[i].si_ticks};
        for(k=0;k<nf;k++)if(in[k]->i_ino==m[i].owner)break;
        if(k==nf || m[i].sequence!=in[k]->i_generation || m[i].file_state!=f[k]->parser ||
           !s.rank || (top[k].rank==s.rank && top[k].ticks!=s.ticks))return -EUCLEAN;
        seen[k]=true;
        if(s.rank>top[k].rank)top[k]=s;
    }
    for(k=0;k<nf;k++)if(!seen[k]||!top[k].rank)return -EUCLEAN;
    for(i=0;i<n;i++){
        k=b&&b->i_ino==m[i].owner?1:0;
        m[i].si_rank=top[k].rank;m[i].si_ticks=top[k].ticks;
    }
    rc=rntfs_arena_append_vector(sb,mnt->parser,mnt->redo,m,n,sizeof(*m),
                                 mnt->redo_scratch,mnt->redo_cache);
    if(rc)return rc;
    for(k=0;k<nf;k++)f[k]->si_done=top[k];
    return 0;
}
