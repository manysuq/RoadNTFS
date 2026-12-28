/* SPDX-License-Identifier: GPL-2.0-only
 * Native HOME may lag fsync. Every subsequent S transaction requires the
 * previous HOME fence; the selected DATA twin then remains untouched while
 * the complement is filled. A separate OPEN controls the dirty boundary.
 */
static int ss_home_write(struct super_block *sb,struct typed_work *w)
{
 const struct en_state *enp=((struct rntfs_sb *)sb->s_fs_info)->profile;

    int i,rc;unsigned int writes=0,skips=0;
    for(i=0;i<SWAP_GROUPS;i++){
        const u8 *before=w->sc_home+i*B,*after=w->expected_new+i*B;
        if(!memcmp(before,after,B)){
            // Never omit a group merely from the route label. The exact
            // reconstructed checkpoint and future group agree, and the
            // current native block must agree too before it is skipped.
            rc=rntfs_read_disk(sb,swap_group_at[i],w->a,B);if(rc)return rc;
            if(memcmp(w->a,after,B))return -EUCLEAN;
            skips++;continue;
        }
        rc=rntfs_write_disk_raw(sb,swap_group_at[i],after,B);if(rc)return rc;
        writes++;
    }
    pr_info("JOINT_NATIVE_HOME pages=%u skipped=%u\n",writes,skips);
    return 0;
}
static int ss_home(struct super_block *sb,struct typed_work *w)
{
    int rc=ss_home_write(sb,w);if(rc)return rc;
    rc=fence(sb);if(rc)return rc;
    rc=home_check(sb,w,w->expected_new,w->expected_new,false);if(rc)return rc;
    return super_gain(sb,w);
}
static int ss_close(struct super_block *sb,struct typed_work *w)
{
 const struct en_state *enp=((struct rntfs_sb *)sb->s_fs_info)->profile;

    struct rntfs_sb *mnt=sb->s_fs_info;struct ss_rec *h;bool clean;int rc;
    if(!(mnt->ss_serial&1))return 0;
    if(mnt->sc_epoch!=mnt->typed_epoch||mnt->sc_layout!=mnt->typed_layout||mnt->sc_tag!=mnt->ss_tag||memcmp(mnt->sc_mask,mnt->range_side,RMASK))return -EUCLEAN;
    if(mnt->ss_serial>=2*LIMIT_EPOCH)return -EOVERFLOW;
    h=kvzalloc(sizeof(*h),GFP_NOFS);if(!h)return -ENOMEM;
    rc=rntfs_typed_guard(mnt->parser,SWAP_DIRTY_GROUP,SWAP_MIRROR_GROUP,swap_guard_clean,w->dirty_guard);
    if(rc)goto done;
    rc=guard_check(sb,w,mnt->typed_epoch>mnt->ss_base,false,&clean);if(rc)goto done;
    h->serial=mnt->ss_serial+1;h->gen=mnt->typed_epoch;h->layout=mnt->typed_layout;h->sum=mnt->ss_tag;
    memcpy(h->next,mnt->range_side,RMASK);
    rc=ss_publish(sb,w,true,h);if(rc)goto done;
    /* Only after durable CLOSED can native clean be published. */
    mnt->ss_serial=h->serial;mnt->ss_base=h->gen;
    if(!clean)rc=guard_write(sb,w,false,false);
    if(!rc)pr_info("SS_CLOSED epoch=%llu serial=%llu\n",h->gen,h->serial);
done:kvfree(h);return rc;
}
static int ss_open(struct super_block *sb,struct typed_work *w)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct ss_rec *h;bool clean;int rc;
    if(mnt->ss_serial&1)return guard_check(sb,w,true,false,&clean);
    if(mnt->ss_serial>=2*LIMIT_EPOCH-1)return -EOVERFLOW;
    h=kvzalloc(sizeof(*h),GFP_NOFS);if(!h)return -ENOMEM;
    rc=guard_check(sb,w,false,true,&clean);if(rc)goto done;
    h->serial=mnt->ss_serial+1;h->gen=mnt->typed_epoch;h->layout=mnt->typed_layout;h->sum=mnt->ss_tag;
    memcpy(h->next,mnt->range_side,RMASK);
    rc=ss_publish(sb,w,true,h);if(rc)goto done;
    mnt->ss_serial=h->serial;mnt->ss_base=h->gen;
    rc=guard_write(sb,w,true,false);
    if(!rc)pr_info("SS_OPEN epoch=%llu serial=%llu\n",h->gen,h->serial);
done:kvfree(h);return rc;
}
static int ss_decide(struct super_block *sb,struct typed_work *w,struct ss_rec *d,u64 next,u32 payload)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    if(!(mnt->ss_serial&1)||next!=mnt->typed_epoch+1||next>LIMIT_EPOCH)return -EUCLEAN;
    if(w->old_layout!=mnt->typed_layout||w->new_layout!=w->old_layout+!d->kind)return -EUCLEAN;
    if(d->kind>=2&&(mnt->sc_epoch>=next||next-mnt->sc_epoch>SUPER_DEPTH||
       mnt->sc_layout!=w->old_layout||memcmp(mnt->sc_mask,w->prior,496)))return -EUCLEAN;
    d->serial=mnt->ss_serial;d->gen=next;d->sum=payload;
    d->prior_layout=w->old_layout;d->layout=w->new_layout;d->base_layout=mnt->sc_layout;
    d->base_epoch=mnt->sc_epoch;d->base_serial=mnt->sc_serial;d->base_tag=mnt->sc_tag;
    memcpy(d->base_mask,mnt->sc_mask,RMASK);d->prev_tag=mnt->ss_tag;
    d->whole=typed_crc((u8 *)w->sp_next,(mnt->profile->tp*sizeof(*w->sp_next)));
    memcpy(d->prior,w->prior,RMASK);memcpy(d->next,w->next,RMASK);
    { int rc=ss_publish(sb,w,false,d);if(!rc)mnt->ss_tag=typed_crc(w->a,B-4);return rc; }
}
static int ss_verify_open(struct super_block *sb,struct typed_work *w)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct ss_rec *r=kvmalloc_array(3,sizeof(*r),GFP_NOFS),*h,*d,*c;
    bool open,changed,clean=false;u32 tag;int rc=-ENOMEM;
    if(!r)return rc;h=r;d=r+1;c=r+2;
    rc=ss_select(sb,w,true,h);if(rc)goto done;
    rc=ss_select(sb,w,false,d);if(rc)goto done;
    rc=ss_select(sb,w,2,c);if(rc)goto done;
    ss_wire(mnt->profile,w->a,false,d);tag=d->gen?typed_crc(w->a,B-4):0;
    open=h->serial&1;changed=d->gen>h->gen;
    if(d->gen<h->gen||d->layout<h->layout||d->layout-h->layout>d->gen-h->gen||
       (d->layout==h->layout&&memcmp(d->next,h->next,496))||
       (!open&&changed)||d->serial>h->serial||
       (changed&&d->serial!=h->serial)||
       (!changed&&(h->sum!=tag||memcmp(h->next,d->next,RMASK)))||
       (changed&&d->gen==h->gen+1&&(d->prior_layout!=h->layout||memcmp(d->prior,h->next,RMASK)))||
       (!changed&&d->gen&&d->serial==h->serial)){rc=-EUCLEAN;goto done;}
    /* Both fixed kinds qualify ordinary closed sessions only. Never
     * replay or guess any unclosed selected F record, including kind 2
     * with a stable WAL and a deliberately lagging native checkpoint. */
    if(d->kind&&(open||c->gen!=d->gen)){rc=-EUCLEAN;goto done;}
    rc=super_cursor_view(mnt,d,c,tag);if(rc)goto done;
    if((!open||!changed)&&c->gen!=d->gen){rc=-EUCLEAN;goto done;}
    rc=super_checkpoint_group(mnt,w);if(rc)goto done;
    memcpy(w->prior,d->prior,RMASK);memcpy(w->next,d->next,RMASK);
    w->old_layout=d->prior_layout;w->new_layout=d->layout;
    rc=expected(mnt,w,d->gen?d->gen-1:0);if(rc)goto done;
    rc=guard_check(sb,w,open&&changed,!h->serial,&clean);if(rc)goto done;
    if(!d->gen)rc=home_check(sb,w,w->expected_old,w->expected_old,false);
    else if(c->gen<d->gen)rc=home_check(sb,w,w->sc_home,w->expected_new,true);
    else rc=home_check(sb,w,w->expected_new,w->expected_new,false);
    if(rc)goto done;
    if(d->gen){
        put_unaligned_le32(d->sum,w->desc+72);
        rc=d->kind?joint_check_clean(sb,w,d):check_payload(sb,w,d->gen-1);if(rc)goto done;
    }
    rc=origin_audit(sb,w);if(rc)goto done;
    rc=super_restore_vector(sb,w,d);if(rc)goto done;
    rc=ss_replicate(sb,w,2,c);if(rc)goto done;
    rc=ss_replicate(sb,w,true,h);if(rc)goto done;
    rc=ss_replicate(sb,w,false,d);if(rc)goto done;
    mnt->typed_epoch=d->gen;mnt->typed_layout=d->layout;mnt->ss_tag=tag;mnt->ss_serial=h->serial;mnt->ss_base=h->gen;
    memcpy(mnt->range_side,d->next,RMASK);
    if(c->gen<d->gen){
        rc=ss_home(sb,w);if(rc)goto done;
        pr_info("SS_RECOVER epoch=%llu\n",d->gen);
    }
    if(open)rc=ss_close(sb,w);
    else if(!clean)rc=guard_write(sb,w,false,false);
    if(!rc)rc=rntfs_typed_clean_volume(sb,mnt->parser,w->a);
    if(!rc)pr_info("SS_MOUNT epoch=%llu serial=%llu\n",mnt->typed_epoch,mnt->ss_serial);
done:kvfree(r);return rc;
}
static int ss_shutdown_after_home(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct typed_work *w;int rc;
    if(!(mnt->ss_serial&1))return 0;
    w=kvzalloc(sizeof(*w),GFP_NOFS);if(!w)return -ENOMEM;
    rc=ss_close(sb,w);kvfree(w);return rc;
}
