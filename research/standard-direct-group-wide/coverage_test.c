/* SPDX-License-Identifier: GPL-2.0-only
 * Independent byte-per-page oracle for shared kernel coverage primitives.
 * No disk, device, syscall hook, or authority. */
#include <stdbool.h>
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <limits.h>
typedef uint64_t u64;
#include "coverage.h"
static uint64_t rng=0x491fb286a917c2d5ULL;
static unsigned rnd(unsigned n)
{
    rng^=rng<<13;rng^=rng>>7;rng^=rng<<17;return (unsigned)(rng%n);
}
static bool oracle_bit(const struct wdio_cover *c,unsigned p){return (c->words[p/64]>>(p%64))&1u;}
static void agree(const struct wdio_cover *c,const bool oracle[256])
{
    unsigned p;for(p=0;p<256;p++)assert(oracle_bit(c,p)==oracle[p]);
}
static void exhaust(void)
{
    unsigned cap,first,n,p;unsigned long cases=0;
    for(cap=1;cap<=256;cap++){
        for(first=0;first<cap;first++)for(n=1;n<=cap-first;n++){
            struct wdio_cover c={0},before;bool oracle[256]={0};
            assert(wdio_cover_insert(&c,cap,first,n));
            assert(wdio_cover_contains(&c,cap,first,n));
            for(p=0;p<256;p++)oracle[p]=p>=first&&p<first+n;
            agree(&c,oracle);before=c;
            assert(!wdio_cover_insert(&c,cap,first,n)&&wdio_cover_equal(&c,&before));
            assert(wdio_cover_prefix(&c,n)==(first==0));
            cases++;
        }
    }
    printf("all cap [1,256], each legal contiguous range, duplicates and tails: %lu\n",cases);
}
static void invalid(void)
{
    struct wdio_cover c={0},before;unsigned p;
    const unsigned invalid[][3]={{0,0,1},{257,0,1},{1,0,0},{32,32,1},{64,63,2},{256,255,2},{256,UINT_MAX,1},{256,0,UINT_MAX},{256,UINT_MAX,UINT_MAX}};
    for(p=0;p<sizeof(invalid)/sizeof(*invalid);p++){
        before=c;assert(!wdio_cover_insert(&c,invalid[p][0],invalid[p][1],invalid[p][2]));
        assert(!wdio_cover_contains(&c,invalid[p][0],invalid[p][1],invalid[p][2]));
        assert(wdio_cover_equal(&c,&before));
    }
    assert(wdio_cover_prefix(&c,0)&&!wdio_cover_prefix(&c,257));
    for(p=1;p<256;p++){
        c=(struct wdio_cover){0};
        assert(wdio_cover_insert(&c,256,p,1));before=c;
        assert(!wdio_cover_insert(&c,256,p-1,2)); /* atomic on second bit */
        assert(wdio_cover_equal(&c,&before));
    }
    printf("invalid cap/range/overflow and every late-overlap refusal: %u\n",p-1);
}
static void histories(void)
{
    unsigned t,i,j;unsigned long callbacks=0,errors=0,partials=0;
    for(t=0;t<20000;t++){
        struct wdio_cover s={0},f={0},before,corrupt;
        bool s_oracle[256]={0},f_oracle[256]={0};
        unsigned cap=1+rnd(256),nr=1+rnd(cap),next=0,slots=0,done=0,accepted=0;
        unsigned limit=(t%4==0)?rnd(nr):nr;
        unsigned slot_first[256]={0},slot_n[256]={0},order[256]={0};
        while(next<limit){
            unsigned count=1+rnd(limit-next);
            assert(wdio_cover_insert(&s,cap,next,count));
            slot_first[slots]=next;slot_n[slots]=count;order[slots]=slots;
            for(i=next;i<next+count;i++)s_oracle[i]=true;
            slots++;next+=count;
        }
        agree(&s,s_oracle);assert(wdio_cover_prefix(&s,next));
        for(i=slots;i>1;i--){unsigned k=rnd(i),v=order[i-1];order[i-1]=order[k];order[k]=v;}
        for(i=0;i<slots;i++){
            unsigned k=order[i];bool failed=(t%5==0)&&(rnd(4)==0);
            assert(wdio_cover_contains(&s,cap,slot_first[k],slot_n[k]));
            if(!failed){
                assert(wdio_cover_insert(&f,cap,slot_first[k],slot_n[k]));
                for(j=slot_first[k];j<slot_first[k]+slot_n[k];j++)f_oracle[j]=true;
                before=f;
                assert(!wdio_cover_insert(&f,cap,slot_first[k],slot_n[k]));
                assert(wdio_cover_equal(&f,&before));
                accepted+=slot_n[k];
            }else errors++;
            done++;callbacks++;
            assert(!wdio_cover_accounted(&s,&f,cap,nr,next,slots,done,slots-done,true));
            if(done!=slots)assert(!wdio_cover_accounted(&s,&f,cap,nr,next,slots,done,slots-done,false));
        }
        agree(&f,f_oracle);
        assert(wdio_cover_accounted(&s,&f,cap,nr,next,slots,done,0,false));
        assert(wdio_cover_equal(&s,&f)==(accepted==next));
        if(next<nr)partials++;
        assert(!wdio_cover_accounted(&s,&f,cap,nr,next,slots,done+1,0,false));
        assert(!wdio_cover_accounted(&s,&f,cap,nr,next,slots,done,1,false));
        assert(!wdio_cover_accounted(&s,&f,cap,nr,next,slots,done,0,true));
        assert(!wdio_cover_accounted(&s,&f,cap,nr,nr+1,slots,done,0,false));
        assert(!wdio_cover_accounted(&s,&f,cap,nr,next,cap+1,cap+1,0,false));
        if(next<256){
            corrupt=f;assert(wdio_cover_insert(&corrupt,256,next,1));
            assert(!wdio_cover_accounted(&s,&corrupt,cap,nr,next,slots,done,0,false));
            corrupt=s;assert(wdio_cover_insert(&corrupt,256,next,1));
            assert(!wdio_cover_accounted(&corrupt,&f,cap,nr,next,slots,done,0,false));
        }
    }
    printf("20000 deterministic split/reordered callback histories: callbacks=%lu error=%lu partial=%lu\n",callbacks,errors,partials);
}
static void every_page(void)
{
    struct wdio_cover s={0},f={0},bad;unsigned p;
    for(p=0;p<256;p++)assert(wdio_cover_insert(&s,256,p,1));
    for(p=256;p>0;p--)assert(wdio_cover_insert(&f,256,p-1,1));
    assert(wdio_cover_prefix(&s,256)&&wdio_cover_equal(&s,&f));
    for(p=0;p<256;p++){
        bad=s;bad.words[p/64]^=(u64)1<<(p%64);
        assert(!wdio_cover_equal(&s,&bad));
        assert(!wdio_cover_accounted(&bad,&f,256,256,256,256,256,0,false));
        assert(wdio_cover_accounted(&s,&bad,256,256,256,256,256,0,false)); /* failed slot coverage is permitted only on negative return */
    }
    printf("256 single-page BIOs reversed; all 256 individual missing-page probes\n");
}
int main(void)
{
    exhaust();invalid();histories();every_page();
    puts("WIDE_HOST_COVERAGE_PASS");
    return 0;
}
