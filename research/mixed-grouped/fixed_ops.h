/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated typed-ledger experiment: one commit for one aligned write
 * spanning 1..4 pages of the CURRENT logical file (not four ACKed writes).
 * Bank tail is not a record; only header + OLD pages + NEW pages are selected.
 */
#define FX_MAX 4U
#define FX_TABLE 112U
static_assert(1+2*FX_MAX==DES_PAGES);
struct fx_range {u64 off, phys[FX_MAX];u32 n;};
extern int rntfs_fx_range(void *,const void *,u64,u16,u64,u32,u64 *,u8 *,u8 *);
static bool fx_bounds(u64 off,u32 n)
{
    return n && n<=FX_MAX && !(off%(u64)B) && off<=SWAP_BYTES-(u64)n*B;
}
static size_t fx_used(const struct fx_range *r) {return (1+2*r->n)*B;}
static u8 *fx_old(struct typed_work *w,u32 i) {return w->desc+(1+i)*B;}
static u8 *fx_new(struct typed_work *w,const struct fx_range *r,u32 i) {return w->desc+(1+r->n+i)*B;}
static int fx_plan(struct super_block *sb,struct typed_work *w,u64 epoch,struct fx_range *r)
{
    struct rntfs_sb *mnt=sb->s_fs_info;u32 i;int rc;
    if(!fx_bounds(r->off,r->n))return -EUCLEAN;
    rc=rntfs_fx_range(sb,mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,r->off,r->n,r->phys,w->a,w->b);
    if(rc)return rc;
    for(i=0;i<r->n;i++)if(r->phys[i]!=swap_ranges[epoch%2]+r->off+(u64)i*B)return -EUCLEAN;
    return 0;
}
static void fx_header(u8 *out,struct typed_work *w,const struct fx_range *r,u64 seq,u64 attempt,u64 epoch)
{
    u32 i;
    memset(out,0,B);memcpy(out,"RNFXRG04",8);memcpy(out+8,swap_cookie,32);
    put_unaligned_le32(4,out+40);put_unaligned_le32(2,out+44);
    put_unaligned_le64(seq,out+48);put_unaligned_le64(attempt,out+56);put_unaligned_le64(epoch,out+64);
    put_unaligned_le64(SWAP_TARGET,out+72);put_unaligned_le16(SWAP_TARGET_SEQ,out+80);
    put_unaligned_le32(r->n,out+84);put_unaligned_le64(r->off,out+88);put_unaligned_le64((u64)r->n*B,out+96);
    for(i=0;i<r->n;i++){
        u8 *p=out+FX_TABLE+16*i;
        put_unaligned_le64(r->phys[i],p);put_unaligned_le32(typed_crc(fx_old(w,i),B),p+8);
        put_unaligned_le32(typed_crc(fx_new(w,r,i),B),p+12);
    }
}
static int fx_prepare(struct super_block *sb,struct typed_work *w,const struct typed_choice *s,bool *clean)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct fx_range r={};u64 g,at;u32 i,j;int rc;
    if(s->state<FIX_GUARD||s->state>FIX_ABORT)return -EUCLEAN;
    rc=expected(mnt,w,s->old_epoch);if(rc)return rc;
    rc=home_check(sb,w,w->expected_old,w->expected_old,false);if(rc)return rc;
    rc=audit(sb,w,s->old_epoch,w->expected_old);if(rc)return rc;
    rc=guard_check(sb,w,s->state==FIX_ACTIVE,false,clean);if(rc)return rc;
    at=desc_at(s->attempt);rc=rntfs_read_disk(sb,at,w->desc,B);if(rc)return rc;
    r.n=get_unaligned_le32(w->desc+84);r.off=get_unaligned_le64(w->desc+88);
    if(!fx_bounds(r.off,r.n))return -EUCLEAN;
    for(i=1;i<1+2*r.n;i++){rc=rntfs_read_disk(sb,at+i*B,w->desc+i*B,B);if(rc)return rc;}
    if(typed_crc(w->desc,fx_used(&r))!=s->digest)return -EUCLEAN;
    g=get_unaligned_le64(w->desc+48);
    if(!g||g>3*LIMIT_EPOCH-2||s->seq!=g+(s->state==FIX_GUARD?0:s->state==FIX_CLEAN?2:1))return -EUCLEAN;
    rc=fx_plan(sb,w,s->old_epoch,&r);if(rc)return rc;
    fx_header(w->a,w,&r,g,s->attempt,s->old_epoch);if(memcmp(w->a,w->desc,B))return -EUCLEAN;
    if(s->state==FIX_GUARD||s->state==FIX_ACTIVE){
        for(i=0;i<r.n;i++){
            rc=rntfs_read_disk(sb,r.phys[i],w->a,B);if(rc)return rc;
            for(j=0;j<B;j+=512)if(memcmp(w->a+j,fx_old(w,i)+j,512)&&
               (s->state!=FIX_ACTIVE||memcmp(w->a+j,fx_new(w,&r,i)+j,512)))return -EUCLEAN;
        }
    }
    return 0;
}
static int fx_finish(struct super_block *sb,struct typed_work *w,struct typed_choice *s,bool hooks)
{
    struct fx_range r={.off=get_unaligned_le64(w->desc+88),.n=get_unaligned_le32(w->desc+84)};
    u32 i;int rc;
    if(s->state!=FIX_ACTIVE)return -EUCLEAN;
    rc=fx_plan(sb,w,s->old_epoch,&r);if(rc)return rc;
    /* Check every address before issuing the first HOME write. */
    for(i=0;i<r.n;i++)if(r.phys[i]!=get_unaligned_le64(w->desc+FX_TABLE+16*i))return -EUCLEAN;
    for(i=0;i<r.n;i++){rc=rntfs_write_disk_raw(sb,r.phys[i],fx_new(w,&r,i),B);if(rc)return rc;}
    rc=fence(sb);if(rc)return rc;
    if(hooks)swap_pause(33);else swap_pause(35);
    for(i=0;i<r.n;i++){
        rc=rntfs_read_disk(sb,r.phys[i],w->a,B);
        if(rc||memcmp(w->a,fx_new(w,&r,i),B))return rc?rc:-EIO;
    }
    s->state=FIX_CLEAN;s->seq++;rc=pair(sb,w,s);if(rc)return rc;
    if(hooks)swap_pause(34);
    return guard_write(sb,w,false,false);
}
