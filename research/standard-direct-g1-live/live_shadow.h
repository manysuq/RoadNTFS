/* SPDX-License-Identifier: GPL-2.0-only
 * Additional g1 diagnostic: independently parse the current coherent
 * native FILE home bytes, never the saved admission buffer. Every prior
 * complete native proof and cached Rust/C plan comparison still runs.
 * Scratch lifetime is mount-local, under both direct outer and write lock. */
static bool wdio_live_same_basis(const struct fragment_basis *a,const struct fragment_basis *b)
{
    unsigned int side,i;
    for(side=0;side<2;side++){
        if(a->logical[side]!=b->logical[side]||a->pages[side]!=b->pages[side]||
           a->count[side]!=b->count[side]||!a->count[side]||a->count[side]>ARRAY_SIZE(a->spans[side]))return false;
        for(i=0;i<a->count[side];i++){
            const struct fragment_span *x=&a->spans[side][i],*y=&b->spans[side][i];
            if(x->vcn!=y->vcn||x->lcn!=y->lcn||x->pages!=y->pages)return false;
        }
    }
    return true;
}
static bool wdio_live_phys(const struct fragment_basis *basis,u64 page,u64 limit,u64 *out)
{
    unsigned int i,seen=0;u64 lcn=0,phys=0;
    if(page>=basis->pages[0]||!basis->count[0]||basis->count[0]>ARRAY_SIZE(basis->spans[0]))return false;
    for(i=0;i<basis->count[0];i++){
        const struct fragment_span *s=&basis->spans[0][i];
        if(page>=s->vcn&&page-s->vcn<s->pages){
            if(seen++||check_add_overflow(s->lcn,page-s->vcn,&lcn)||check_mul_overflow(lcn,(u64)B,&phys)||
               !phys||limit<B||phys>limit-B)return false;
        }
    }
    if(seen!=1)return false;
    *out=phys;return true;
}
static int wdio_live_shadow(struct wdio_plan *plan,bool compare)
{
    struct inode *inode=plan->inode;struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;const struct en_state *enp=mnt->profile;
    struct wdio_live_work *w=mnt->direct_live;
    unsigned int i;int rc=-EUCLEAN;u64 start=ktime_get_ns(),part=start;
    lockdep_assert_held(&mnt->direct_outer);lockdep_assert_held(&mnt->write_lock);
    mnt->live_attempts++;
    if(!w||!enp||!wdio_identity(inode)||!plan->nr||plan->nr>WDIO_PAGES||
       !SWAP_GROUPS||SWAP_GROUPS>2||rntfs_native_origin_size()!=sizeof(w->basis))goto fail;
    /* Do not read from the saved exact bytes. Capture both actual home
     * block groups by current coherent native reads, compare each against
     * immutable enrollment, then decode the freshly captured copy. This
     * is ordinary no-outside-writer coherence, not physical-media reread. */
    memset(w->groups,0,sizeof(w->groups));memset(&w->basis,0,sizeof(w->basis));
    for(i=0;i<SWAP_GROUPS;i++){
        if(swap_group_at[i]%B||swap_group_at[i]>bdev_nr_bytes(sb->s_bdev)-B)goto fail;
        mnt->live_reads++;
        rc=rntfs_read_disk(sb,swap_group_at[i],w->groups+i*B,B);if(rc)goto fail;
        mnt->live_bytes+=B;
        if(memcmp(w->groups+i*B,swap_initial_groups+i*B,B)){rc=-EUCLEAN;goto fail;}
    }
    mnt->live_capture_ns+=ktime_get_ns()-part;part=ktime_get_ns();
#ifdef RNTFS_TEST_WDIO_LIVE_POISON
    /* Separate diagnostic module only. Modify the sequence in the private
     * just-captured FILE copy, AFTER exact live byte comparison. Never
     * modify actual disk/home/immutable proof/BIO/target map. Native
     * parser must deny the changed identity before any target submit. */
    if(!compare&&plan->start==1500ULL*B){
        unsigned int n=0,j;u8 *record=NULL;
        for(j=0;j<SWAP_GROUPS*B;j+=1024){
            u8 *q=w->groups+j;
            if(!memcmp(q,"FILE",4)&&get_unaligned_le32(q+44)==SWAP_TARGET&&get_unaligned_le16(q+16)==SWAP_TARGET_SEQ){n++;record=q;}
        }
        if(n!=1||!record){rc=-EUCLEAN;goto fail;}
        record[16]^=1;mnt->live_poison++;
    }
#else
    (void)compare;
#endif
    rc=rntfs_native_origin_derive(mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
          swap_group_at,SWAP_GROUPS,w->groups,w->scratch,&w->basis);
    mnt->live_decode_ns+=ktime_get_ns()-part;part=ktime_get_ns();
    if(rc)goto fail;
    if(!wdio_live_same_basis(&w->basis,&mnt->fragment)){rc=-EUCLEAN;goto fail;}
    /* Every requested page agrees with independently derived current
     * native extents and the already established original C/Rust maps. */
    for(i=0;i<plan->nr;i++){
        u64 phys=0,logical=plan->start/B+i;
        if(!wdio_live_phys(&w->basis,logical,bdev_nr_bytes(sb->s_bdev),&phys)||
           phys!=plan->physical[i]){rc=-EUCLEAN;goto fail;}
        mnt->live_pages++;
    }
    mnt->live_compare_ns+=ktime_get_ns()-part;
    mnt->live_success++;mnt->live_ns+=ktime_get_ns()-start;return 0;
fail:
    mnt->live_fail++;mnt->live_ns+=ktime_get_ns()-start;
    pr_err("DIRECT_G1_LIVE_FAIL rc=%d page=%llu poison=%llu\n",rc,plan->start/B,mnt->live_poison);
    return rc?rc:-EUCLEAN;
}
