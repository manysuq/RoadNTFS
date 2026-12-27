/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated, one-page fixed-home redo variant, same typed transaction root as
 * ownership exchange. Descriptor contains OLD and NEW physical full-page
 * images. Neither a duplicate receipt ledger nor an unqualified raw writer. */
#define FX_OFF (123ULL * B)
#define FX_OLD(w) ((w)->desc+B)
#define FX_NEW(w) ((w)->desc+2*B)
struct fx_ticket {u64 epoch,owner,off,phys;u32 len;u16 seq,pad;};
static_assert(sizeof(struct fx_ticket)==40);
extern int rntfs_fx_ticket(void *,const void *,u64,u64,u16,u64,int,struct fx_ticket *,u8 *,u8 *);

static int fx_plan(struct super_block *sb,struct typed_work *w,u64 epoch,u64 *phys)
{
    struct rntfs_sb *mnt=sb->s_fs_info; struct fx_ticket t={}; int rc;
    rc=rntfs_fx_ticket(sb,mnt->parser,epoch,SWAP_TARGET,SWAP_TARGET_SEQ,FX_OFF,0,&t,w->a,w->b);
    if(rc)return rc;
    if(t.phys!=swap_ranges[epoch%2]+FX_OFF)return -EUCLEAN;
    *phys=t.phys;return 0;
}
static void fx_header(u8 *out,u64 seq,u64 attempt,u64 epoch,u64 phys,u32 old_crc,u32 new_crc)
{
    memset(out,0,B);memcpy(out,"RNFXPG03",8);memcpy(out+8,swap_cookie,32);
    put_unaligned_le32(3,out+40);put_unaligned_le32(2,out+44);
    put_unaligned_le64(seq,out+48);put_unaligned_le64(attempt,out+56);put_unaligned_le64(epoch,out+64);
    put_unaligned_le64(SWAP_TARGET,out+72);put_unaligned_le16(SWAP_TARGET_SEQ,out+80);
    put_unaligned_le64(FX_OFF,out+88);put_unaligned_le64(B,out+96);
    put_unaligned_le64(phys,out+104);put_unaligned_le32(old_crc,out+112);put_unaligned_le32(new_crc,out+116);
}
static int fx_prepare(struct super_block *sb,struct typed_work *w,const struct typed_choice *s,bool *clean)
{
    struct rntfs_sb *mnt=sb->s_fs_info;u64 g,at,phys;size_t i;int rc;
    if(s->state<FIX_GUARD||s->state>FIX_ABORT)return -EUCLEAN;
    rc=expected(mnt,w,s->old_epoch);if(rc)return rc;
    rc=home_check(sb,w,w->expected_old,w->expected_old,false);if(rc)return rc;
    rc=audit(sb,w,s->old_epoch,w->expected_old);if(rc)return rc;
    rc=guard_check(sb,w,s->state==FIX_ACTIVE,false,clean);if(rc)return rc;
    rc=fx_plan(sb,w,s->old_epoch,&phys);if(rc)return rc;
    at=desc_at(s->attempt);
    for(i=0;i<DES_PAGES;i++){rc=rntfs_read_disk(sb,at+i*B,w->desc+i*B,B);if(rc)return rc;}
    if(typed_crc(w->desc,DES_BYTES)!=s->digest)return -EUCLEAN;
    g=get_unaligned_le64(w->desc+48);
    if(!g||g>3*LIMIT_EPOCH-2||s->seq!=g+(s->state==FIX_GUARD?0:s->state==FIX_CLEAN?2:1))return -EUCLEAN;
    fx_header(w->a,g,s->attempt,s->old_epoch,phys,typed_crc(FX_OLD(w),B),typed_crc(FX_NEW(w),B));
    if(memcmp(w->a,w->desc,B)||memchr_inv(w->desc+3*B,0,DES_BYTES-3*B))return -EUCLEAN;
    if(s->state==FIX_GUARD||s->state==FIX_ACTIVE){
        rc=rntfs_read_disk(sb,phys,w->a,B);if(rc)return rc;
        for(i=0;i<B;i+=512)if(memcmp(w->a+i,FX_OLD(w)+i,512)&&
          (s->state!=FIX_ACTIVE||memcmp(w->a+i,FX_NEW(w)+i,512)))return -EUCLEAN;
    }
    /* A terminal certificate proves ownership and resolved generation, NOT
     * historical data bytes forever. An ACTIVE may not skip the full proof. */
    return 0;
}
static int fx_finish(struct super_block *sb,struct typed_work *w,struct typed_choice *s,bool hooks)
{
    u64 phys;int rc;if(s->state!=FIX_ACTIVE)return -EUCLEAN;
    rc=fx_plan(sb,w,s->old_epoch,&phys);if(rc)return rc;
    if(phys!=get_unaligned_le64(w->desc+104))return -EUCLEAN;
    rc=rntfs_write_disk_raw(sb,phys,FX_NEW(w),B);if(rc)return rc;
    rc=fence(sb);if(rc)return rc;
    if(hooks)swap_pause(33);else swap_pause(35);
    rc=rntfs_read_disk(sb,phys,w->a,B);if(rc||memcmp(w->a,FX_NEW(w),B))return rc?rc:-EIO;
    s->state=FIX_CLEAN;s->seq++;rc=pair(sb,w,s);if(rc)return rc;
    if(hooks)swap_pause(34);
    return guard_write(sb,w,false,false);
}
