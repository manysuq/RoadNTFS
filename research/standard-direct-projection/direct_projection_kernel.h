/* SPDX-License-Identifier: GPL-2.0-only
 * One exact observed cohort subsumes the old canonical witness. Only
 * used by this isolated Direct Standard candidate. No persistent page
 * references; no callbacks beyond this synchronous, serialized gate.
 */
static bool direct_projection_shadow;
module_param(direct_projection_shadow,bool,0400);
extern int rntfs_direct_canonical_projection(void *,const void *,const void *,const u64 *,const u16 *,const u64 *,
    u64,u64,const u64 *,size_t,const u8 *,u64,u64,u64,const u8 *,u8 *,u8 *,const u8 *,size_t,u64 *);
int rntfs_direct_observed_equal(void *ctx,u64 off,const u8 *expected,size_t len);
int rntfs_direct_observed_equal(void *ctx,u64 off,const u8 *expected,size_t len)
{
    struct super_block *sb=ctx;struct rntfs_sb *mnt=sb->s_fs_info;struct direct_state *d=mnt->direct_state;
    u64 end;
    lockdep_assert_held(&mnt->write_lock);
    if(!d||!d->projection_active||d->prepared||!direct_lab_rw(sb)||!expected||!len||
        check_add_overflow(off,(u64)len,&end)||end>bdev_nr_bytes(sb->s_bdev))return -EUCLEAN;
    while(off<end){
        const struct direct_read_span *found=NULL;u64 last=0,at,n;size_t i;
        for(i=0;i<d->count;i++){
            const struct direct_read_span *p=d->plan+i;u64 stop;
            if(check_add_overflow(p->physical,p->bytes,&stop))return -EUCLEAN;
            if(p->physical<=off&&off<stop){
                if(found)return -EUCLEAN;
                found=p;last=stop;
            }
        }
        if(!found)return -EUCLEAN; /* nothing outside the exact live plan */
        n=min(end,last)-off;
        if(!n||check_add_overflow(found->offset,off-found->physical,&at)||
           at>d->len||n>d->len-at)return -EUCLEAN;
        // Exact equality established once against the original
        // independently observed immutable witness. Every subsequent
        // successful actual expected-wire update must be disjoint
        // from ALL these pieces in both physical and wire coordinates.
        // On each full live comparison all actual bytes still equal
        // this expectation, not a previously-read media assertion.
        if(d->projection_cursor>=d->projection_cap)return -EUCLEAN;
        if(!d->projection_bound){
            struct direct_projection_piece *q=d->projection_map+d->projection_cursor;
            if(memcmp(d->live+at,expected,n))return 0;
            *q=(struct direct_projection_piece){off,at,n,expected};
        }else{
            const struct direct_projection_piece *q;
            if(d->projection_cursor>=d->projection_count)return -EUCLEAN;
            q=d->projection_map+d->projection_cursor;
            // Pointers denote the exact same immutable mount-owned
            // witness arrays. No temporary buffer is accepted: the
            // bind call sourced only saved raw/bitmaps, immutable
            // enrollment boot/control FILE, and sw->control bytes.
            if(q->physical!=off||q->offset!=at||q->bytes!=n||q->witness!=expected)return -EUCLEAN;
        }
        d->projection_cursor++;
        d->projection_observed+=n;d->projection_pieces++;
        expected+=n;off+=n;
    }
    return 1;
}
static int direct_projection_check(struct super_block *sb,struct standard_work *sw,bool initial)
{
    struct rntfs_sb *mnt=sb->s_fs_info;const struct en_state *enp=mnt->profile;
    struct direct_state *d=mnt->direct_state;struct typed_work *w=&sw->work;
    u64 owners[3]={SWAP_TARGET,SWAP_RESERVED,SWAP_CONTROL},ranges[3]={swap_ranges[0],swap_ranges[1],SWAP_CTL};
    u16 seq[3]={SWAP_TARGET_SEQ,SWAP_RESERVED_SEQ,SWAP_CONTROL_SEQ};
    u64 stats[8]={},start=ktime_get_ns(),seen,pieces,elapsed;int rc,shadow_rc=0;
    lockdep_assert_held(&mnt->write_lock);
    if(!d||d->prepared||d->projection_active||!mnt->census_saved||!mnt->census_current||
       !d->projection_map||!d->projection_cap||mnt->census_valid!=1||census_mode!=2||
       d->projection_bound==initial)return -EUCLEAN;
    // In the mount call, full current capture, initial home/control and
    // independent full old audit have all succeeded under this lock.
    // In the admission call, direct_live_compare has just succeeded
    // under the same lock. No write can occur before this returns.
    seen=d->projection_observed;pieces=d->projection_pieces;
    d->projection_cursor=0;d->projection_active=true;
    rc=rntfs_direct_observed_equal(sb,0,swap_boot,sizeof(swap_boot));
    if(rc==1)rc=rntfs_direct_observed_equal(sb,SWAP_CONTROL_GROUP,swap_control_group,B);
    if(rc==1)rc=rntfs_direct_observed_equal(sb,SWAP_CTL,sw->control,CTL_BYTES);
    if(rc==1)rc=rntfs_direct_canonical_projection(sb,mnt->parser,&mnt->fragment,owners,seq,ranges,
        enp->logical[0],CTL_BYTES,swap_group_at,SWAP_GROUPS,swap_initial_groups,SWAP_DIRTY_GROUP,SWAP_MIRROR_GROUP,
        SWAP_CONTROL_GROUP,swap_guard_clean,w->a,mnt->census_current,mnt->census_saved,mnt->census_len,stats);
    else rc=rc<0?rc:-EUCLEAN;
    d->projection_active=false;
    elapsed=ktime_get_ns()-start;
    if(!rc&&(!d->projection_cursor||(!initial&&d->projection_cursor!=d->projection_count)||
        stats[2]>stats[1]||stats[1]-stats[2]+stats[4]+stats[5]+sizeof(swap_boot)+B+CTL_BYTES!=d->projection_observed-seen||
        stats[6]!=CENSUS_KEY_BYTES||stats[7]!=rntfs_record_count(mnt->parser)))rc=-EUCLEAN;
    // Full unchanged #86 old admission, independent live disk reads.
    // On mismatch/failure there is no fallback (nor refreshed witness).
    // Mount has already performed the same initial independent checks.
    if(!initial&&direct_projection_shadow){
        start=ktime_get_ns();
        shadow_rc=standard_home(sb,sw);
        if(!shadow_rc)shadow_rc=standard_controls(sb,sw,false);
        if(!shadow_rc)shadow_rc=origin_audit(sb,w);
        d->projection_shadow_ns+=ktime_get_ns()-start;d->projection_shadow_calls++;
        if(rc!=shadow_rc){
            pr_err("DIRECT_PROJECTION_DISAGREE projected=%d old=%d\n",rc,shadow_rc);
            rc=-EUCLEAN;
        }
        if(shadow_rc&&!rc)rc=shadow_rc;
    }
    if(rc){mnt->census_valid=0;return rc;}
    if(initial){
        d->projection_count=d->projection_cursor;d->projection_bound=true;
        pr_info("DIRECT_PROJECTION_BIND records=%llu groups=%llu raw=%llu substituted=%llu mft_spans=%llu mbit=%llu vbit=%llu key=%llu observed=%llu pieces=%llu ns=%llu\n",
            stats[7],stats[0],stats[1],stats[2],stats[3],stats[4],stats[5],stats[6],d->projection_observed-seen,d->projection_pieces-pieces,elapsed);
        d->projection_observed=0;d->projection_pieces=0;
    }else{
        d->projection_calls++;d->projection_ns+=elapsed;
        d->projection_bytes+=stats[1]+stats[4]+stats[5]+stats[6]+sizeof(swap_boot)+B+CTL_BYTES;
        d->projection_substituted+=stats[2];
    }
    return 0;
}
static int direct_admission(struct super_block *sb,struct standard_work *sw)
{
    int rc=direct_live_compare(sb);
    return rc?rc:direct_projection_check(sb,sw,false);
}

