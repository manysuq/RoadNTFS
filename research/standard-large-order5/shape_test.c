/* SPDX-License-Identifier: GPL-2.0-only */
/* Independent exact 4K view-list oracle and full-width mask negatives. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "folio_view_plan.h"
static uint64_t view[4096+32],rng=0x9e3779b97f4a7c15ull;
static unsigned long cases,invalid,retry;
static uint64_t rnd(void){rng^=rng<<13;rng^=rng>>7;rng^=rng<<17;return rng;}
static uint32_t full(unsigned p){assert(p&&p<=32);return UINT32_MAX>>(32-p);}
static struct lfv_shape oracle(unsigned n,unsigned owners,uint64_t end)
{
    struct lfv_shape s={.slots=n,.owners=owners,.owner_end=end,.logical_end=n?view[n-1]+1:0};
    unsigned at=0;
    while(at<n){
        unsigned run=1;while(at+run<n&&view[at+run]==view[at]+run)run++;
        s.members+=(run+31)/32;s.last_slots=(run-1)%32+1;at+=run;
    }
    return s;
}
static void eq(struct lfv_shape a,struct lfv_shape b)
{
    assert(a.slots==b.slots&&a.members==b.members&&a.last_slots==b.last_slots&&a.owners==b.owners&&a.logical_end==b.logical_end&&a.owner_end==b.owner_end);cases++;
}
static unsigned add(unsigned n,unsigned pos,unsigned p,uint64_t mask)
{
    for(unsigned i=0;i<p;i++)if(mask&(UINT64_C(1)<<i))view[n++]=pos+i;
    return n;
}
static int append(const struct lfv_shape *s,unsigned pos,unsigned p,uint32_t m,unsigned cap,unsigned ob,struct lfv_shape *out)
{return lfv_append_owner_bound(s,pos,p,m,4096,cap,128,32,cap,ob,out);}
static void single(unsigned p,uint32_t m,unsigned cap)
{
    const struct lfv_shape e={0};struct lfv_shape o={0};
    unsigned n=add(0,0,p,m);assert(n);
    assert(append(&e,0,p,m,cap,32,&o)==LFV_OK);eq(o,oracle(n,1,p));
    if(p==32){struct lfv_shape old=o;assert(lfv_append_bound(&e,0,p,m,4096,cap,128,32,cap,&o)==LFV_INVALID);eq(o,old);invalid++;}
}
int main(void)
{
    const struct lfv_shape e={0};struct lfv_shape g,o={0},before;
    for(unsigned owner=0;owner<=33;owner++)for(unsigned p=0;p<=33;p++)for(unsigned b=0;b<32;b++){
        uint32_t m=UINT32_C(1)<<b;
        int want=(owner==16||owner==32)&&p&&p<=owner&&!(p&(p-1))&&b<p;
        assert(!!lfv_mask_fits(m,p,owner)==want);cases++;
    }
    assert(!lfv_mask_fits(0,32,32));invalid++;
    for(unsigned cap=2048;cap<=4096;cap*=2){
        for(unsigned p=1;p<=32;p*=2){
            for(unsigned i=0;i<p;i++){
                uint32_t bit=UINT32_C(1)<<i;single(p,bit,cap);if(full(p)^bit)single(p,full(p)^bit,cap);
                for(unsigned j=i;j<p;j++){
                    uint32_t run=(uint32_t)((UINT64_C(1)<<(j-i+1))-1)<<i;
                    single(p,run,cap);single(p,bit|(UINT32_C(1)<<j),cap);
                }
            }
            single(p,full(p)&UINT32_C(0xaaaaaaaa)?full(p)&UINT32_C(0xaaaaaaaa):1,cap);
            single(p,full(p)&UINT32_C(0x55555555),cap);
            g=e;
            for(unsigned pos=0;pos<cap;pos+=p){
                unsigned n=add(pos,pos,p,full(p));assert(append(&g,pos,p,full(p),cap,32,&o)==LFV_OK);
                eq(o,oracle(n,pos/p+1,pos+p));g=o;
            }
            assert(g.slots==cap&&g.members==cap/32&&g.last_slots==32&&g.owner_end==cap);
            before=o;
            if(cap<4096){assert(append(&g,cap,p,1,cap,32,&o)==LFV_RETRY);eq(o,before);retry++;}
            assert(append(&g,cap-p,p,1,cap,32,&o)==LFV_INVALID);eq(o,before);invalid++;
        }
        /* Independent list, arbitrary holes, mixed owner sizes and exact
         * capacity/member boundaries. Prior result never mutates on retry. */
        for(unsigned trial=0;trial<1000;trial++){
            unsigned n=0,owners=0;g=e;
            for(unsigned pos=0;pos<4096;){
                unsigned p=1u<<(rnd()%6);while(pos%p||pos+p>4096)p/=2;
                uint32_t m=(uint32_t)rnd()&full(p);if(!m)m=1;
                unsigned next=add(n,pos,p,m);struct lfv_shape want=oracle(next,owners+1,pos+p);before=o;
                int rc=append(&g,pos,p,m,cap,32,&o);
                if(want.slots>cap||want.members>128){
                    assert(n&&rc==LFV_RETRY);eq(o,before);retry++;
                    g=e;n=owners=0;next=add(0,pos,p,m);want=oracle(next,1,pos+p);rc=append(&g,pos,p,m,cap,32,&o);
                }
                assert(rc==LFV_OK);eq(o,want);g=o;n=next;owners++;pos+=p;
                if(pos<4096&&(rnd()%8)==0)pos++;
            }
        }
    }
    assert(append(&e,0,32,UINT32_MAX,4096,32,&o)==LFV_OK);
    assert(!lfv_valid_bound(&o,4096,4096,128,32,4096));invalid++;
    assert(lfv_valid_owner_bound(&o,4096,4096,128,32,4096,32));
    before=o;
    assert(append(&e,1,32,UINT32_MAX,4096,32,&o)==LFV_INVALID);eq(o,before);invalid++;
    assert(append(&e,0,32,UINT32_MAX,4096,16,&o)==LFV_INVALID);eq(o,before);invalid++;
    assert(append(&e,4096,32,UINT32_MAX,4096,32,&o)==LFV_INVALID);eq(o,before);invalid++;
    printf("ORDER5_EXACT_SHAPES=%lu invalid=%lu retry=%lu PASS\n",cases,invalid,retry);
}
