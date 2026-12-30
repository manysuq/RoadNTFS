/* SPDX-License-Identifier: GPL-2.0-only */
/* Exact bounded order-zero read plan, independent of BIO allocation.
 * No range rounding, overlap, physical alias or unrequested expansion. */
#define SRW_MAX 32u
#define SRW_PAGE 4096u
struct srw_plan {
    size_t n;
    u64 logical[SRW_MAX],physical[SRW_MAX];
};
static inline int srw_add(struct srw_plan *p,u64 off,u64 disk,u64 logical,u64 volume)
{
    size_t i;
    if(p->n>=SRW_MAX||logical<SRW_PAGE||volume<SRW_PAGE||
       logical%SRW_PAGE||volume%SRW_PAGE||off%SRW_PAGE||disk%SRW_PAGE||
       off>logical-SRW_PAGE||disk>volume-SRW_PAGE||
       (p->n&&off<p->logical[p->n-1]+SRW_PAGE))return -1;
    for(i=0;i<p->n;i++)if(p->physical[i]==disk)return -1;
    p->logical[p->n]=off;p->physical[p->n]=disk;p->n++;
    return 0;
}
static inline int srw_span(const struct srw_plan *p,size_t *at,size_t *first,size_t *n)
{
    size_t i=*at,end;
    if(p->n>SRW_MAX||i>p->n)return -1;
    if(i==p->n)return 0;
    end=i+1;
    while(end<p->n&&p->physical[end]==p->physical[end-1]+SRW_PAGE)end++;
    *first=i;*n=end-i;*at=end;
    return 1;
}
