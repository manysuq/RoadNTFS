/* SPDX-License-Identifier: GPL-2.0-only
 * Auxiliary exact checksum index. Strict original eager verification is
 * STILL mandatory here: even a valid index alone cannot admit this mount.
 * ls_base is the selected four baseline pages before the D overlay.
 */
#define LX_PATCHES 128u
#define LX_LEAVES 4u
#define LX_PER 1024u
static u64 lx_addr(unsigned int j,unsigned int b)
{
    return SWAP_CTL+(12+2*j+b)*(u64)B;
}
static int lx_restore(struct super_block *sb,struct typed_work *w,const struct ss_rec *d)
{
    struct rntfs_sb *m=sb->s_fs_info;unsigned int j,k,n=0;int rc;
    if(m->ls_base||!m->sp_crc||d->lx_count>LX_PATCHES||d->lx_bank>=16)return -EUCLEAN;
    m->ls_base=kvcalloc(LX_LEAVES*LX_PER,sizeof(__le32),GFP_NOFS);
    if(!m->ls_base)return -ENOMEM;
    for(j=0;j<LX_LEAVES;j++){
        __le32 *base=m->ls_base+j*LX_PER;
        rc=rntfs_read_disk(sb,lx_addr(j,(d->lx_bank>>j)&1),(u8 *)base,B);if(rc)return rc;
        if(typed_crc((u8 *)base,B)!=d->lx_root[j])return -EUCLEAN;
        for(k=0;k<LX_PER;k++){
            unsigned int v=j*LX_PER+k;__le32 c=base[k];
            if(n<d->lx_count&&d->lx_v[n]==v){c=cpu_to_le32(d->lx_c[n++]);if(c==base[k])return -EUCLEAN;}
            if(m->sp_crc[v]!=c)return -EUCLEAN;
        }
    }
    if(n!=d->lx_count||typed_crc((u8 *)m->sp_crc,LX_LEAVES*B)!=d->lx_sum||
       (d->gen&&d->lx_sum!=d->whole))return -EUCLEAN;
    m->ls_bank=d->lx_bank;memcpy(m->ls_root,d->lx_root,sizeof(m->ls_root));
    pr_info("LEAF_STRICT_COLD epoch=%llu index_pages=4 data_pages=4096 patches=%u\n",d->gen,n);
    return 0;
}
static int lx_plan(struct rntfs_sb *m,struct typed_work *w,struct ss_rec *d)
{
    unsigned int j,k,by[LX_LEAVES]={},count=0;
    if(!m->ls_base||m->ls_bank>=16||!m->sp_crc)return -EUCLEAN;
    w->lx_folds=0;d->lx_bank=m->ls_bank;memcpy(d->lx_root,m->ls_root,sizeof(d->lx_root));
    for(k=0;k<LX_LEAVES*LX_PER;k++)if(m->ls_base[k]!=w->sp_next[k]){by[k/LX_PER]++;count++;}
    while(count>LX_PATCHES){
        unsigned int best=0;
        for(j=1;j<LX_LEAVES;j++)if(by[j]>by[best])best=j;
        if(!by[best]||(w->lx_folds&BIT(best)))return -EUCLEAN;
        count-=by[best];by[best]=0;w->lx_folds|=BIT(best);d->lx_bank^=BIT(best);
        d->lx_root[best]=typed_crc((u8 *)(w->sp_next+best*LX_PER),B);
    }
    d->lx_count=0;d->lx_sum=typed_crc((u8 *)w->sp_next,LX_LEAVES*B);
    for(j=0;j<LX_LEAVES;j++)if(!(w->lx_folds&BIT(j)))for(k=0;k<LX_PER;k++){
        unsigned int v=j*LX_PER+k;
        if(m->ls_base[v]!=w->sp_next[v]){
            if(d->lx_count>=LX_PATCHES)return -EUCLEAN;
            d->lx_v[d->lx_count]=v;d->lx_c[d->lx_count++]=le32_to_cpu(w->sp_next[v]);
        }
    }
    return d->lx_count==count?0:-EUCLEAN;
}
static int lx_stage(struct super_block *sb,struct typed_work *w,const struct ss_rec *d)
{
    struct rntfs_sb *m=sb->s_fs_info;unsigned int j;int rc;
    if((m->ls_bank^d->lx_bank)!=w->lx_folds)return -EUCLEAN;
    for(j=0;j<LX_LEAVES;j++)if(w->lx_folds&BIT(j)){
        rc=rntfs_write_disk_raw(sb,lx_addr(j,(d->lx_bank>>j)&1),(u8 *)(w->sp_next+j*LX_PER),B);
        if(rc)return rc;
    }
    return 0; /* caller fences the selected staged leaves together with DATA. */
}
static void lx_adopt(struct rntfs_sb *m,struct typed_work *w,const struct ss_rec *d)
{
    unsigned int j;
    for(j=0;j<LX_LEAVES;j++)if(w->lx_folds&BIT(j))memcpy(m->ls_base+j*LX_PER,w->sp_next+j*LX_PER,B);
    m->ls_bank=d->lx_bank;memcpy(m->ls_root,d->lx_root,sizeof(m->ls_root));
    pr_info("LEAF_STRICT_ACK epoch=%llu folds=%u patches=%u\n",d->gen,hweight8(w->lx_folds),d->lx_count);
}
