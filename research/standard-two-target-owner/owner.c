/* SPDX-License-Identifier: GPL-2.0-only */
#include "owner.h"
#include <string.h>
static int sorted(const uint32_t *p,size_t n,uint32_t limit)
{
    size_t i;
    for(i=0;i<n;++i)if(p[i]>=limit||(i&&p[i-1]>=p[i]))return 0;
    return 1;
}
static int has(const uint32_t *p,size_t n,uint32_t k)
{
    size_t i;for(i=0;i<n;i++)if(p[i]==k)return 1;return 0;
}
static int allocation(const struct facts *f,uint32_t l,uint64_t ino,uint32_t ty,uint32_t id,uint32_t name)
{
    const struct allocation *a;
    if(l>=f->count||ino>UINT32_MAX)return 0;
    a=&f->alloc[l];
    return a->used==1&&a->ino==ino&&a->type==ty&&a->name==name&&
        (id==UINT32_MAX||a->id==id);
}
static int eq_target(const struct target *a,const struct target *b)
{
    size_t i;
    if(a->ino!=b->ino||a->seq!=b->seq||a->parent!=b->parent||
       a->parent_seq!=b->parent_seq||a->bytes!=b->bytes||
       a->file_group!=b->file_group||a->parent_group!=b->parent_group||
       a->leaf!=b->leaf||a->root_leaf!=b->root_leaf||
       a->data_id!=b->data_id||a->leaf_id!=b->leaf_id||
       a->nruns!=b->nruns||a->nreads!=b->nreads||
       a->nruns>RUNS||a->nreads>READS)return 0;
    for(i=0;i<a->nruns;i++)if(a->runs[i].vcn!=b->runs[i].vcn||
       a->runs[i].lcn!=b->runs[i].lcn||a->runs[i].n!=b->runs[i].n)return 0;
    for(i=0;i<a->nreads;i++)if(a->reads[i]!=b->reads[i])return 0;
    return 1;
}
static int eq_grant(const struct grant *a,const struct grant *b)
{
    size_t i;
    if(a->magic!=b->magic||a->version!=b->version||a->flags!=b->flags||
       a->reserved!=b->reserved||a->clusters!=b->clusters||
       a->cluster_size!=b->cluster_size||a->record_size!=b->record_size||
       a->volume_serial!=b->volume_serial||a->targets!=b->targets||
       a->ncommon!=b->ncommon||a->ncommon>READS||
       a->guard[0]!=b->guard[0]||a->guard[1]!=b->guard[1])return 0;
    for(i=0;i<a->ncommon;i++)if(a->common[i]!=b->common[i])return 0;
    for(i=0;i<N;i++)if(!eq_target(&a->t[i],&b->t[i]))return 0;
    return 1;
}
static int in_data(const struct target *t,uint32_t l)
{
    size_t i;for(i=0;i<t->nruns;i++)
        if(l>=t->runs[i].lcn&&l-t->runs[i].lcn<t->runs[i].n)return 1;
    return 0;
}
static int physical(const struct target *t,uint32_t v,uint32_t *l)
{
    size_t i;for(i=0;i<t->nruns;i++){
        const struct run *r=&t->runs[i];
        if(v>=r->vcn&&v-r->vcn<r->n){*l=r->lcn+v-r->vcn;return 1;}
    }return 0;
}
static int target_shape(const struct grant *g,const struct facts *f,unsigned t)
{
    const struct target *a=&g->t[t];size_t i,j;uint32_t p=0,k;
    if(a->ino<16||a->ino>UINT32_MAX||a->parent<16||a->parent>UINT32_MAX||
       a->ino==a->parent||!a->seq||a->seq>UINT16_MAX||!a->parent_seq||
       a->parent_seq>UINT16_MAX||a->bytes!=(uint64_t)PAGES*P||
       !a->nruns||a->nruns>RUNS||!a->nreads||a->nreads>READS||
       !sorted(a->reads,a->nreads,g->clusters)||
       a->file_group==a->parent_group||a->file_group==a->leaf||
       a->parent_group==a->leaf||a->root_leaf==a->leaf||
       !allocation(f,a->file_group,0,0x80,UINT32_MAX,0)||
       !allocation(f,a->parent_group,0,0x80,UINT32_MAX,0)||
       !allocation(f,a->leaf,a->parent,0xa0,a->leaf_id,1)||
       !allocation(f,a->root_leaf,5,0xa0,UINT32_MAX,1)||
       !has(g->common,g->ncommon,a->root_leaf))return INVALID;
    for(i=0;i<g->ncommon;i++)if(!has(a->reads,a->nreads,g->common[i]))return INVALID;
    if(!has(a->reads,a->nreads,a->file_group)||!has(a->reads,a->nreads,a->parent_group)||
       !has(a->reads,a->nreads,a->leaf))return INVALID;
    for(i=0;i<a->nreads;i++){
        k=a->reads[i];if(k!=a->file_group&&k!=a->parent_group&&k!=a->leaf&&
           !has(g->common,g->ncommon,k))return INVALID;
    }
    for(i=0;i<a->nruns;i++){
        const struct run *r=&a->runs[i];
        if(!r->n||r->vcn!=p||r->n>PAGES-p||r->lcn>=g->clusters||
           r->n>g->clusters-r->lcn)return INVALID;
        for(j=0;j<i;j++){
            const struct run *z=&a->runs[j];
            if(r->lcn<z->lcn+z->n&&z->lcn<r->lcn+r->n)return CONFLICT;
        }
        for(k=0;k<r->n;k++){
            uint32_t l=r->lcn+k;
            if(!allocation(f,l,a->ino,0x80,a->data_id,0))return MISMATCH;
            if(has(a->reads,a->nreads,l)||l==g->guard[0]||l==g->guard[1])return CONFLICT;
        }p+=r->n;
    }
    if(p!=PAGES)return INVALID;
    if(a->file_group==g->guard[0]||a->file_group==g->guard[1]||
       a->leaf==g->guard[0]||a->leaf==g->guard[1])return CONFLICT;
    return 0;
}
static int disjoint(const struct target *a,const struct target *b)
{
    size_t i,j;
    if(a->ino==b->ino||a->ino==b->parent||b->ino==a->parent||
       has(b->reads,b->nreads,a->file_group)||has(b->reads,b->nreads,a->leaf)||
       has(a->reads,a->nreads,b->file_group)||has(a->reads,a->nreads,b->leaf))return 0;
    for(i=0;i<a->nreads;i++)if(in_data(b,a->reads[i]))return 0;
    for(i=0;i<b->nreads;i++)if(in_data(a,b->reads[i]))return 0;
    for(i=0;i<a->nruns;i++)for(j=0;j<b->nruns;j++){
        const struct run *x=&a->runs[i],*y=&b->runs[j];
        if(x->lcn<y->lcn+y->n&&y->lcn<x->lcn+x->n)return 0;
    }return 1;
}
static int idx(const struct owner *o,uint32_t l)
{
    size_t i;for(i=0;i<o->count;i++)if(o->pages[i].lcn==l)return (int)i;return -1;
}
static int push(struct owner *o,uint32_t l,uint8_t rd,uint8_t wr,uint8_t role)
{
    struct page *p;int k=idx(o,l);
    if(k<0){
        if(o->count>=UNION)return INVALID;
        k=(int)o->count++;o->pages[k].lcn=l;
    }
    p=&o->pages[k];p->readers|=rd;
    if(wr){
        if(p->writer&&(p->writer!=wr||p->role!=role))return CONFLICT;
        p->writer=wr;p->role=role;
    }return 0;
}
static int exact(struct read r,uint32_t l,const uint8_t *p)
{
    uint8_t b[P];return r.fn&&r.fn(r.ctx,l,b)==0&&!memcmp(b,p,P);
}
static int all_current(const struct owner *o,struct read r)
{
    size_t i;for(i=0;i<o->count;i++)if(!exact(r,o->pages[i].lcn,o->pages[i].bytes))return 0;
    return 1;
}
int admit(struct owner *o,const struct grant *g,const struct facts *f,struct read observed,struct read reference)
{
    unsigned t;size_t i;int rc,a,b;
    if(!o)return INVALID;
    /* Initializer only: fresh EMPTY object; never reset an accepted or failed owner. */
    if(o->state!=EMPTY||o->count||o->last_token||o->active.token)return BUSY;
    if(!g||!f||!f->alloc||!observed.fn||!reference.fn||
       g->magic!=MAGIC||g->version!=VERSION||g->flags||g->reserved||
       g->clusters!=VOLUME||f->count!=g->clusters||g->cluster_size!=P||
       g->record_size!=R||g->targets!=N||!g->volume_serial||!g->ncommon||
       g->ncommon>READS||!sorted(g->common,g->ncommon,g->clusters)||
       g->guard[0]==g->guard[1]||!allocation(f,g->guard[0],0,0x80,UINT32_MAX,0)||
       !allocation(f,g->guard[1],1,0x80,UINT32_MAX,0))return INVALID;
    if(!eq_grant(g,&f->shape))return MISMATCH;
    for(t=0;t<N;t++)if((rc=target_shape(g,f,t)))return rc;
    if(!disjoint(&g->t[0],&g->t[1]))return CONFLICT;
    for(t=0;t<N;t++){
        const struct target *z=&g->t[t];uint8_t mask=(uint8_t)(1U<<t);
        for(i=0;i<z->nreads;i++)if((rc=push(o,z->reads[i],mask,0,0)))goto bad;
        if((rc=push(o,z->file_group,mask,mask,1))||
           (rc=push(o,z->leaf,mask,mask,2)))goto bad;
    }
    for(i=0;i<2;i++)if((rc=push(o,g->guard[i],0,4,3)))goto bad;
    for(i=0;i<o->count;i++){
        struct page *p=&o->pages[i];
        if((p->writer==1&&(p->readers&2))||(p->writer==2&&(p->readers&1))){
            rc=CONFLICT;goto bad;
        }
        if(observed.fn(observed.ctx,p->lcn,p->bytes)||!exact(reference,p->lcn,p->bytes)){
            rc=MISMATCH;goto bad;
        }
    }
    a=idx(o,g->guard[0]);b=idx(o,g->guard[1]);
    if(a<0||b<0||memcmp(o->pages[a].bytes,o->pages[b].bytes,P)){rc=MISMATCH;goto bad;}
    o->grant=*g;o->state=READY;return 0;
bad:
    memset(o,0,sizeof(*o));return rc;
}
void poison(struct owner *o)
{
    if(o){o->state=FAILED;memset(&o->active,0,sizeof(o->active));}
}
static int ready(const struct owner *o)
{
    return o&&(o->state==READY||o->state==DIRTY_READY);
}
static int local_ok(const struct owner *o,unsigned t,uint64_t p)
{
    return ready(o)&&t<N&&p&&o->local[t].pin==p;
}
int pin(struct owner *o,uint64_t ino,uint32_t seq,uint64_t bytes,uint64_t p,unsigned *target)
{
    unsigned t;
    if(!ready(o))return ERROR;
    if(o->active.token)return BUSY;
    if(!p||!target)return INVALID;
    for(t=0;t<N;t++)if(o->grant.t[t].ino==ino){
        struct local *l=&o->local[t];
        if(seq!=o->grant.t[t].seq||bytes!=o->grant.t[t].bytes||
           (l->pin&&l->pin!=p)||o->local[1-t].pin==p){
            poison(o);return MISMATCH;
        }
        l->pin=p;*target=t;return 0;
    }return UNSUPPORTED;
}
int map(struct owner *o,unsigned t,uint64_t p,uint32_t v,uint32_t l)
{
    uint32_t expected;
    if(!ready(o))return ERROR;
    if(!local_ok(o,t,p)){poison(o);return MISMATCH;}
    if(!physical(&o->grant.t[t],v,&expected)||expected!=l){
        poison(o);return MISMATCH;
    }return 0;
}
int mark(struct owner *o,unsigned t,uint64_t p,uint64_t ticks,uint32_t first,uint32_t n)
{
    struct local *l;uint32_t i;
    if(!ready(o))return ERROR;
    if(!local_ok(o,t,p)){poison(o);return MISMATCH;}
    if(o->active.token)return BUSY;
    l=&o->local[t];
    if(!ticks||!n||first>=PAGES||n>PAGES-first||l->last_rank==UINT64_MAX)return INVALID;
    ++l->last_rank;
    for(i=first;i<first+n;i++)l->mark[i]=(struct stamp){l->last_rank,ticks};
    return 0;
}
static int drained(const struct owner *o)
{
    unsigned t;size_t i;
    for(t=0;t<N;t++)for(i=0;i<PAGES;i++)if(o->local[t].mark[i].rank)return 0;
    return 1;
}
static int fail(struct owner *o,int rc){poison(o);return rc;}
int prepare(struct owner *o,unsigned phase,unsigned target,uint64_t pin,
            const uint32_t *batch,size_t n,const struct pair *candidate,
            const struct pair *shadow,struct read observed,uint64_t *token)
{
    struct pending *p;uint32_t out[2];size_t i;int z;uint64_t rank=0,ticks=0;
    if(!ready(o))return ERROR;
    if(o->active.token)return BUSY;
    if(!token||!candidate||!shadow)return INVALID;
    if(phase==TIMES){
        const struct target *t;const struct local *l;
        if(o->state!=DIRTY_READY)return INVALID;
        if(!local_ok(o,target,pin))return fail(o,MISMATCH);
        if(!batch||!n||n>PAGES||!sorted(batch,n,PAGES))return INVALID;
        t=&o->grant.t[target];l=&o->local[target];
        for(i=0;i<n;i++){
            struct stamp s=l->mark[batch[i]];
            if(!s.rank||!s.ticks)return fail(o,MISMATCH);
            if(s.rank>rank){rank=s.rank;ticks=s.ticks;}
        }
        if(rank<l->published_rank){rank=l->published_rank;ticks=l->published_ticks;}
        out[0]=t->file_group;out[1]=t->leaf;
    }else{
        if(target!=N||pin||batch||n||
           !((phase==DIRTY&&o->state==READY)||
             (phase==CLEAN&&o->state==DIRTY_READY&&drained(o))))return INVALID;
        out[0]=o->grant.guard[0];out[1]=o->grant.guard[1];
    }
    if(o->last_token==UINT64_MAX||!all_current(o,observed)||
       candidate->phase!=phase||shadow->phase!=phase||
       candidate->target!=target||shadow->target!=target||
       candidate->rank!=rank||shadow->rank!=rank||
       candidate->ticks!=ticks||shadow->ticks!=ticks)return fail(o,MISMATCH);
    p=&o->active;
    /* Check both destinations and independent candidate shadow before lease. */
    for(i=0;i<2;i++){
        z=idx(o,out[i]);
        if(z<0||candidate->lcn[i]!=out[i]||shadow->lcn[i]!=out[i]||
           o->pages[z].writer!=(phase==TIMES?(1U<<target):4U)||
           o->pages[z].role!=(phase==TIMES?(i==0?1:2):3)||
           !memcmp(candidate->after[i],o->pages[z].bytes,P)||
           memcmp(candidate->after[i],shadow->after[i],P))return fail(o,MISMATCH);
        p->index[i]=(uint32_t)z;
    }
    if(phase!=TIMES&&memcmp(candidate->after[0],candidate->after[1],P))return fail(o,MISMATCH);
    p->phase=phase;p->target=target;p->pin=pin;p->rank=rank;p->ticks=ticks;
    p->count=(uint32_t)n;if(n)memcpy(p->batch,batch,n*sizeof(*batch));
    p->pair=*candidate;p->token=++o->last_token;*token=p->token;return 0;
}
int publish(struct owner *o,unsigned phase,unsigned target,uint64_t pin,
            uint64_t token,struct checked c,struct read observed)
{
    struct pending *p;size_t i;struct local *l=NULL;
    if(!ready(o))return ERROR;
    p=&o->active;
    if(!token||token!=p->token||phase!=p->phase||target!=p->target||pin!=p->pin||
       c.members!=2||c.completed!=2||c.predecessor!=1||c.fence!=1||
       c.readback!=1||c.errseq!=1)return fail(o,MISMATCH);
    if(phase==TIMES){
        if(!local_ok(o,target,pin)||!p->rank||!p->ticks)return fail(o,MISMATCH);
        l=&o->local[target];
    }
    /* Full exact union in host proof (stricter than real paired post check).
     * Validate everything before privately publishing either successor. */
    for(i=0;i<o->count;i++){
        const uint8_t *b=o->pages[i].bytes;
        if(i==p->index[0])b=p->pair.after[0];
        else if(i==p->index[1])b=p->pair.after[1];
        if(!exact(observed,o->pages[i].lcn,b))return fail(o,MISMATCH);
    }
    if(l)for(i=0;i<p->count;i++){
        struct stamp s=l->mark[p->batch[i]];
        if(!s.rank||s.rank>p->rank||!s.ticks)return fail(o,MISMATCH);
    }
    for(i=0;i<2;i++)memcpy(o->pages[p->index[i]].bytes,p->pair.after[i],P);
    if(l){
        for(i=0;i<p->count;i++)l->mark[p->batch[i]]=(struct stamp){0};
        l->published_rank=p->rank;l->published_ticks=p->ticks;
    }else if(phase==DIRTY)o->state=DIRTY_READY;
    else if(phase==CLEAN){
        o->state=CLOSED;for(i=0;i<N;i++)o->local[i].pin=0;
    }
    memset(p,0,sizeof(*p));return 0;
}
