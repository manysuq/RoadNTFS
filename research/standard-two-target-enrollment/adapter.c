/* SPDX-License-Identifier: GPL-2.0-only */
/* Same pure adapter in host and future kernel. Caller holds original mount
 * write_lock and the existing inode/WB ordering. No I/O, no ACK, no sink. */
#include "st2_ffi.h"
struct st2_vfile {struct st2_origin origin;const void *pin,*cached;size_t cache_len;u64 rank;struct st2_stamp *mark;};
struct st2_adapter {void *owner;size_t size;const void *parser;struct st2_vfile t[ST2_N];int failed;};
size_t st2_adapter_size(void){return sizeof(struct st2_adapter);}
size_t st2_stamps_size(void){return ST2_PAGES*sizeof(struct st2_stamp);}
static int fail(struct st2_adapter *a,int rc){a->failed=1;return rc?rc:-EIO;}
/* Kernel and host only supported 64-bit C ABI. Nonwrapping byte ranges. */
static int overlap(const void *p,size_t n,const void *q,size_t m){
    unsigned long a=(unsigned long)p,b=(unsigned long)q,z=~0UL;
    return !n||!m||n>z-a||m>z-b||(a<b+m&&b<a+n);
}
static int workspace(struct st2_adapter *a,const void *p,size_t n,size_t align){
    if(rntfs_st2_workspace_ok(a->owner,a->size,p,n,align)||overlap(p,n,a,sizeof(*a)))return -EUCLEAN;
    for(size_t t=0;t<ST2_N;t++)if(overlap(p,n,a->t[t].mark,st2_stamps_size()))return -EUCLEAN;
    return 0;
}
int st2_adapter_init(struct st2_adapter *a,void *owner,size_t n,const void *parser,struct st2_stamp *m0,struct st2_stamp *m1)
{
    size_t i;
    if(!a||!owner||!n||!parser||!m0||!m1||m0==m1)return -EINVAL;
    if(rntfs_st2_workspace_ok(owner,n,(const u8*)a,sizeof(*a),_Alignof(struct st2_adapter))||
       rntfs_st2_workspace_ok(owner,n,(const u8*)m0,st2_stamps_size(),_Alignof(struct st2_stamp))||
       rntfs_st2_workspace_ok(owner,n,(const u8*)m1,st2_stamps_size(),_Alignof(struct st2_stamp))||
       overlap(a,sizeof(*a),m0,st2_stamps_size())||overlap(a,sizeof(*a),m1,st2_stamps_size())||
       overlap(m0,st2_stamps_size(),m1,st2_stamps_size())||a->owner)return -EUCLEAN;
    memset(a,0,sizeof(*a));a->owner=owner;a->size=n;a->parser=parser;
    a->t[0].mark=m0;a->t[1].mark=m1;
    for(i=0;i<ST2_N;i++){
        struct st2_vfile *v=&a->t[i];
        if(rntfs_st2_origin(owner,n,i,&v->origin)||v->origin.bytes!=(u64)ST2_PAGES*ST2_P||
           !v->origin.count||v->origin.count>ST2_RUNS)return fail(a,-EUCLEAN);
        memset(v->mark,0,st2_stamps_size());
    }
    return 0;
}
static int st2_piece(struct st2_adapter *a,size_t t,const void *pin,u64 off,u64 *p)
{
    struct st2_vfile *v;u64 left=0;int rc;
    if(a->failed||t>=ST2_N||!pin)return -EIO;
    v=&a->t[t];if(v->pin!=pin||off%ST2_P||off>=v->origin.bytes)return fail(a,-EUCLEAN);
    rc=rntfs_st2_map(a->owner,a->size,t,a->parser,v->cached,v->cache_len,v->origin.id,v->origin.seq,off,p,&left);
    if(rc||left<ST2_P||left%ST2_P)return fail(a,rc?rc:-EUCLEAN);
    return 0;
}
/* Requires live VFS inode reference and corresponding qualified immutable
 * cached parser. Caller supplies igrab, i_generation, regular/one-link,
 * initialized nonresident FILE checks and typed_epoch=0. Host passes actual
 * parser-cache object identity as a mock pin; kernel is not enabled. */
int st2_pin(struct st2_adapter *a,size_t t,const void *pin,const void *cached,size_t cache_len,u64 ino,u16 seq,u64 size)
{
    struct st2_vfile *v;u64 off,p;
    if(!a||a->failed||t>=ST2_N||!pin||!cached||!cache_len)return -EINVAL;
    v=&a->t[t];
    if(ino!=v->origin.id||seq!=v->origin.seq||size!=v->origin.bytes||
       (v->pin&&(v->pin!=pin||v->cached!=cached))||a->t[1-t].pin==pin||a->t[1-t].cached==cached)return fail(a,-EUCLEAN);
    v->pin=pin;v->cached=cached;v->cache_len=cache_len;
    /* Compare every page from the actual old cached parser to the enrolled
     * independent immutable origin. Never derive DATA addresses from a claim. */
    for(off=0;off<size;off+=ST2_P)if(st2_piece(a,t,pin,off,&p))return fail(a,-EUCLEAN);
    return 0;
}
int st2_mark(struct st2_adapter *a,size_t t,const void *pin,u64 ticks,u32 first,u32 count)
{
    struct st2_vfile *v;u32 j;
    if(!a||a->failed||t>=ST2_N||!ticks||!count||first>=ST2_PAGES||count>ST2_PAGES-first)return -EINVAL;
    v=&a->t[t];if(v->pin!=pin||!pin||v->rank==~(u64)0||
       rntfs_st2_workspace_ok(a->owner,a->size,(const u8*)a,sizeof(*a),_Alignof(struct st2_adapter)))return fail(a,-EUCLEAN);
    v->rank++;
    for(j=first;j<first+count;j++)v->mark[j]=(struct st2_stamp){v->rank,ticks};
    return 0;
}
/* Checked read-only plan and exact selected batch stamp. No submission. */
int st2_plan(struct st2_adapter *a,size_t t,const void *pin,const u32 *pages,size_t n,u64 *physical,struct st2_stamp *batch)
{
    struct st2_vfile *v;size_t i;struct st2_stamp best={0,0};
    if(!a||a->failed||t>=ST2_N||!pages||!physical||!batch||!n||n>ST2_PAGES)return -EINVAL;
    if(workspace(a,pages,n*sizeof(*pages),_Alignof(u32))||workspace(a,physical,n*sizeof(*physical),_Alignof(u64))||
       workspace(a,batch,sizeof(*batch),_Alignof(struct st2_stamp))||overlap(pages,n*sizeof(*pages),physical,n*sizeof(*physical))||
       overlap(pages,n*sizeof(*pages),batch,sizeof(*batch))||overlap(physical,n*sizeof(*physical),batch,sizeof(*batch)))return fail(a,-EUCLEAN);
    v=&a->t[t];
    for(i=0;i<n;i++){
        u32 j=pages[i];struct st2_stamp s;
        if(j>=ST2_PAGES||(i&&pages[i-1]>=j))return fail(a,-EUCLEAN);
        s=v->mark[j];if(!s.rank||!s.ticks||st2_piece(a,t,pin,(u64)j*ST2_P,&physical[i]))return fail(a,-EUCLEAN);
        if(s.rank>best.rank)best=s;
    }
    *batch=best;return 0;
}
#ifdef ST2_HOST
/* Host-only state retirement after the independent private model proof. No
 * corresponding runtime retirement function or device ACK exists here. */
int st2_retire_model(struct st2_adapter *a,size_t t,const u32 *pages,size_t n,u64 rank)
{
    size_t i;
    if(!a||a->failed||t>=ST2_N||!pages||!n)return -EINVAL;
    for(i=0;i<n;i++)if(pages[i]>=ST2_PAGES||!a->t[t].mark[pages[i]].rank||a->t[t].mark[pages[i]].rank>rank)return fail(a,-EUCLEAN);
    for(i=0;i<n;i++)a->t[t].mark[pages[i]]=(struct st2_stamp){0,0};
    return 0;
}
#endif
