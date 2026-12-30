/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stddef.h>
typedef uint64_t u64;
struct ew_order {u64 physical;uint16_t slot;};
#include "direct_ranges.h"
int main(void)
{
    struct ew_order a[2048];
    u64 first,last;size_t at,n,groups;unsigned long checks=0;
    for(n=1;n<=2048;n++){
        for(size_t i=0;i<n;i++)a[i]=(struct ew_order){4096*(i+1), (uint16_t)i};
        at=0;assert(rdf_next_range(a,n,&at,128ull*1024*1024,&first,&last)==1);
        assert(at==n&&first==4096&&last==4096*(n+1)-1);
        assert(rdf_next_range(a,n,&at,128ull*1024*1024,&first,&last)==0);checks++;
        at=groups=0;
        for(size_t i=0;i<n;i++)a[i].physical=8192*(i+1);
        while(rdf_next_range(a,n,&at,128ull*1024*1024,&first,&last)==1){
            assert(first==8192*(groups+1)&&last==first+4095);groups++;
        }
        assert(groups==n&&at==n);checks++;
    }
    for(n=1;n<=2048;n++){
        for(size_t i=0;i<n;i++)a[i].physical=128ull*1024*1024-(n-i)*4096;
        at=0;assert(rdf_next_range(a,n,&at,128ull*1024*1024,&first,&last)==1);
        assert(last==128ull*1024*1024-1&&at==n);checks++;
        a[n-1].physical=128ull*1024*1024;at=0;
        assert(rdf_next_range(a,n,&at,128ull*1024*1024,&first,&last)<0);checks++;
        a[n-1].physical=UINT64_MAX;at=0;
        assert(rdf_next_range(a,n,&at,128ull*1024*1024,&first,&last)<0);checks++;
    }
    for(unsigned b=1;b<4096;b++){a[0].physical=4096+b;at=0;
        assert(rdf_next_range(a,1,&at,128ull*1024*1024,&first,&last)<0);checks++;}
    for(size_t i=1;i<2048;i++){
        for(size_t j=0;j<2048;j++)a[j].physical=4096*(j+1);
        a[i].physical=a[i-1].physical;at=0;
        assert(rdf_next_range(a,2048,&at,128ull*1024*1024,&first,&last)<0);checks++;
        a[i].physical=0;at=0;
        assert(rdf_next_range(a,2048,&at,128ull*1024*1024,&first,&last)<0);checks++;
    }
    at=1;assert(rdf_next_range(a,0,&at,4096,&first,&last)<0);checks++;
    at=0;assert(rdf_next_range(a,0,&at,0,&first,&last)<0);checks++;
    at=0;assert(rdf_next_range(a,0,&at,4095,&first,&last)<0);checks++;
    printf("DIRECT_RANGE_TEST_PASS checks=%lu\n",checks);
    return 0;
}
