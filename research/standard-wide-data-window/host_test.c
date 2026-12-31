/* SPDX-License-Identifier: GPL-2.0-only */
/* Exact wide gate default/explicit limit, stale token/limit, checked completion
 * and fence tests. No kernel module load, no device access. */
#include <assert.h>
#include <stdio.h>
#include <stdint.h>
#include "fast_binding.h"
static unsigned char ids[10];
static int batch;
static struct rnsg_fast_identity id(void)
{
    return (struct rnsg_fast_identity){
      .mount=&ids[0],.sb=&ids[1],.bdev=&ids[2],.profile=&ids[3],.volume_state=&ids[4],
      .inode=&ids[5],.file_state=&ids[6],.census_current=&ids[7],.census_saved=&ids[8],
      .volume_state_bytes=128,.file_bytes=256,.census_len=512,.owner=1,.sequence=2,
      .logical=4096ull*4096,.volume_bytes=128ull*1024*1024,.map_generation=1
    };
}
static void open(struct rnsg_gate *g,struct rnsg_fast_cert *c,size_t cap,rnsg_u64 instance)
{
    struct rnsg_fast_identity i=id();
    *c=(struct rnsg_fast_cert){0};
    assert(!rnsg_init_limit(g,instance,cap)&&rnsg_limit_valid(g)&&g->max_batch==cap);
    assert(!rnsg_qualify(g));
    assert(rnsg_fast_certify(c,g,&i,false,true,false)==-EUCLEAN);
    assert(rnsg_fast_certify(c,g,&i,true,false,false)==-EUCLEAN);
    assert(!rnsg_fast_certify(c,g,&i,true,true,false)&&c->gate_limit==cap);
    assert(!rnsg_fast_can_omit(c,g,&i,false));
}
int main(void)
{
    struct rnsg_gate g;struct rnsg_token t,old;struct rnsg_fast_cert c;
    struct rnsg_fast_identity i=id();unsigned checks=0;
    assert(rnsg_init_limit(&g,1,0)==-EINVAL&&rnsg_init_limit(&g,1,4095)==-EINVAL&&rnsg_init_limit(&g,0,4096)==-EINVAL);
    assert(!rnsg_init(&g,1)&&g.max_batch==2048&&!rnsg_qualify(&g));
    assert(rnsg_begin(&g,&batch,2049,&t)==-EINVAL&&rnsg_begin(&g,&batch,0,&t)==-EINVAL);
    for(size_t cap=2048;cap<=4096;cap*=2){
        for(size_t n=1;n<=cap;n++){
            open(&g,&c,cap,n+1);
            assert(rnsg_begin(&g,&batch,cap+1,&t)==-EINVAL);
            assert(!rnsg_begin(&g,&batch,n,&t)&&t.pages==n&&t.max_batch==cap);
            assert(rnsg_publish(&g,&t)==-ESTALE);
            assert(!rnsg_submit(&g,&t)&&rnsg_sink_admitted(&g,&t,&batch,n));
            assert(!rnsg_sink_admitted(&g,&t,&batch,n+1));
            assert(!rnsg_complete(&g,&t,0));
            assert(rnsg_publish(&g,&t)==-ESTALE);
            assert(!rnsg_fence_begin(&g,&t)&&!rnsg_fence_complete(&g,&t,0));
            assert(!rnsg_publish(&g,&t)&&g.published==1&&rnsg_fast_can_omit(&c,&g,&i,false));
            assert(rnsg_publish(&g,&t)==-ESTALE);checks++;
        }
    }
    open(&g,&c,4096,9001);assert(!rnsg_begin(&g,&batch,4096,&t)&&!rnsg_submit(&g,&t));
    assert(rnsg_complete(&g,&t,-EIO)==-EIO&&g.phase==RNSG_DEAD&&g.published==0&&rnsg_publish(&g,&t)==-ESTALE);
    open(&g,&c,4096,9002);assert(!rnsg_begin(&g,&batch,4096,&t)&&!rnsg_submit(&g,&t)&&!rnsg_complete(&g,&t,0)&&!rnsg_fence_begin(&g,&t));
    assert(rnsg_fence_complete(&g,&t,-EIO)==-EIO&&g.phase==RNSG_DEAD&&g.published==0&&rnsg_publish(&g,&t)==-ESTALE);
    open(&g,&c,4096,9003);assert(!rnsg_begin(&g,&batch,4096,&t));old=t;
    g.max_batch=2048; /* negative-only simulated contradictory private state */
    assert(!rnsg_fast_bound(&c,&g,&i,false)&&rnsg_submit(&g,&t)==-ESTALE);rnsg_revoke(&g);
    open(&g,&c,2048,9004);assert(!rnsg_begin(&g,&batch,1024,&t));g.max_batch=4096;
    assert(!rnsg_fast_bound(&c,&g,&i,false)&&rnsg_submit(&g,&t)==-ESTALE);rnsg_revoke(&g);
    open(&g,&c,4096,9005);assert(!rnsg_begin(&g,&batch,4096,&t)&&rnsg_submit(&g,&old)==-ESTALE);rnsg_revoke(&g);
    printf("BOUND_WINDOW_TRANSITIONS=%u PASS; default cap2048, explicit cap4096, stale-cap/lease and EIO/fence negative PASS\n",checks);
    return 0;
}
