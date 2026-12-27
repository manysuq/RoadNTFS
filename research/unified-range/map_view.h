/* SPDX-License-Identifier: GPL-2.0-only
 * Shared positive-layout contract for the typed-ledger research fixtures.
 * Units are 4096-byte CLUSTERS here; disk offsets in the driver use BYTES.
 * No disk I/O, allocation, persisted addresses, or mutable global state.
 */
#define MV_PAGES 4096U
#define MV_MASK_BYTES (MV_PAGES/8U)
#define MV_BLOCK 4096U
struct mv_run {u64 vcn,lcn,n;};
struct mv_view {u64 epoch,lcn[2];u8 target_side[MV_MASK_BYTES];};
static unsigned mv_side(const struct mv_view *v,unsigned i)
{
    return (v->target_side[i/8]>>(i%8))&1U;
}
static bool mv_anchors(u64 a,u64 b)
{
    const u64 max=((~(u64)0)/MV_BLOCK)-MV_PAGES;
    return a>0&&b>0&&a<=max&&b<=max&&(a+MV_PAGES<=b||b+MV_PAGES<=a);
}
static bool mv_fold_file(const struct mv_run *runs,unsigned nr,struct mv_view *v,unsigned file)
{
    unsigned next=0,r;
    if(!nr||nr>MV_PAGES||file>1)return false;
    for(r=0;r<nr;r++){
        const struct mv_run *p=&runs[r];unsigned side,j;
        if(!p->n||p->n>MV_PAGES-next||p->vcn!=next)return false;
        if(p->lcn==v->lcn[0]+next)side=0;
        else if(p->lcn==v->lcn[1]+next)side=1;
        else return false;
        for(j=0;j<p->n;j++){
            unsigned i=next+j;
            if(file==0){
                if(side)v->target_side[i/8]|=(u8)(1U<<(i%8));
            }else if(mv_side(v,i)==side)return false;
        }
        next+=(unsigned)p->n;
    }
    return next==MV_PAGES;
}
/* 'out' is scratch until success. Caller still owes the native identity,
 * FILE sequence, $Bitmap and no-third-owner audit. Epoch is supplied by the
 * selected typed transaction; it is NEVER reconstructed from this mask. */
static bool mv_observe(struct mv_view *out,u64 epoch,u64 a,u64 b,
                       const struct mv_run *t,unsigned nt,
                       const struct mv_run *s,unsigned ns)
{
    if(!mv_anchors(a,b)||!t||!s)return false;
    out->epoch=epoch;out->lcn[0]=a;out->lcn[1]=b;
    memset(out->target_side,0,MV_MASK_BYTES);
    return mv_fold_file(t,nt,out,0)&&mv_fold_file(s,ns,out,1);
}
/* Every planned F address comes from reparsing live FILE DATA. Compare
 * both sides against the view for every VCN, not just first/last page. */
static bool mv_match_span(const struct mv_view *v,u64 epoch,unsigned first,unsigned n,
                          const u64 *target_bytes,const u64 *scratch_bytes)
{
    unsigned j;
    if(!v||!target_bytes||!scratch_bytes||!n||first>=MV_PAGES||n>MV_PAGES-first||
       epoch!=v->epoch||!mv_anchors(v->lcn[0],v->lcn[1]))return false;
    for(j=0;j<n;j++){
        unsigned i=first+j,x=mv_side(v,i);
        if(target_bytes[j]!=(v->lcn[x]+i)*MV_BLOCK||
           scratch_bytes[j]!=(v->lcn[x^1U]+i)*MV_BLOCK)return false;
    }
    return true;
}
