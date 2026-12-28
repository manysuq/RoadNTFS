/* SPDX-License-Identifier: GPL-2.0-only
 * Fixed preallocated two-owner file, positive functional research only.
 * C's replicated cursor follows a fenced native MFT HOME; a newer D keeps
 * the complete origin mask of the last cursor until a new cursor commits.
 */
#define SUPER_DEPTH 32u
static int super_checkpoint_group(struct rntfs_sb *mnt,struct typed_work *w)
{
 const struct en_state *enp=mnt->profile;

    return rntfs_range_expected(mnt->parser,&mnt->fragment,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
           mnt->sc_epoch,mnt->sc_layout,swap_group_at,SWAP_GROUPS,swap_initial_groups,mnt->sc_mask,w->sc_home,w->raw_plan,w->range_runs,ARRAY_SIZE(w->range_runs));
}
static int super_gain(struct super_block *sb,struct typed_work *w)
{
    struct rntfs_sb *m=sb->s_fs_info;struct ss_rec *c;int rc;
    if(m->sc_epoch>=m->typed_epoch||m->sc_serial>=LIMIT_EPOCH)return -EUCLEAN;
    c=kvzalloc(sizeof(*c),GFP_NOFS);if(!c)return -ENOMEM;
    c->serial=m->sc_serial+1;c->gen=m->typed_epoch;c->layout=m->typed_layout;c->sum=m->ss_tag;
    memcpy(c->next,m->range_side,RMASK);
    rc=ss_publish(sb,w,2,c);
    if(!rc){
        m->sc_serial=c->serial;m->sc_epoch=c->gen;m->sc_layout=c->layout;m->sc_tag=c->sum;
        memcpy(m->sc_mask,c->next,RMASK);
        pr_info("SUPER_HOME epoch=%llu cursor=%llu\n",c->gen,c->serial);
    }
    kvfree(c);return rc;
}
static int super_restore_vector(struct super_block *sb,struct typed_work *w,const struct ss_rec *d)
{
    struct rntfs_sb *m=sb->s_fs_info;size_t i;int rc;
    if(m->sp_crc)return -EUCLEAN;
    m->sp_crc=kvcalloc((m->profile->tp),sizeof(*m->sp_crc),GFP_NOFS);if(!m->sp_crc)return -ENOMEM;
    /*
     * All selected pages are mandatory, not a heuristic warmup. Queue exact
     * contiguous physical spans under a plug, then consume through the same
     * coherent sb_bread path as the original per-page verifier. Never cross
     * an ownership boundary, accept an unchecked page, or change the digest.
     * Bounded windows also avoid allocating a large contiguous buffer.
     */
    for(i=0;i<(m->profile->tp);){
        size_t end=min_t(size_t,(m->profile->tp),i+RNTFS_BATCH/B),j=i;
        struct blk_plug plug;
        blk_start_plug(&plug);
        while(j<end){
            size_t k=j+1;u64 start=rphys(m,d->next,j);
            while(k<end&&rphys(m,d->next,k)==start+(k-j)*B)k++;
            rntfs_readahead_disk(sb,start,(k-j)*B);
            j=k;
        }
        blk_finish_plug(&plug);
        for(;i<end;i++){
            rc=rntfs_read_disk(sb,rphys(m,d->next,i),w->a,B);if(rc)return rc;
            m->sp_crc[i]=cpu_to_le32(typed_crc(w->a,B));
        }
    }
    if(d->gen&&typed_crc((u8 *)m->sp_crc,(m->profile->tp)*sizeof(*m->sp_crc))!=d->whole)return -EUCLEAN;
    return 0;
}
static int super_cursor_view(struct rntfs_sb *m,const struct ss_rec *d,const struct ss_rec *c,u32 dtag)
{
    if(c->gen>d->gen||d->gen-c->gen>SUPER_DEPTH)return -EUCLEAN;
    if(c->gen==d->gen){
        if(c->layout!=d->layout||c->sum!=dtag||memcmp(c->next,d->next,RMASK)||
           (d->gen&&c->serial!=d->base_serial+1))return -EUCLEAN;
    }else if(c->gen!=d->base_epoch||c->layout!=d->base_layout||c->serial!=d->base_serial||c->sum!=d->base_tag||
            memcmp(c->next,d->base_mask,RMASK))return -EUCLEAN;
    m->sc_epoch=c->gen;m->sc_layout=c->layout;m->sc_serial=c->serial;m->sc_tag=c->sum;memcpy(m->sc_mask,c->next,RMASK);
    return 0;
}
