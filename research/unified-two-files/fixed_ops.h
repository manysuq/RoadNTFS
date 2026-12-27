/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated typed-ledger experiment: one commit for one aligned write
 * spanning 1..4 pages of the CURRENT logical file (not four ACKed writes).
 * Bank tail is not a record; only header + OLD pages + NEW pages are selected.
 */
#define FX_MAX 4U
#define FX_TABLE 112U
static_assert(1+2*FX_MAX==DES_PAGES);
struct fx_range {u64 owner,off,phys[FX_MAX];u32 n;u16 owner_seq;};
static bool fx_owner_ok(u64 id,u16 seq)
{
    return (id==SWAP_TARGET && seq==SWAP_TARGET_SEQ) || (id==MULTI_EXTRA_ID && seq==MULTI_EXTRA_SEQ);
}
extern int rntfs_fx_native_runs(void *,const void *,u64,u16,struct mv_run *,u32 *,u8 *,u8 *);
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
    struct rntfs_sb *mnt=sb->s_fs_info;u32 i,nr[2]={},j;u64 scratch[FX_MAX]={};int rc;
    if(!fx_owner_ok(r->owner,r->owner_seq)||!fx_bounds(r->off,r->n))return -EUCLEAN;
    rc=rntfs_fx_range(sb,mnt->parser,r->owner,r->owner_seq,r->off,r->n,r->phys,w->a,w->b);
    if(rc)return rc;
    rc=rntfs_fx_native_runs(sb,mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,w->runs[0],&nr[0],w->a,w->b);if(rc)return rc;
    rc=rntfs_fx_native_runs(sb,mnt->parser,SWAP_RESERVED,SWAP_RESERVED_SEQ,w->runs[1],&nr[1],w->a,w->b);if(rc)return rc;
    if(!mv_observe(&w->mv,epoch,swap_ranges[0]/B,swap_ranges[1]/B,w->runs[0],nr[0],w->runs[1],nr[1]))return -EUCLEAN;
    if(r->owner==MULTI_EXTRA_ID){
        /* Non-transferable native second file. Its fresh FILE was verified
         * above against all other streams, MFT metadata and allocation bitmap.
         * The independently observed primary layout still travels in its F
         * descriptor so retiring prior primary S records never forgets it. */
        for(i=0;i<r->n;i++){
            u64 a=r->phys[i];
            if((a>=swap_ranges[0]&&a-swap_ranges[0]<SWAP_BYTES)||
               (a>=swap_ranges[1]&&a-swap_ranges[1]<SWAP_BYTES)||
               (a>=SWAP_CTL&&a-SWAP_CTL<CTL_BYTES))return -EUCLEAN;
        }
        return 0;
    }
    for(i=0;i<r->n;i++){
        u64 vcn=r->off/B+i;
        for(j=0;j<nr[1];j++)if(vcn>=w->runs[1][j].vcn && vcn-w->runs[1][j].vcn<w->runs[1][j].n){
            scratch[i]=(w->runs[1][j].lcn+vcn-w->runs[1][j].vcn)*B;break;
        }
        if(j==nr[1])return -EUCLEAN;
    }
    if(!mv_match_span(&w->mv,epoch,r->off/B,r->n,r->phys,scratch))return -EUCLEAN;
    return 0;
}
static void fx_header(u8 *out,struct typed_work *w,const struct fx_range *r,u64 seq,u64 attempt,u64 epoch)
{
    u32 i;
    memset(out,0,B);memcpy(out,"RNMFF007",8);memcpy(out+8,swap_cookie,32);
    put_unaligned_le32(7,out+40);put_unaligned_le32(2,out+44);
    put_unaligned_le64(seq,out+48);put_unaligned_le64(attempt,out+56);put_unaligned_le64(epoch,out+64);
    put_unaligned_le64(r->owner,out+72);put_unaligned_le16(r->owner_seq,out+80);
    put_unaligned_le32(r->n,out+84);put_unaligned_le64(r->off,out+88);put_unaligned_le64((u64)r->n*B,out+96);
    /* The F record must survive retirement of every preceding S slot. The
     * surrounding descriptor also binds cookie, owner/sequence and epoch. */
    memcpy(out+256,w->mv.target_side,MV_MASK_BYTES);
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
    at=desc_at(s->attempt);rc=rntfs_read_disk(sb,at,w->desc,B);if(rc)return rc;
    r.owner=get_unaligned_le64(w->desc+72);r.owner_seq=get_unaligned_le16(w->desc+80);
    if(!fx_owner_ok(r.owner,r.owner_seq))return -EUCLEAN;
    r.n=get_unaligned_le32(w->desc+84);r.off=get_unaligned_le64(w->desc+88);
    if(!fx_bounds(r.off,r.n))return -EUCLEAN;
    for(i=1;i<1+2*r.n;i++){rc=rntfs_read_disk(sb,at+i*B,w->desc+i*B,B);if(rc)return rc;}
    if(typed_crc(w->desc,fx_used(&r))!=s->digest)return -EUCLEAN;
    /* The F selector may be the only remaining witness to the current
     * per-VCN layout. Validate its digest/bounds first, then regenerate
     * every owned native FILE group and re-open both actual runlists. */
    memcpy(w->prior,w->desc+256,RMASK);memcpy(w->next,w->prior,RMASK);
    rc=expected(mnt,w,s->old_epoch);if(rc)return rc;
    rc=home_check(sb,w,w->expected_old,w->expected_old,false);if(rc)return rc;
    rc=audit(sb,w,s->old_epoch,w->expected_old);if(rc)return rc;
    rc=guard_check(sb,w,s->state==FIX_ACTIVE,false,clean);if(rc)return rc;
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
    struct fx_range r={.owner=get_unaligned_le64(w->desc+72),.owner_seq=get_unaligned_le16(w->desc+80),.off=get_unaligned_le64(w->desc+88),.n=get_unaligned_le32(w->desc+84)};
    u32 i;int rc;
    if(s->state!=FIX_ACTIVE)return -EUCLEAN;
    rc=fx_plan(sb,w,s->old_epoch,&r);if(rc)return rc;
    if(memcmp(w->mv.target_side,w->desc+256,MV_MASK_BYTES))return -EUCLEAN;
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
