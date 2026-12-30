/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#define RNTFS_EQ_HOST
#include "exact_equality.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>

static size_t negatives, positives;
static void check(const unsigned char *a,const unsigned char *b,size_t n)
{
    bool fast=false;
    bool expected=!memcmp(a,b,n);
    bool got=rntfs_exact_page_equal(a,b,n,&fast);
    bool eligible=n&&n<=4096&&n%64==0&&
        (((uintptr_t)a|(uintptr_t)b)&7)==0;
    assert(got==expected);
    assert(fast==eligible);
    if(expected)positives++;else negatives++;
}
static void fill(unsigned char *p,size_t n)
{
    uint32_t x=0x51b3ce21u;
    for(size_t i=0;i<n;i++){
        x=x*1664525u+1013904223u;p[i]=(unsigned char)(x>>24);
    }
}
int main(void)
{
    _Alignas(64) unsigned char left[4096+128],right[4096+128];
    /* Every byte offset, every pair of 8-byte pointer alignments, all
     * relevant native partial groups and representative non-64 tails. */
    const size_t lengths[]={0,1,7,8,63,64,65,127,128,255,256,1023,1024,
                           2048,3072,4095,4096,4097};
    for(size_t ai=0;ai<8;ai++)for(size_t bi=0;bi<8;bi++){
        for(size_t k=0;k<sizeof(lengths)/sizeof(lengths[0]);k++){
            unsigned char *a=left+ai,*b=right+bi;size_t n=lengths[k];
            fill(a,n);memcpy(b,a,n);
            check(a,b,n);
            for(size_t j=0;j<n;j++){
                b[j]^=(unsigned char)(1u<<(j%8));
                check(a,b,n);
                b[j]^=(unsigned char)(1u<<(j%8));
            }
            if(n>=64){
                /* Same flipped bit in distinct words cannot cancel. */
                b[0]^=1;b[8]^=1;check(a,b,n);b[0]^=1;b[8]^=1;
                b[0]^=128;b[n-1]^=128;check(a,b,n);b[0]^=128;b[n-1]^=128;
            }
            check(a,b,n);
        }
    }
    /* Guarded ends check no widened loads past the actual length. */
    size_t ps=(size_t)sysconf(_SC_PAGESIZE);assert(ps>=4096);
    unsigned char *a=mmap(NULL,2*ps,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    unsigned char *b=mmap(NULL,2*ps,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    assert(a!=MAP_FAILED&&b!=MAP_FAILED);
    assert(mprotect(a+ps,ps,PROT_NONE)==0&&mprotect(b+ps,ps,PROT_NONE)==0);
    for(size_t k=1;k<sizeof(lengths)/sizeof(lengths[0]);k++){
        size_t n=lengths[k];if(n>ps||n>4096)continue;
        unsigned char *x=a+ps-n,*y=b+ps-n;
        fill(x,n);memcpy(y,x,n);check(x,y,n);y[n-1]^=1;check(x,y,n);y[n-1]^=1;
    }
    assert(munmap(a,2*ps)==0&&munmap(b,2*ps)==0);
    printf("EXACT_PAGE_EQUAL PASS positives=%zu negatives=%zu alignment_pairs=64 guarded=1\n",positives,negatives);
    return 0;
}
