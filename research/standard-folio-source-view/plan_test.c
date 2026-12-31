/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "folio_view_plan.h"
static unsigned long cases;
static struct lfv_shape independent(const lfv_u64 *v,unsigned n,unsigned owners,
                                    lfv_u64 owner_end,unsigned per)
{
    struct lfv_shape s={0};
    for(unsigned i=0;i<n;i++){
        if(i&&v[i]==v[i-1]+1&&s.last_slots<per)s.last_slots++;
        else{s.last_slots=1;s.members++;}
    }
    s.slots=n;s.owners=owners;s.owner_end=owner_end;s.logical_end=n?v[n-1]+1:0;
    return s;
}
static void same(struct lfv_shape a,struct lfv_shape b)
{
    assert(a.slots==b.slots&&a.members==b.members&&a.last_slots==b.last_slots&&
           a.owners==b.owners&&a.logical_end==b.logical_end&&a.owner_end==b.owner_end);
    cases++;
}
static unsigned indices(lfv_u64 *a,lfv_u64 first,unsigned n,lfv_u32 mask)
{
    unsigned k=0;
    for(unsigned i=0;i<n;i++)if(mask&(1u<<i))a[k++]=first+i;
    return k;
}
static void check_empty(unsigned pages,lfv_u32 mask)
{
    struct lfv_shape old={0},got={0},prev,oracle;
    lfv_u64 v[LFV_MAX_FOLIO];unsigned n=indices(v,32,pages,mask);
    for(unsigned per=1;per<=LFV_MAX_MEMBER;per*=2){
        oracle=independent(v,n,1,32+pages,per);
        assert(lfv_append(&old,32,pages,mask,4096,LFV_MAX_BATCH,LFV_MAX_MEMBERS,per,&got)==LFV_OK);
        same(got,oracle);
        prev=got;
        if(n>1){
            assert(lfv_append(&old,32,pages,mask,4096,n-1,LFV_MAX_MEMBERS,per,&got)==LFV_INVALID);
            same(got,prev);
        }
        if(oracle.members>1){
            assert(lfv_append(&old,32,pages,mask,4096,LFV_MAX_BATCH,oracle.members-1,per,&got)==LFV_INVALID);
            same(got,prev);
        }
    }
}
int main(void)
{
    const struct lfv_shape empty={0};
    struct lfv_shape one,two,old;
    for(unsigned pages=1;pages<=LFV_MAX_FOLIO;pages*=2)
        for(lfv_u32 mask=1;mask<(1u<<pages);mask++)check_empty(pages,mask);
    for(lfv_u32 a=1;a<256;a++)for(lfv_u32 b=1;b<256;b++){
        lfv_u64 v[16];unsigned n=indices(v,8,8,a);n+=indices(v+n,16,8,b);
        assert(lfv_append(&empty,8,8,a,4096,LFV_MAX_BATCH,LFV_MAX_MEMBERS,4,&one)==LFV_OK);
        assert(lfv_append(&one,16,8,b,4096,LFV_MAX_BATCH,LFV_MAX_MEMBERS,4,&two)==LFV_OK);
        same(two,independent(v,n,2,24,4));
        old=two;
        assert(lfv_append(&one,16,8,b,4096,n-1,LFV_MAX_MEMBERS,4,&two)==LFV_RETRY);
        same(two,old);
        assert(lfv_append(&one,8,8,b,4096,LFV_MAX_BATCH,LFV_MAX_MEMBERS,4,&two)==LFV_INVALID);
        same(two,old);
    }
    old=one;
    assert(lfv_append(&empty,0,0,1,4096,2048,128,32,&one)==LFV_INVALID);
    assert(lfv_append(&empty,0,3,1,4096,2048,128,32,&one)==LFV_INVALID);
    assert(lfv_append(&empty,1,4,1,4096,2048,128,32,&one)==LFV_INVALID);
    assert(lfv_append(&empty,0,4,16,4096,2048,128,32,&one)==LFV_INVALID);
    assert(lfv_append(&empty,4096,4,3,4096,2048,128,32,&one)==LFV_INVALID);
    assert(lfv_append(&empty,UINT64_MAX-7,8,3,UINT64_MAX,2048,128,32,&one)==LFV_INVALID);
    assert(lfv_append(&empty,0,4,3,4096,0,128,32,&one)==LFV_INVALID);
    same(one,old);
    /* Twenty full 16-block owners: 320 subpages, exactly 10 members. */
    one=empty;
    for(unsigned i=0;i<20;i++){
        assert(lfv_append(&one,i*16,16,65535,4096,2048,128,32,&two)==LFV_OK);
        one=two;
    }
    assert(one.slots==320&&one.owners==20&&one.members==10&&one.last_slots==32);
    puts("FOLIO_VIEW_PLAN_PASS");printf("oracle_checks=%lu\n",cases);
    return 0;
}
