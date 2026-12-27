/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated F-only normal-operation pipeline. Closed native layout is frozen
 * for each mount. Never enable on the typed S writer or an arbitrary volume.
 * Separate version; stale v6 bytes cannot be selected here.
 */
#define P2_INIT 0U
#define P2_OPEN 1U
#define P2_ACTIVE 2U
#define P2_CLOSED 3U
struct p2_mark {u64 seq,tx;u32 state,digest;};
struct p2_hold {struct fx_range r;struct p2_mark m;struct typed_work *w;};
static void p2_drop(struct p2_hold *p)
{if(p){kvfree(p->w);kfree(p);}}
static bool p2_eq(const struct p2_mark *a,const struct p2_mark *b)
{return a->seq==b->seq&&a->tx==b->tx&&a->state==b->state&&a->digest==b->digest;}
static bool p2_edge(const struct p2_mark *a,const struct p2_mark *b)
{
    if(a->seq>=3ULL*LIMIT_EPOCH||b->seq!=a->seq+1)return false;
    switch(b->state){
    case P2_OPEN:return (a->state==P2_INIT||a->state==P2_CLOSED)&&a->tx==b->tx;
    case P2_ACTIVE:return (a->state==P2_OPEN||a->state==P2_ACTIVE)&&b->tx==a->tx+1;
    case P2_CLOSED:return (a->state==P2_OPEN||a->state==P2_ACTIVE)&&a->tx==b->tx;
    default:return false;}
}
static void p2_encode(u8 *p,const struct p2_mark *s)
{
    memset(p,0,B);memcpy(p,"RNP2FX01",8);memcpy(p+8,swap_cookie,32);
    put_unaligned_le32(1,p+40);put_unaligned_le32(s->state,p+44);
    put_unaligned_le64(s->seq,p+48);put_unaligned_le64(s->tx,p+56);
    put_unaligned_le32(s->digest,p+64);put_unaligned_le32(typed_crc(p,B-4),p+B-4);
}
static int p2_select(struct super_block *sb,struct typed_work *w,struct p2_mark *out)
{
    struct p2_mark m[2]={};bool have[2]={};u32 k;int rc;
    for(k=0;k<2;k++){
        u64 at=SWAP_CTL+2*k*B;
        rc=rntfs_read_disk(sb,at,w->a,B);if(rc)return rc;
        rc=rntfs_read_disk(sb,at+B,w->b,B);if(rc)return rc;
        /* Until separately qualified, disagreeing replicas refuse; no
         * unsupported policy for uncertain media is silently inferred. */
        if(memcmp(w->a,w->b,B))return -EUCLEAN;
        if(!memchr_inv(w->a,0,B))continue;
        if(memcmp(w->a,"RNP2FX01",8)||memcmp(w->a+8,swap_cookie,32)||
           get_unaligned_le32(w->a+B-4)!=typed_crc(w->a,B-4))return -EUCLEAN;
        m[k]=(struct p2_mark){.state=get_unaligned_le32(w->a+44),.seq=get_unaligned_le64(w->a+48),.tx=get_unaligned_le64(w->a+56),.digest=get_unaligned_le32(w->a+64)};
        if(m[k].state>P2_CLOSED||m[k].seq>3ULL*LIMIT_EPOCH||m[k].tx>LIMIT_EPOCH||
           m[k].tx>m[k].seq||m[k].seq%2!=k||(m[k].state!=P2_ACTIVE&&m[k].digest)||
           (m[k].state==P2_INIT&&(m[k].seq||m[k].tx))||
           (m[k].state==P2_ACTIVE&&!m[k].tx))return -EUCLEAN;
        p2_encode(w->b,&m[k]);if(memcmp(w->a,w->b,B))return -EUCLEAN;have[k]=true;
    }
    if(!have[0])return -EUCLEAN;
    if(!have[1]){if(m[0].state!=P2_INIT)return -EUCLEAN;*out=m[0];return 0;}
    k=m[1].seq>m[0].seq?1:0;if(!p2_edge(&m[k^1],&m[k]))return -EUCLEAN;
    *out=m[k];return 0;
}
static int p2_publish(struct super_block *sb,struct typed_work *w,const struct p2_mark *prev,const struct p2_mark *s)
{
    u64 at=SWAP_CTL+2*(s->seq%2)*B;int rc;struct p2_mark exact={};
    if(!p2_edge(prev,s))return -EUCLEAN;
    p2_encode(w->a,s);rc=rntfs_write_disk_raw(sb,at,w->a,B);if(rc)return rc;
    rc=rntfs_write_disk_raw(sb,at+B,w->a,B);if(rc)return rc;
    rc=fence(sb);if(rc)return rc;rc=p2_select(sb,w,&exact);
    return rc?rc:p2_eq(s,&exact)?0:-EUCLEAN;
}
static int p2_profile(struct super_block *sb,struct typed_work *w)
{
    struct rntfs_sb *mnt=sb->s_fs_info;int rc;
    memset(w->prior,0,RMASK);memset(w->next,0,RMASK);
    rc=expected(mnt,w,0);if(rc)return rc;
    rc=home_check(sb,w,w->expected_old,w->expected_old,false);if(rc)return rc;
    return audit(sb,w,0,w->expected_old);
}
static void p2_body_header(u8 *p,struct typed_work *w,const struct fx_range *r,const struct p2_mark *s)
{fx_header(p,w,r,s->seq,s->tx,0);memcpy(p,"RNP2FD01",8);}
/* Establish the old/new mapping by real two-owner native census, not by
 * trusting physical addresses in the descriptor. */
static int p2_load(struct super_block *sb,struct typed_work *w,const struct p2_mark *s,struct fx_range *r)
{
    u64 at=desc_at(s->tx);u32 i,j;int rc;
    if(s->state!=P2_ACTIVE)return -EUCLEAN;
    rc=rntfs_read_disk(sb,at,w->desc,B);if(rc)return rc;
    r->n=get_unaligned_le32(w->desc+84);r->off=get_unaligned_le64(w->desc+88);
    if(!fx_bounds(r->off,r->n))return -EUCLEAN;
    for(i=1;i<1+2*r->n;i++){rc=rntfs_read_disk(sb,at+i*B,w->desc+i*B,B);if(rc)return rc;}
    if(typed_crc(w->desc,fx_used(r))!=s->digest)return -EUCLEAN;
    rc=p2_profile(sb,w);if(rc)return rc;
    rc=fx_plan(sb,w,0,r);if(rc)return rc;
    if(memchr_inv(w->mv.target_side,0,RMASK))return -EUCLEAN;
    p2_body_header(w->a,w,r,s);if(memcmp(w->a,w->desc,B))return -EUCLEAN;
    for(i=0;i<r->n;i++){
        rc=rntfs_read_disk(sb,r->phys[i],w->a,B);if(rc)return rc;
        for(j=0;j<B;j+=512)if(memcmp(w->a+j,fx_old(w,i)+j,512)&&memcmp(w->a+j,fx_new(w,r,i)+j,512))return -EUCLEAN;
    }return 0;
}
static int p2_home(struct super_block *sb,struct typed_work *w,const struct fx_range *r,bool verify)
{
    u32 i;int rc;
    for(i=0;i<r->n;i++){
        if(verify){rc=rntfs_read_disk(sb,r->phys[i],w->a,B);if(rc)return rc;
            if(memcmp(w->a,fx_new(w,r,i),B))return -EUCLEAN;}
        else{rc=rntfs_write_disk_raw(sb,r->phys[i],fx_new(w,r,i),B);if(rc)return rc;}
    }return 0;
}
static int p2_end(struct super_block *sb,struct typed_work *w,struct p2_mark *s)
{
    struct p2_mark c={};struct fx_range rr={};bool clean=false;int rc;
    rc=p2_profile(sb,w);if(rc)return rc;
    rc=guard_check(sb,w,s->state==P2_ACTIVE,s->state==P2_INIT,&clean);if(rc)return rc;
    if(s->state==P2_ACTIVE){
        rc=p2_load(sb,w,s,&rr);if(rc)return rc;
        rc=p2_home(sb,w,&rr,false);if(rc)return rc;
        rc=fence(sb);if(rc)return rc;
        rc=p2_home(sb,w,&rr,true);if(rc)return rc;
    }
    if(s->state==P2_OPEN||s->state==P2_ACTIVE){
        c=(struct p2_mark){.state=P2_CLOSED,.seq=s->seq+1,.tx=s->tx};
        rc=p2_publish(sb,w,s,&c);if(rc)return rc;*s=c;
    }
    if(!clean){rc=guard_write(sb,w,false,false);if(rc)return rc;}
    return rntfs_typed_clean_volume(sb,((struct rntfs_sb *)sb->s_fs_info)->parser,w->a);
}
static int p2_mount(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct typed_work *w;struct p2_mark x={};int rc;
    if(sb_rdonly(sb)||bdev_read_only(sb->s_bdev)||!mnt->experimental_overwrite||mnt->redo||mnt->journal||
       bdev_nr_bytes(sb->s_bdev)!=SWAP_VOLUME||bdev_logical_block_size(sb->s_bdev)!=512||
       bdev_physical_block_size(sb->s_bdev)!=4096)return -EOPNOTSUPP;
    w=kvzalloc(sizeof(*w),GFP_NOFS);if(!w)return -ENOMEM;
    rc=rntfs_read_disk(sb,0,w->a,sizeof(swap_boot));if(rc||memcmp(w->a,swap_boot,sizeof(swap_boot))){if(!rc)rc=-EUCLEAN;goto out;}
    rc=rntfs_read_disk(sb,SWAP_CONTROL_GROUP,w->a,B);if(rc||memcmp(w->a,swap_control_group,B)){if(!rc)rc=-EUCLEAN;goto out;}
    rc=fence(sb);if(rc)goto out;rc=p2_select(sb,w,&x);if(rc)goto out;
    rc=p2_end(sb,w,&x);if(rc)goto out;mnt->p2_mark=x;mnt->typed_epoch=0;
    pr_info("P2_MOUNT seq=%llu tx=%llu state=%u\n",x.seq,x.tx,x.state);
out:kvfree(w);return rc;
}
static int p2_read_locked(struct inode *inode,loff_t pos,size_t n,u8 *out)
{
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;struct p2_hold *p=mnt->p2_pending;u64 delta;
    lockdep_assert_held(&mnt->write_lock);
    if(!p||inode->i_ino!=SWAP_TARGET)return 0;
    if(inode!=mnt->typed_pin||inode->i_generation!=SWAP_TARGET_SEQ||p->m.state!=P2_ACTIVE||
       !p2_eq(&p->m,&mnt->p2_mark)||n!=B||pos<0||!IS_ALIGNED(pos,B))return -EUCLEAN;
    if((u64)pos<p->r.off)return 0;
    delta=(u64)pos-p->r.off;if(delta>=(u64)p->r.n*B)return 0;
    memcpy(out,fx_new(p->w,&p->r,delta/B),B);return B;
}
static int p2_close(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct typed_work *w;struct p2_mark s={};int rc;
    lockdep_assert_held(&mnt->write_lock);
    w=kvzalloc(sizeof(*w),GFP_NOFS);if(!w)return -ENOMEM;
    rc=p2_select(sb,w,&s);if(!rc&&!p2_eq(&s,&mnt->p2_mark))rc=-EUCLEAN;
    if(!rc)rc=p2_end(sb,w,&s);
    if(!rc){mnt->p2_mark=s;pr_info("P2_CLOSE seq=%llu tx=%llu\n",s.seq,s.tx);}
    kvfree(w);return rc;
}
