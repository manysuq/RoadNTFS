/* SPDX-License-Identifier: GPL-2.0-only
 * A warm lease *only* for the already-existing durable FIX_CLEAN marker
 * with two exact native Dirty blocks. Do not trust a cached 'dirty' flag.
 * Cold mount's previous terminal cleanup is deliberately unchanged.
 */
static int fg_check(struct super_block *sb,struct typed_work *w,
                    const struct typed_choice *s,bool clean)
{
    struct rntfs_sb *mnt=sb->s_fs_info;bool ignored=false;
    lockdep_assert_held(&mnt->write_lock);
    if(!mnt->fx_guard_seq)return clean?0:-EUCLEAN;
    if(!fixed_session||clean||s->state!=FIX_CLEAN||
       s->seq!=mnt->fx_guard_seq||s->old_epoch!=mnt->typed_epoch)return -EUCLEAN;
    return guard_check(sb,w,true,false,&ignored);
}
static int fg_close(struct super_block *sb,struct typed_work *w,const char *why)
{
    struct rntfs_sb *mnt=sb->s_fs_info;int rc;
    lockdep_assert_held(&mnt->write_lock);
    rc=guard_write(sb,w,false,false);
    if(!rc){pr_info("FG_CLOSE actor=%s seq=%llu\n",why,mnt->fx_guard_seq);mnt->fx_guard_seq=0;}
    return rc;
}
static int fg_close_last(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct typed_choice s={};
    struct typed_work *w;bool clean=false;int rc;
    lockdep_assert_held(&mnt->write_lock);
    if(!mnt->fx_guard_seq)return 0;
    w=kvzalloc(sizeof(*w),GFP_NOFS);if(!w)return -ENOMEM;
    rc=select_marker(sb,w,&s);if(rc)goto out;
    rc=prepare_view(sb,w,&s,&clean);if(rc)goto out;
    rc=fg_check(sb,w,&s,clean);if(rc)goto out;
    rc=fg_close(sb,w,"unmount");
out:kvfree(w);return rc;
}
