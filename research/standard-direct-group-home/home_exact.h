/* SPDX-License-Identifier: GPL-2.0-only
 * Direct-group conditional NORMAL current HOME equality only.
 * Compare the same live coherent sb_bread bytes while referenced, in the
 * same order and exact lengths; no scratch copy, hash, remembered equality,
 * skipped guard or new authority. The ordinary initial admission is unchanged.
 */
#ifdef RNTFS_TEST_DIRECT_HOME_POISON
static unsigned int standard_direct_home_poison_slot=~0U;
module_param(standard_direct_home_poison_slot,uint,0400);
#endif

static int wdio_home_block(struct super_block *sb,struct standard_work *sw,
        unsigned int slot,u64 off,const u8 *expected,size_t count)
{
    struct rntfs_sb *mnt=sb->s_fs_info;int rc;
    lockdep_assert_held(&mnt->direct_outer);lockdep_assert_held(&mnt->write_lock);
    mnt->home_exact_blocks++;mnt->home_exact_bytes+=count;
#ifdef RNTFS_TEST_DIRECT_HOME_POISON
    /* Separate diagnostic only; compare a changed PRIVATE expected copy on
     * the later pending request. Never change current/immutable source bytes.
     * An actual read error cannot be retried by this diagnostic. */
    if(mnt->direct_group->serial==1&&mnt->direct_group->requests==1&&
       standard_direct_home_poison_slot==slot){
        if(!count||count>B)return -EUCLEAN;
        memcpy(sw->work.b,expected,count);sw->work.b[count-1]^=1;
        rc=rntfs_compare_native_block(sb,off,sw->work.b,count);
        if(rc==0){
            int baseline=rntfs_read_disk(sb,off,sw->work.a,count);
            if(!baseline&&!memcmp(sw->work.a,expected,count))mnt->home_poison++;
            pr_err("DIRECT_HOME_SCRATCH slot=%u bytes=%zu raw_rc=%d original=%u\n",
                slot,count,rc,!baseline&&!memcmp(sw->work.a,expected,count));
            return -EUCLEAN;
        }
        pr_err("DIRECT_HOME_SCRATCH slot=%u bytes=%zu raw_rc=%d original=0\n",slot,count,rc);
        return rc<0?rc:-EUCLEAN;
    }
#else
    (void)sw;(void)slot;
#endif
    rc=rntfs_compare_native_block(sb,off,expected,count);
    if(rc==1){mnt->home_exact_hits++;return 0;}
    return rc<0?rc:rc==0?-EUCLEAN:-EIO;
}

static int wdio_home_exact(struct super_block *sb,struct standard_work *sw)
{
    struct rntfs_sb *mnt=sb->s_fs_info;const struct en_state *enp=mnt->profile;
    unsigned int i,slot=0;int rc;
    lockdep_assert_held(&mnt->direct_outer);lockdep_assert_held(&mnt->write_lock);
    if(!mnt->direct_ready||!mnt->direct_group||!sw||!enp||sb->s_blocksize!=B||PAGE_SIZE!=B||
       !SWAP_GROUPS||SWAP_GROUPS>2)return -EUCLEAN;
    /* Alignment/range and full byte coverage checked inside the existing
     * native block comparator. Compare only the original 512 boot bytes. */
    rc=wdio_home_block(sb,sw,slot++,0,swap_boot,sizeof(swap_boot));if(rc)return rc;
    rc=wdio_home_block(sb,sw,slot++,SWAP_CONTROL_GROUP,swap_control_group,B);if(rc)return rc;
    for(i=0;i<SWAP_GROUPS;i++){
        /* Original home_check(...,mixed=false): every 512-byte sector
         * must equal original; equivalent to one exact whole-page compare. */
        rc=wdio_home_block(sb,sw,slot++,swap_group_at[i],swap_initial_groups+i*B,B);if(rc)return rc;
    }
    /* Original guard_check(active=false,init=true) requires both clean
     * pages exactly equal, never allows any dirty/torn combination here. */
    rc=wdio_home_block(sb,sw,slot++,SWAP_DIRTY_GROUP,swap_guard_clean,B);if(rc)return rc;
    return wdio_home_block(sb,sw,slot,SWAP_MIRROR_GROUP,swap_guard_clean+B,B);
}

static int wdio_home(struct super_block *sb,struct standard_work *sw)
{
    struct rntfs_sb *mnt=sb->s_fs_info;u64 t=ktime_get_ns();int rc;
    lockdep_assert_held(&mnt->direct_outer);lockdep_assert_held(&mnt->write_lock);
    mnt->home_calls++;
    if(standard_direct_home_exact){
        rc=wdio_home_exact(sb,sw);
        /* The independent original reader checks all the same bytes after
         * successful primary. No retry following any primary I/O error or
         * mismatch, and no success on independent shadow disagreement. */
        if(!rc&&standard_direct_home_shadow){mnt->home_shadow_calls++;rc=standard_home(sb,sw);}
    }else rc=standard_home(sb,sw);
    if(!rc)mnt->home_success++;
    mnt->home_ns+=ktime_get_ns()-t;
    return rc;
}
