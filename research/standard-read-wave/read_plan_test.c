/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
typedef uint64_t u64;
#include "read_plan.h"
int main(void)
{
    struct srw_plan p;
    size_t i,n,at,first,count,consumed,spans;unsigned long checks=0;
    for(n=1;n<=SRW_MAX;n++){
        memset(&p,0,sizeof(p));for(i=0;i<n;i++)assert(!srw_add(&p,i*4096,(i+1)*4096,16ull<<20,128ull<<20));
        at=0;assert(srw_span(&p,&at,&first,&count)==1&&at==n&&first==0&&count==n);
        assert(srw_span(&p,&at,&first,&count)==0);checks++;
        memset(&p,0,sizeof(p));for(i=0;i<n;i++)assert(!srw_add(&p,i*8192,(n-i)*8192,16ull<<20,128ull<<20));
        at=consumed=spans=0;
        while(srw_span(&p,&at,&first,&count)==1){assert(first==consumed&&count==1);consumed+=count;spans++;}
        assert(spans==n&&consumed==n);checks++;
    }
    for(unsigned b=1;b<4096;b++){
        memset(&p,0,sizeof(p));assert(srw_add(&p,b,4096,16ull<<20,128ull<<20)<0&&p.n==0);checks++;
        assert(srw_add(&p,4096,4096+b,16ull<<20,128ull<<20)<0&&p.n==0);checks++;
    }
    for(i=1;i<SRW_MAX;i++){
        memset(&p,0,sizeof(p));for(n=0;n<i;n++)assert(!srw_add(&p,n*4096,(n+1)*4096,16ull<<20,128ull<<20));
        for(n=0;n<i;n++){assert(srw_add(&p,i*4096,p.physical[n],16ull<<20,128ull<<20)<0&&p.n==i);checks++;}
        assert(srw_add(&p,(i-1)*4096,100*4096,16ull<<20,128ull<<20)<0&&p.n==i);checks++;
    }
    memset(&p,0,sizeof(p));assert(!srw_add(&p,(16ull<<20)-4096,(128ull<<20)-4096,16ull<<20,128ull<<20));checks++;
    assert(srw_add(&p,16ull<<20,4096,16ull<<20,128ull<<20)<0);checks++;
    memset(&p,0,sizeof(p));assert(srw_add(&p,4096,128ull<<20,16ull<<20,128ull<<20)<0);checks++;
    assert(srw_add(&p,UINT64_MAX,0,16ull<<20,128ull<<20)<0);checks++;
    assert(srw_add(&p,0,UINT64_MAX,16ull<<20,128ull<<20)<0);checks++;
    assert(srw_add(&p,0,0,4095,128ull<<20)<0);checks++;
    assert(srw_add(&p,0,0,16ull<<20,4097)<0);checks++;
    for(i=0;i<SRW_MAX;i++)assert(!srw_add(&p,i*4096,(i+1)*4096,16ull<<20,128ull<<20));
    assert(srw_add(&p,SRW_MAX*4096,100*4096,16ull<<20,128ull<<20)<0);checks++;
    at=SRW_MAX+1;assert(srw_span(&p,&at,&first,&count)<0);checks++;
    printf("READ_PLAN_TEST_PASS checks=%lu\n",checks);return 0;
}
