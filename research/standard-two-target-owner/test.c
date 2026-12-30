/* SPDX-License-Identifier: GPL-2.0-only */
#define _POSIX_C_SOURCE 200809L
#include "owner.h"
#include <assert.h>
#include <inttypes.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
struct cp {uint32_t lcn;uint8_t b[P];};
struct cache {size_t n;int fail;struct cp p[UNION];};
struct lab {struct owner *o;struct cache *live,*oracle;struct local model[N];};
static unsigned cases;
#define CHECK(x) do { if(!(x)){fprintf(stderr,"%s:%d: %s\n",__FILE__,__LINE__,#x);abort();} } while(0)
static void *zalloc(size_t n){void *p=calloc(1,n);CHECK(p);return p;}
static uint32_t u32(FILE *f){uint32_t x;CHECK(fscanf(f,"%" SCNu32,&x)==1);return x;}
static uint64_t u64(FILE *f){uint64_t x;CHECK(fscanf(f,"%" SCNu64,&x)==1);return x;}
static void load_shape(struct facts *f,struct allocation *a,const char *path)
{
    FILE *s=fopen(path,"r");struct grant *g=&f->shape;uint32_t i,j,n,l;
    CHECK(s);g->magic=MAGIC;g->version=VERSION;g->clusters=VOLUME;
    g->cluster_size=P;g->record_size=R;g->targets=N;
    g->volume_serial=u64(s);g->ncommon=u32(s);CHECK(g->ncommon<=READS);
    g->guard[0]=u32(s);g->guard[1]=u32(s);
    for(i=0;i<g->ncommon;i++)g->common[i]=u32(s);
    for(i=0;i<N;i++){
        struct target *t=&g->t[i];
        t->ino=u64(s);t->parent=u64(s);t->bytes=u64(s);
        t->seq=u32(s);t->parent_seq=u32(s);t->file_group=u32(s);
        t->parent_group=u32(s);t->leaf=u32(s);t->root_leaf=u32(s);
        t->data_id=u32(s);t->leaf_id=u32(s);t->nruns=u32(s);t->nreads=u32(s);
        CHECK(t->nruns<=RUNS&&t->nreads<=READS);
        for(j=0;j<t->nruns;j++){t->runs[j].vcn=u32(s);t->runs[j].lcn=u32(s);t->runs[j].n=u32(s);}
        for(j=0;j<t->nreads;j++)t->reads[j]=u32(s);
    }
    n=u32(s);CHECK(n==8835);
    for(i=0;i<n;i++){
        l=u32(s);CHECK(l<VOLUME&&!a[l].used);a[l].ino=u32(s);
        a[l].type=u32(s);a[l].id=u32(s);a[l].name=u32(s);a[l].used=1;
    }
    CHECK(fscanf(s,"%" SCNu32,&l)==EOF);CHECK(fclose(s)==0);f->alloc=a;f->count=VOLUME;
}
static uint32_t le(FILE *f)
{
    uint8_t b[4];CHECK(fread(b,1,4,f)==4);
    return (uint32_t)b[0]|((uint32_t)b[1]<<8)|((uint32_t)b[2]<<16)|((uint32_t)b[3]<<24);
}
static void load_cache(struct cache *l,struct cache *r,const char *image,const char *ref)
{
    FILE *f=fopen(image,"rb"),*s=fopen(ref,"rb");struct stat st,ls;size_t i;uint32_t x;
    CHECK(f&&s&&fstat(fileno(f),&st)==0&&lstat(image,&ls)==0&&
          S_ISREG(st.st_mode)&&S_ISREG(ls.st_mode)&&st.st_nlink==1&&
          st.st_dev==ls.st_dev&&st.st_ino==ls.st_ino&&st.st_size==128*1024*1024);
    r->n=l->n=le(s);CHECK(r->n<=UNION&&r->n>0);r->fail=l->fail=-1;
    for(i=0;i<r->n;i++){
        x=le(s);CHECK(x<VOLUME&&(!i||r->p[i-1].lcn<x));
        r->p[i].lcn=l->p[i].lcn=x;
        CHECK(fread(r->p[i].b,1,P,s)==P);
        CHECK(fseeko(f,(off_t)x*P,SEEK_SET)==0&&fread(l->p[i].b,1,P,f)==P);
        CHECK(!memcmp(r->p[i].b,l->p[i].b,P));
    }CHECK(fgetc(s)==EOF&&fclose(s)==0&&fclose(f)==0);
}
static uint8_t *find(struct cache *c,uint32_t l)
{
    size_t i;for(i=0;i<c->n;i++)if(c->p[i].lcn==l)return c->p[i].b;return NULL;
}
static int read_page(void *arg,uint32_t l,uint8_t b[P])
{
    struct cache *c=arg;uint8_t *p=find(c,l);
    if(!p||c->fail==(int)l)return -1;
    memcpy(b,p,P);return 0;
}
static struct read reader(struct cache *c){return(struct read){read_page,c};}
static void exact_owner(const struct owner *o,struct cache *c)
{
    size_t i,j;CHECK(o->count==c->n);
    for(i=0;i<o->count;i++){
        uint8_t *p=find(c,o->pages[i].lcn);
        CHECK(p&&!memcmp(p,o->pages[i].bytes,P));
        for(j=0;j<i;j++)CHECK(o->pages[j].lcn!=o->pages[i].lcn);
    }
}
static struct lab duplicate(const struct lab *b)
{
    struct lab a={.o=zalloc(sizeof(*a.o)),.live=zalloc(sizeof(*a.live)),.oracle=zalloc(sizeof(*a.oracle))};
    *a.o=*b->o;*a.live=*b->live;*a.oracle=*b->oracle;memcpy(a.model,b->model,sizeof(a.model));return a;
}
static void destroy(struct lab a){free(a.o);free(a.live);free(a.oracle);}
static uint64_t cookie(unsigned t){return 101+t;}
static void bind_targets(struct lab *a)
{
    unsigned t,x;
    for(t=0;t<N;t++){
        const struct target *z=&a->o->grant.t[t];
        CHECK(pin(a->o,z->ino,z->seq,z->bytes,cookie(t),&x)==0&&x==t);
        a->model[t].pin=cookie(t);
        CHECK(map(a->o,t,cookie(t),0,z->runs[0].lcn)==0);
        CHECK(map(a->o,t,cookie(t),PAGES-1,z->runs[z->nruns-1].lcn+z->runs[z->nruns-1].n-1)==0);
    }
}
static void exact_local(const struct lab *a)
{
    unsigned t;size_t i;
    for(t=0;t<N;t++){
        const struct local *l=&a->o->local[t],*m=&a->model[t];
        CHECK(l->pin==m->pin&&l->last_rank==m->last_rank&&
              l->published_rank==m->published_rank&&l->published_ticks==m->published_ticks);
        for(i=0;i<PAGES;i++)CHECK(l->mark[i].rank==m->mark[i].rank&&l->mark[i].ticks==m->mark[i].ticks);
    }
}
static void record_mark(struct lab *a,unsigned t,uint64_t ticks,uint32_t first,uint32_t n)
{
    struct local *m=&a->model[t];uint32_t i;
    CHECK(mark(a->o,t,cookie(t),ticks,first,n)==0);
    m->last_rank++;
    for(i=first;i<first+n;i++){m->mark[i].rank=m->last_rank;m->mark[i].ticks=ticks;}
    exact_local(a);
}
/* Opaque byte markers for the PRIVATE owner test, NOT valid native
 * timestamp or DIRTY/CLEAN records. Never written into an NTFS image.
 * Candidate comes from observed cache, independent oracle from a separate
 * reference cache and byte-wise construction. Both output groups matter. */
static void pairs(const struct lab *a,unsigned phase,unsigned t,const uint32_t *batch,size_t n,uint8_t nonce,struct pair *c,struct pair *s)
{
    unsigned j;size_t i;
    c->phase=s->phase=phase;c->target=s->target=t;
    c->rank=c->ticks=s->rank=s->ticks=0;
    if(phase==TIMES){
        const struct local *l=&a->o->local[t],*m=&a->model[t];
        c->rank=l->published_rank;c->ticks=l->published_ticks;
        for(i=0;i<n;i++)if(l->mark[batch[i]].rank>c->rank){
            c->rank=l->mark[batch[i]].rank;c->ticks=l->mark[batch[i]].ticks;
        }
        for(i=0;i<n;i++)if(m->mark[batch[i]].rank>s->rank){
            s->rank=m->mark[batch[i]].rank;s->ticks=m->mark[batch[i]].ticks;
        }
        if(s->rank<m->published_rank){s->rank=m->published_rank;s->ticks=m->published_ticks;}
    }
    for(j=0;j<2;j++){
        uint32_t l=phase==TIMES?(j?a->o->grant.t[t].leaf:a->o->grant.t[t].file_group):a->o->grant.guard[j];
        uint8_t *before=find(a->live,l),*oracle=find(a->oracle,l);
        CHECK(before&&oracle&&nonce);
        c->lcn[j]=s->lcn[j]=l;memcpy(c->after[j],before,P);c->after[j][33]^=nonce;
        for(i=0;i<P;i++)s->after[j][i]=oracle[i]^(i==33?nonce:0);
    }
}
static void apply(struct cache *c,const struct pair *p)
{
    unsigned j;for(j=0;j<2;j++){uint8_t *v=find(c,p->lcn[j]);CHECK(v);memcpy(v,p->after[j],P);}
}
static const struct checked good={2,2,1,1,1,1};
static void epoch(struct lab *a,unsigned phase,unsigned t,const uint32_t *batch,size_t n,uint8_t nonce)
{
    struct pair c,s;uint64_t token,p=t<N?cookie(t):0;
    pairs(a,phase,t,batch,n,nonce,&c,&s);
    CHECK(prepare(a->o,phase,t,p,batch,n,&c,&s,reader(a->live),&token)==0);
    CHECK(token==a->o->last_token);
    CHECK(prepare(a->o,phase,t,p,batch,n,&c,&s,reader(a->live),&token)==BUSY);
    exact_owner(a->o,a->oracle);
    apply(a->live,&c);apply(a->oracle,&s);
    CHECK(publish(a->o,phase,t,p,token,good,reader(a->live))==0);
    if(phase==TIMES){
        size_t i;struct local *m=&a->model[t];
        m->published_rank=s.rank;m->published_ticks=s.ticks;
        for(i=0;i<n;i++){m->mark[batch[i]].rank=0;m->mark[batch[i]].ticks=0;}
    }else if(phase==CLEAN){unsigned j;for(j=0;j<N;j++)a->model[j].pin=0;}
    exact_owner(a->o,a->oracle);exact_local(a);++cases;
}
static void reject(struct lab *base,const struct grant *g,const struct facts *f,int expect)
{
    struct owner *o=zalloc(sizeof(*o));
    CHECK(admit(o,g,f,reader(base->live),reader(base->oracle))==expect);
    CHECK(o->state==EMPTY&&!o->count&&!o->active.token);free(o);++cases;
}
static void bad_grants(struct lab *base,const struct facts *f)
{
    struct grant g;struct facts x;uint32_t l=f->shape.t[0].runs[0].lcn;
    struct allocation *alloc=zalloc(sizeof(*alloc)*VOLUME);
    memcpy(alloc,f->alloc,sizeof(*alloc)*VOLUME);
    #define BAD(change,rc) do{g=f->shape;change;reject(base,&g,f,rc);}while(0)
    BAD(g.version++,INVALID);BAD(g.flags=1,INVALID);BAD(g.reserved=1,INVALID);
    BAD(g.targets=1,INVALID);BAD(g.volume_serial^=1,MISMATCH);
    BAD(g.t[0].seq++,MISMATCH);BAD(g.t[1].parent_seq++,MISMATCH);
    BAD(g.t[0].bytes-=P,MISMATCH);BAD(g.t[0].data_id++,MISMATCH);
    BAD(g.t[0].runs[0].lcn++,MISMATCH);BAD(g.t[0].nreads--,MISMATCH);
    BAD(g.t[0].leaf=g.t[1].leaf,MISMATCH);
    BAD(g.t[0].nreads=READS+1,MISMATCH);BAD(g.t[0].nruns=RUNS+1,MISMATCH);
    #undef BAD
    g=f->shape;x=*f;x.alloc=alloc;alloc[l].ino++;
    reject(base,&g,&x,MISMATCH);
    alloc[l]=f->alloc[l];alloc[l].used=0;reject(base,&g,&x,MISMATCH);
    alloc[l]=f->alloc[l];alloc[l].id++;reject(base,&g,&x,MISMATCH);
    free(alloc);
    /* Both fact shape and claim changed: structural gate must catch it. */
    g=f->shape;g.t[0].runs[0].n=PAGES+1;x=*f;x.shape=g;reject(base,&g,&x,INVALID);
    g=f->shape;g.t[0].runs[0].vcn=1;x.shape=g;reject(base,&g,&x,INVALID);
    g=f->shape;g.t[0].reads[0]=g.t[0].reads[1];x.shape=g;reject(base,&g,&x,INVALID);
    g=f->shape;g.t[0].nreads--;x.shape=g;reject(base,&g,&x,INVALID);
    g=f->shape;g.t[1]=g.t[0];x.shape=g;reject(base,&g,&x,CONFLICT);
    g=f->shape;g.guard[0]=g.guard[1];x.shape=g;reject(base,&g,&x,INVALID);
    base->live->fail=(int)g.t[1].leaf;reject(base,&f->shape,f,MISMATCH);base->live->fail=-1;
    find(base->live,f->shape.t[1].leaf)[P-1]^=1;reject(base,&f->shape,f,MISMATCH);
    find(base->live,f->shape.t[1].leaf)[P-1]^=1;
}
static void fail_cases(const struct lab *base)
{
    unsigned k,t;struct lab a;struct pair c,s;uint64_t token;uint32_t b=0;
    for(k=0;k<15;k++){
        struct checked r=good;uint64_t use;
        a=duplicate(base);pairs(&a,TIMES,0,&b,1,9,&c,&s);
        if(k==0)c.lcn[1]=a.o->grant.t[1].leaf;
        if(k==1)s.after[1][P-1]^=1;
        if(k==2)find(a.live,a.o->grant.t[1].parent_group)[P-1]^=1;
        if(k<3){
            CHECK(prepare(a.o,TIMES,0,cookie(0),&b,1,&c,&s,reader(a.live),&token)==MISMATCH);
        }else{
            CHECK(prepare(a.o,TIMES,0,cookie(0),&b,1,&c,&s,reader(a.live),&token)==0);
            CHECK(mark(a.o,1,cookie(1),5,0,1)==BUSY);
            use=token;t=0;
            if(k==3){r.completed=1;memcpy(find(a.live,c.lcn[0]),c.after[0],P);}
            else apply(a.live,&c);
            if(k==4)r.predecessor=0;
            if(k==5)r.fence=0;
            if(k==6)r.readback=0;
            if(k==7)r.errseq=0;
            if(k==8)use--;
            if(k==9)t=1;
            if(k==10)find(a.live,c.lcn[1])[P-1]^=1;
            if(k==11)find(a.live,a.o->grant.t[1].leaf)[P-1]^=1;
            if(k==12)a.live->fail=(int)c.lcn[1];
            if(k==13)r.members=1;
            if(k==14)r.completed=3;
            CHECK(publish(a.o,TIMES,t,cookie(0),use,r,reader(a.live))==MISMATCH);
        }
        CHECK(a.o->state==FAILED&&!a.o->active.token);
        CHECK(a.o->local[0].mark[0].rank==base->o->local[0].mark[0].rank);
        CHECK(a.o->local[1].mark[0].rank==base->o->local[1].mark[0].rank);
        exact_owner(a.o,a.oracle);CHECK(mark(a.o,1,cookie(1),1,0,1)==ERROR);
        CHECK(prepare(a.o,CLEAN,N,0,NULL,0,&c,&s,reader(a.live),&token)==ERROR);
        destroy(a);++cases;
    }
    a=duplicate(base);
    CHECK(map(a.o,1,cookie(1),0,a.o->grant.t[0].runs[0].lcn)==MISMATCH&&a.o->state==FAILED);
    destroy(a);++cases;
    a=duplicate(base);
    CHECK(pin(a.o,a.o->grant.t[0].ino,a.o->grant.t[0].seq+1,a.o->grant.t[0].bytes,cookie(0),&t)==MISMATCH&&a.o->state==FAILED);
    destroy(a);++cases;
    a=duplicate(base);
    CHECK(pin(a.o,a.o->grant.t[0].ino,a.o->grant.t[0].seq,a.o->grant.t[0].bytes,cookie(1),&t)==MISMATCH&&a.o->state==FAILED);
    destroy(a);++cases;
    a=duplicate(base);
    CHECK(map(a.o,0,cookie(1),0,a.o->grant.t[0].runs[0].lcn)==MISMATCH&&a.o->state==FAILED);
    destroy(a);++cases;
    a=duplicate(base);pairs(&a,TIMES,0,&b,1,13,&c,&s);
    CHECK(prepare(a.o,TIMES,0,cookie(1),&b,1,&c,&s,reader(a.live),&token)==MISMATCH&&a.o->state==FAILED);
    destroy(a);++cases;
    a=duplicate(base);pairs(&a,TIMES,0,&b,1,13,&c,&s);c.rank++;s.rank++;
    CHECK(prepare(a.o,TIMES,0,cookie(0),&b,1,&c,&s,reader(a.live),&token)==MISMATCH&&a.o->state==FAILED);
    destroy(a);++cases;
    a=duplicate(base);pairs(&a,TIMES,0,&b,1,13,&c,&s);c.target=1;s.target=1;
    CHECK(prepare(a.o,TIMES,0,cookie(0),&b,1,&c,&s,reader(a.live),&token)==MISMATCH&&a.o->state==FAILED);
    destroy(a);++cases;
    a=duplicate(base);a.o->last_token=UINT64_MAX;pairs(&a,TIMES,0,&b,1,13,&c,&s);
    CHECK(prepare(a.o,TIMES,0,cookie(0),&b,1,&c,&s,reader(a.live),&token)==MISMATCH&&a.o->state==FAILED);
    exact_owner(a.o,a.oracle);destroy(a);++cases;
}
static void guard_faults(const struct lab *base,unsigned phase)
{
    unsigned k;struct lab a;struct pair c,s;uint64_t token;
    for(k=0;k<8;k++){
        struct checked r=good;
        a=duplicate(base);pairs(&a,phase,N,NULL,0,42,&c,&s);
        if(k==0){s.after[1][P-1]^=1;}
        if(k==1){c.after[1][P-1]^=1;s.after[1][P-1]^=1;}
        if(k==2){a.live->fail=(int)c.lcn[1];}
        if(k<3){
            CHECK(prepare(a.o,phase,N,0,NULL,0,&c,&s,reader(a.live),&token)==MISMATCH);
        }else{
            CHECK(prepare(a.o,phase,N,0,NULL,0,&c,&s,reader(a.live),&token)==0);
            if(k==3){r.completed=1;memcpy(find(a.live,c.lcn[0]),c.after[0],P);}
            else apply(a.live,&c);
            if(k==4)r.fence=0;
            if(k==5)r.errseq=0;
            if(k==6)find(a.live,c.lcn[1])[P-1]^=1;
            if(k==7)a.live->fail=(int)c.lcn[1];
            CHECK(publish(a.o,phase,N,0,token,r,reader(a.live))==MISMATCH);
        }
        CHECK(a.o->state==FAILED&&!a.o->active.token);
        exact_owner(a.o,a.oracle);
        CHECK(prepare(a.o,CLEAN,N,0,NULL,0,&c,&s,reader(a.live),&token)==ERROR);
        destroy(a);++cases;
    }
}
static void stale_replay(const struct lab *base)
{
    struct lab a=duplicate(base);uint32_t b=0;uint64_t token;
    epoch(&a,TIMES,0,&b,1,29);token=a.o->last_token;
    CHECK(publish(a.o,TIMES,0,cookie(0),token,good,reader(a.live))==MISMATCH&&a.o->state==FAILED);
    exact_owner(a.o,a.oracle);destroy(a);++cases;
}
struct threadctx {struct lab *a;pthread_mutex_t *lock;unsigned t;};
static void *worker(void *arg)
{
    struct threadctx *x=arg;unsigned i;uint32_t b;
    for(i=0;i<8;i++){
        b=20+i;
        CHECK(pthread_mutex_lock(x->lock)==0);
        record_mark(x->a,x->t,1000+100*x->t+i,b,1);
        epoch(x->a,TIMES,x->t,&b,1,(uint8_t)(20+8*x->t+i));
        CHECK(pthread_mutex_unlock(x->lock)==0);
    }return NULL;
}
int main(int argc,char **argv)
{
    struct facts f={0};struct allocation *alloc=zalloc(sizeof(*alloc)*VOLUME);
    struct lab a={.o=zalloc(sizeof(*a.o)),.live=zalloc(sizeof(*a.live)),.oracle=zalloc(sizeof(*a.oracle))};
    unsigned t;uint32_t b=0,b1=1;struct pair c,s;uint64_t token;
    pthread_mutex_t lock=PTHREAD_MUTEX_INITIALIZER;pthread_t workerid[N];struct threadctx ctx[N];
    CHECK(argc==5);load_shape(&f,alloc,argv[2]);load_cache(a.live,a.oracle,argv[1],argv[3]);
    if(!strcmp(argv[4],"interleaved")){
        reject(&a,&f.shape,&f,CONFLICT);puts("{\"actual_cross_read_write_refused\":true}");
        destroy(a);free(alloc);return 0;
    }
    CHECK(!strcmp(argv[4],"parents-first"));bad_grants(&a,&f);
    CHECK(admit(a.o,&f.shape,&f,reader(a.live),reader(a.oracle))==0);
    CHECK(a.o->count==45);exact_owner(a.o,a.oracle);
    CHECK(admit(a.o,&f.shape,&f,reader(a.live),reader(a.oracle))==BUSY);
    CHECK(pin(a.o,1000000,1,16*1024*1024,303,&t)==UNSUPPORTED&&a.o->state==READY);
    bind_targets(&a);
    record_mark(&a,0,100,0,1);
    record_mark(&a,1,200,0,1);
    record_mark(&a,0,101,1,1);
    CHECK(a.o->local[0].mark[0].rank==1&&a.o->local[1].mark[0].rank==1&&a.o->local[0].mark[1].rank==2);
    pairs(&a,TIMES,0,&b,1,3,&c,&s);
    CHECK(prepare(a.o,TIMES,0,cookie(0),&b,1,&c,&s,reader(a.live),&token)==INVALID);
    guard_faults(&a,DIRTY);epoch(&a,DIRTY,N,NULL,0,2);
    fail_cases(&a);stale_replay(&a);
    pairs(&a,CLEAN,N,NULL,0,7,&c,&s);
    CHECK(prepare(a.o,CLEAN,N,0,NULL,0,&c,&s,reader(a.live),&token)==INVALID);
    epoch(&a,TIMES,0,&b1,1,3);
    CHECK(a.o->local[0].published_rank==2&&a.o->local[0].published_ticks==101&&a.o->local[1].published_rank==0);
    epoch(&a,TIMES,1,&b,1,4);
    CHECK(a.o->local[1].published_rank==1&&a.o->local[1].published_ticks==200&&a.o->local[0].mark[0].rank==1);
    epoch(&a,TIMES,0,&b,1,5);
    CHECK(a.o->local[0].published_rank==2&&a.o->local[0].published_ticks==101);
    for(t=0;t<N;t++){ctx[t]=(struct threadctx){&a,&lock,t};CHECK(pthread_create(&workerid[t],NULL,worker,&ctx[t])==0);}
    for(t=0;t<N;t++)CHECK(pthread_join(workerid[t],NULL)==0);
    CHECK(pthread_mutex_destroy(&lock)==0);
    CHECK(a.o->local[0].published_rank==10&&a.o->local[1].published_rank==9);
    guard_faults(&a,CLEAN);epoch(&a,CLEAN,N,NULL,0,7);CHECK(a.o->state==CLOSED&&!a.o->local[0].pin&&!a.o->local[1].pin);
    CHECK(mark(a.o,0,cookie(0),7,0,1)==ERROR);exact_owner(a.o,a.oracle);
    printf("{\"actual_union_groups\":%u,\"captured_bytes\":%u,\"local_stamp_bytes\":%zu,\"serialized_host_worker_epochs\":16,\"checks_counted\":%u,\"expected_pair_publication_only\":true}\n",
           a.o->count,a.o->count*P,sizeof(a.o->local[0].mark),cases);
    destroy(a);free(alloc);return 0;
}
