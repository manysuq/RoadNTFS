/* SPDX-License-Identifier: GPL-2.0-only */
#include "session_gate.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define CHECK(x) do{if(!(x)){fprintf(stderr,"%s:%d %s\n",__FILE__,__LINE__,#x);exit(1);}}while(0)
static int batch_a,batch_b;
static void check_invariants(const struct rnsg_gate *g,const struct rnsg_token *t)
{
    if(g->phase==RNSG_NEW||g->phase==RNSG_READY||g->phase==RNSG_DEAD){
        CHECK(!g->batch&&!g->pages&&!g->active_generation);
        CHECK(!rnsg_pending(g));
    }else{
        CHECK(g->batch&&g->pages&&g->active_generation);
        if(g->phase==RNSG_DRAIN_IO||g->phase==RNSG_DRAIN_FENCE)
            CHECK(!rnsg_current(g,t));
    }
}
static struct rnsg_token open_lease(struct rnsg_gate *g,rnsg_u64 instance)
{
    struct rnsg_token t;
    CHECK(rnsg_init(g,instance)==0);
    CHECK(rnsg_begin(g,&batch_a,2,&t)==-ESTALE);
    CHECK(rnsg_qualify(g)==0);
    CHECK(rnsg_qualify(g)==-ESTALE);
    CHECK(rnsg_begin(g,&batch_a,2,&t)==0);
    return t;
}
static void path_and_stale(void)
{
    struct rnsg_gate g;struct rnsg_token t=open_lease(&g,1),old=t,n;
    for(unsigned i=0;i<128;i++){
        if(i){CHECK(rnsg_begin(&g,&batch_a,2,&t)==0);
            CHECK(rnsg_submit(&g,&old)==-ESTALE);}
        CHECK(rnsg_publish(&g,&t)==-ESTALE);
        CHECK(!rnsg_sink_admitted(&g,&t,&batch_a,2));
        CHECK(rnsg_submit(&g,&t)==0);
        CHECK(rnsg_sink_admitted(&g,&t,&batch_a,2));
        CHECK(!rnsg_sink_admitted(&g,&t,&batch_b,2));
        CHECK(!rnsg_sink_admitted(&g,&t,&batch_a,1));
        CHECK(rnsg_fence_begin(&g,&t)==-ESTALE);
        CHECK(rnsg_complete(&g,&t,0)==0);
        CHECK(!rnsg_sink_admitted(&g,&t,&batch_a,2));
        CHECK(rnsg_fence_begin(&g,&t)==0);
        CHECK(rnsg_publish(&g,&t)==-ESTALE);
        CHECK(rnsg_fence_complete(&g,&t,0)==0);
        CHECK(rnsg_publish(&g,&t)==0);
        CHECK(rnsg_publish(&g,&t)==-ESTALE);
        CHECK(g.phase==RNSG_READY&&g.published==i+1);
        old=t;
    }
    CHECK(rnsg_init(&g,2)==0);
    CHECK(rnsg_qualify(&g)==0);
    CHECK(rnsg_begin(&g,&batch_a,2,&n)==0);
    CHECK(rnsg_submit(&g,&old)==-ESTALE);
    rnsg_revoke(&g);
    CHECK(g.phase==RNSG_DEAD&&rnsg_begin(&g,&batch_a,2,&n)==-ESTALE);
}
static void failures(void)
{
    struct rnsg_gate g;struct rnsg_token t,n;
    t=open_lease(&g,10);
    CHECK(rnsg_submit(&g,&t)==0);
    CHECK(rnsg_complete(&g,&t,-EIO)==-EIO);
    CHECK(g.phase==RNSG_DEAD&&!g.published&&!rnsg_pending(&g));
    CHECK(rnsg_publish(&g,&t)==-ESTALE);
    t=open_lease(&g,11);
    CHECK(rnsg_submit(&g,&t)==0&&rnsg_complete(&g,&t,0)==0&&rnsg_fence_begin(&g,&t)==0);
    CHECK(rnsg_fence_complete(&g,&t,-EIO)==-EIO);
    CHECK(g.phase==RNSG_DEAD&&!g.published&&!rnsg_pending(&g));
    t=open_lease(&g,12);
    CHECK(rnsg_submit(&g,&t)==0);
    rnsg_revoke(&g);
    CHECK(g.phase==RNSG_DRAIN_IO&&rnsg_pending(&g)&&g.batch==&batch_a);
    n=t;n.serial++;
    CHECK(rnsg_complete(&g,&n,0)==-ESTALE&&rnsg_pending(&g));
    CHECK(rnsg_publish(&g,&t)==-ESTALE&&rnsg_qualify(&g)==-ESTALE);
    CHECK(rnsg_complete(&g,&t,0)==-ECANCELED&&g.phase==RNSG_DEAD&&!rnsg_pending(&g));
    t=open_lease(&g,13);
    CHECK(rnsg_submit(&g,&t)==0&&rnsg_complete(&g,&t,0)==0&&rnsg_fence_begin(&g,&t)==0);
    rnsg_revoke(&g);
    CHECK(g.phase==RNSG_DRAIN_FENCE&&rnsg_pending(&g)&&g.batch==&batch_a);
    CHECK(rnsg_publish(&g,&t)==-ESTALE&&rnsg_fence_complete(&g,&t,0)==-ECANCELED);
    CHECK(g.phase==RNSG_DEAD&&!rnsg_pending(&g));
    t=open_lease(&g,14);
    CHECK(rnsg_submit(&g,&t)==0&&rnsg_complete(&g,&t,0)==0&&rnsg_fence_begin(&g,&t)==0&&
          rnsg_fence_complete(&g,&t,0)==0);
    rnsg_revoke(&g);CHECK(rnsg_publish(&g,&t)==-ESTALE);
    CHECK(!g.published&&g.phase==RNSG_DEAD);
    CHECK(rnsg_init(&g,15)==0&&rnsg_qualify(&g)==0);
    CHECK(rnsg_begin(&g,&batch_a,RNSG_MAX_BATCH+1u,&t)==-EINVAL);
    CHECK(rnsg_begin(&g,NULL,1,&t)==-EINVAL);
    g.serial=RNSG_MAX_U64;
    CHECK(rnsg_begin(&g,&batch_a,1,&t)==-EOVERFLOW&&g.phase==RNSG_DEAD);
    CHECK(rnsg_init(&g,16)==0);
    g.generation=RNSG_MAX_U64-1;
    CHECK(rnsg_qualify(&g)==0&&rnsg_begin(&g,&batch_a,1,&t)==0);
    rnsg_revoke(&g);rnsg_revoke(&g);
    CHECK(g.generation==RNSG_MAX_U64&&g.phase==RNSG_DEAD);
    CHECK(rnsg_qualify(&g)==-ESTALE);
}
static unsigned random_step(unsigned *seed)
{
    *seed=*seed*1664525u+1013904223u;return *seed;
}
static void random_paths(void)
{
    unsigned seed=0x9ec4d42bu;
    unsigned long good=0,bad=0;
    for(unsigned trial=0;trial<4096;trial++){
        struct rnsg_gate g;struct rnsg_token token={0},used;
        CHECK(rnsg_init(&g,(rnsg_u64)trial+30)==0);
        for(unsigned step=0;step<64;step++){
            unsigned r=random_step(&seed), op=(r>>15)%10u;
            enum rnsg_phase before=g.phase;
            rnsg_u64 count=g.published;
            used=token;
            if(r&4u){
                switch(before){
                case RNSG_NEW:op=0;break;case RNSG_READY:op=1;break;
                case RNSG_LEASED:op=2;break;case RNSG_SUBMITTED:op=3;break;
                case RNSG_COMPLETED:op=5;break;case RNSG_FENCING:op=6;break;
                case RNSG_FENCED:op=8;break;default:break;
                }
            }else if(r&1u)used.serial^=0x100u;
            int rc;
            bool could_publish=before==RNSG_FENCED&&rnsg_current(&g,&used);
            switch(op){
            case 0:rc=rnsg_qualify(&g);break;
            case 1:{
                struct rnsg_token next;
                rc=rnsg_begin(&g,&batch_a,1,&next);if(!rc)token=next;
                break;
            }
            case 2:rc=rnsg_submit(&g,&used);break;
            case 3:rc=rnsg_complete(&g,&used,0);break;
            case 4:rc=rnsg_complete(&g,&used,-EIO);break;
            case 5:rc=rnsg_fence_begin(&g,&used);break;
            case 6:rc=rnsg_fence_complete(&g,&used,0);break;
            case 7:rc=rnsg_fence_complete(&g,&used,-EIO);break;
            case 8:rc=rnsg_publish(&g,&used);break;
            default:rnsg_revoke(&g);rc=0;break;
            }
            if(op==8&&could_publish){CHECK(!rc&&g.published==count+1);good++;}
            else{CHECK(g.published==count);if(op==8)bad++;}
            check_invariants(&g,&token);
        }
    }
    CHECK(good>100&&bad>1000);
    printf("random transitions=262144 accepted_publications=%lu rejected_publications=%lu\n",good,bad);
}
static void map_checks(void)
{
    const rnsg_u64 volume=128ull*1024*1024;
    rnsg_u64 *map=malloc(RNSG_MAX_MAP*sizeof(*map)),p;
    rnsg_u8 *seen=malloc((size_t)(volume/RNSG_PAGE/8));
    CHECK(map&&seen);
    for(size_t i=0;i<RNSG_MAX_MAP;i++)map[i]=((rnsg_u64)i*3+1)*RNSG_PAGE;
    CHECK(!rnsg_map_validate(map,RNSG_MAX_MAP,volume,seen,(size_t)(volume/RNSG_PAGE/8)));
    for(size_t i=0;i<RNSG_MAX_MAP;i++){
        rnsg_u64 saved=map[i];
        CHECK(!rnsg_map_at(map,RNSG_MAX_MAP,volume,(rnsg_u64)i*RNSG_PAGE,&p)&&p==saved);
        map[i]=0;CHECK(rnsg_map_at(map,RNSG_MAX_MAP,volume,(rnsg_u64)i*RNSG_PAGE,&p)==-EUCLEAN);
        map[i]=volume;CHECK(rnsg_map_at(map,RNSG_MAX_MAP,volume,(rnsg_u64)i*RNSG_PAGE,&p)==-EUCLEAN);
        map[i]=saved+1;CHECK(rnsg_map_at(map,RNSG_MAX_MAP,volume,(rnsg_u64)i*RNSG_PAGE,&p)==-EUCLEAN);
        map[i]=saved;
        CHECK(rnsg_map_at(map,RNSG_MAX_MAP,volume,(rnsg_u64)i*RNSG_PAGE+1,&p)==-EUCLEAN);
    }
    for(size_t i=1;i<RNSG_MAX_MAP;i++){
        rnsg_u64 saved=map[i];map[i]=map[i-1];
        CHECK(rnsg_map_validate(map,RNSG_MAX_MAP,volume,seen,(size_t)(volume/RNSG_PAGE/8))==-EUCLEAN);
        map[i]=saved;
    }
    CHECK(rnsg_map_validate(map,RNSG_MAX_MAP,volume,seen,1)==-EUCLEAN);
    CHECK(rnsg_map_at(map,RNSG_MAX_MAP,volume,(rnsg_u64)RNSG_MAX_MAP*RNSG_PAGE,&p)==-EUCLEAN);
    CHECK(rnsg_map_at(map,RNSG_MAX_MAP,volume,RNSG_MAX_U64,&p)==-EUCLEAN);
    CHECK(!rnsg_map_validate(map,RNSG_MAX_MAP,volume,seen,(size_t)(volume/RNSG_PAGE/8)));
    free(map);free(seen);
    printf("map pages=8192 exact=8192 per-slot-negative=32768 duplicate-negative=8191\n");
}
int main(void)
{
    path_and_stale();failures();random_paths();map_checks();
    puts("PASS portable prospective gate (128 repeated publications; no false ACK on failure, revoke, stale/reopen/wrap)");
    return 0;
}
