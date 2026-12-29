/* SPDX-License-Identifier: GPL-2.0-only
 * Explicit ordinary sole-filesystem-writer synthetic contract.
 * No general raw-writer exclusion, no real device, no full-cohort
 * external mutation detection on the ordinary nonshadow path.
 */
static int direct_ordinary_admission(struct super_block *sb,struct standard_work *sw)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct direct_state *d=mnt->direct_state;
    struct direct_cmp_stats st={};u64 t0;int rc,shadow_rc=0;
    lockdep_assert_held(&mnt->write_lock);
    if(!d||!d->ordinary_scope||!d->ordinary_count||d->prepared||!d->projection_bound||
       mnt->census_valid!=1||!standard_native_ordinary||!ordinary_grant)return -EUCLEAN;
    t0=ktime_get_ns();
    rc=direct_compare_plan(sb,d->ordinary_scope,d->ordinary_count,d->live,d->len,d->scratch,&st,true);
    d->ordinary_ns+=ktime_get_ns()-t0;d->ordinary_calls++;d->ordinary_bytes+=st.bytes;
    d->ordinary_pages+=st.pages;d->ordinary_hot+=st.hot;d->ordinary_fallback+=st.fallback;d->ordinary_batches+=st.batches;
    if(ordinary_scope_shadow){
        // Independent, unchanged full #87 admission, including all
        // unrelated MFT/index/LogFile bytes. Its projection is valid
        // only after that complete actual comparison. Any disagreement
        // is a hard failure, never an optimization fallback.
        t0=ktime_get_ns();
        shadow_rc=direct_admission(sb,sw);
        d->ordinary_shadow_ns+=ktime_get_ns()-t0;d->ordinary_shadow_calls++;
        if(rc!=shadow_rc){
            pr_err("DIRECT_ORDINARY_DISAGREE scoped=%d full=%d\n",rc,shadow_rc);rc=-EUCLEAN;
        }
        if(shadow_rc&&!rc)rc=shadow_rc;
    }
    if(rc)mnt->census_valid=0;
    return rc;
}

