/* SPDX-License-Identifier: GPL-2.0-only */
/* All owner masks, per-view physical gaps, and independently expanded
 * exact chunk oracle; zero disk access. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef uint64_t u64;
#include "folio_chunks.h"
static unsigned char owner[4];
static uint64_t checked;
static uint64_t rng=0x9e3779b97f4a7c15ull;
static uint64_t next(void){rng^=rng<<13;rng^=rng>>7;rng^=rng<<17;return rng;}
static void check(const struct lfc_view *v,unsigned n)
{
    unsigned at=0,expanded=0,runs=0;
    for(unsigned i=0;i<n;i++)assert(lfc_valid(v+i));
    while(at<n){
        unsigned end=at+1;
        while(end<n&&lfc_next(v+end-1,v+end))end++;
        /* Independent expansion from first view, not the join predicate. */
        const struct lfc_view *a=v+at;
        assert(end-at<=a->pages-a->page);
        for(unsigned j=0;j<end-at;j++){
            const struct lfc_view *b=v+expanded++;
            assert(b->owner==a->owner&&b->pages==a->pages);
            assert(b->page==a->page+j&&b->logical==a->logical+(uint64_t)j*4096&&b->physical==a->physical+(uint64_t)j*4096);
        }
        if(end<n){
            const struct lfc_view *b=v+end;
            unsigned step=end-at;
            assert(!(b->owner==a->owner&&b->pages==a->pages&&b->page==a->page+step&&
                     b->logical==a->logical+(uint64_t)step*4096&&b->physical==a->physical+(uint64_t)step*4096));
        }
        at=end;runs++;
    }
    assert(expanded==n&&runs<=n);checked++;
}
int main(void)
{
    struct lfc_view v[64];
    for(unsigned pages=1;pages<=16;pages*=2){
        for(unsigned mask=1;mask<(1u<<pages);mask++){
            for(unsigned cut=0;cut<=pages;cut++){
                unsigned n=0;
                for(unsigned j=0;j<pages;j++)if(mask&(1u<<j))
                    v[n++]=(struct lfc_view){owner,65536ull+j*4096ull,131072ull+j*4096ull+(j>=cut?65536ull:0),j,pages};
                check(v,n);
                if(n>1){unsigned split=1+(unsigned)(next()%(n-1));check(v,split);check(v+split,n-split);}
            }
        }
    }
    for(unsigned r=0;r<100000;r++){
        unsigned n=0;uint64_t phy=0x100000;
        for(unsigned k=0;k<4;k++){
            unsigned pages=1u<<(next()%5),mask=1+(unsigned)(next()%((1u<<pages)-1));
            for(unsigned j=0;j<pages;j++)if(mask&(1u<<j)){
                if(next()%4==0)phy+=9*4096;
                v[n++]=(struct lfc_view){owner+k,(uint64_t)(k*16+j)*4096,phy,j,pages};phy+=4096;
            }
        }
        check(v,n);
    }
    struct lfc_view a={owner,0,4096,0,16},b={owner,4096,8192,1,16};
    assert(lfc_next(&a,&b));
    b.owner=NULL;assert(!lfc_valid(&b)&&!lfc_next(&a,&b));
    b=(struct lfc_view){owner,4096,8192,16,16};assert(!lfc_valid(&b)&&!lfc_next(&a,&b));
    b=(struct lfc_view){owner,4096,8192,1,3};assert(!lfc_valid(&b)&&!lfc_next(&a,&b));
    b=(struct lfc_view){owner,4096,8193,1,16};assert(!lfc_valid(&b)&&!lfc_next(&a,&b));
    b=(struct lfc_view){owner,4096,UINT64_MAX-4095,1,16};assert(!lfc_valid(&b)&&!lfc_next(&a,&b));
    printf("EXACT_CHUNK_SHAPES=%llu PASS\n",(unsigned long long)checked);
}
