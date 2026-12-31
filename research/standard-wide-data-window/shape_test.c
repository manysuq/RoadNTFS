/* SPDX-License-Identifier: GPL-2.0-only */
/* Independent expanded complete-owner shape oracle for explicit 4096 limit.
 * Legacy 2048 API remains closed for 4096. No VFS or device access. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include "folio_view_plan.h"
static lfv_u64 slots[LFV_MAX_BATCH_WIDE+LFV_MAX_FOLIO];
static unsigned long cases;
static uint64_t rng=0x9e3779b97f4a7c15ull;
static uint64_t random64(void){rng^=rng<<13;rng^=rng>>7;rng^=rng<<17;return rng;}
static struct lfv_shape oracle(unsigned n,unsigned owners,lfv_u64 end)
{
    struct lfv_shape s={0};
    for(unsigned i=0;i<n;i++){
        if(i&&slots[i]==slots[i-1]+1&&s.last_slots<32)s.last_slots++;
        else{s.last_slots=1;s.members++;}
    }
    s.slots=n;s.owners=owners;s.owner_end=end;s.logical_end=n?slots[n-1]+1:0;return s;
}
static void same(struct lfv_shape a,struct lfv_shape b){
    assert(a.slots==b.slots&&a.members==b.members&&a.last_slots==b.last_slots&&a.owners==b.owners&&a.logical_end==b.logical_end&&a.owner_end==b.owner_end);cases++;
}
static unsigned append_oracle(unsigned n,lfv_u64 first,unsigned pages,unsigned mask)
{
    for(unsigned i=0;i<pages;i++)if(mask&(1u<<i))slots[n++]=first+i;
    return n;
}
int main(void)
{
    const struct lfv_shape empty={0};struct lfv_shape g=empty,out={0},before;
    assert(lfv_append(&empty,0,16,65535,8192,4096,128,32,&out)==LFV_INVALID);
    assert(lfv_append_bound(&empty,0,16,65535,8192,4096,128,32,4097,&out)==LFV_INVALID);
    assert(lfv_append_bound(&empty,0,16,65535,8192,4096,128,32,2048,&out)==LFV_INVALID);
    for(unsigned pages=1;pages<=16;pages*=2){
        g=empty;
        for(unsigned pos=0;pos<4096;pos+=pages){
            unsigned n=append_oracle(pos,pos,pages,(1u<<pages)-1);
            assert(lfv_append_bound(&g,pos,pages,(1u<<pages)-1,8192,4096,128,32,4096,&out)==LFV_OK);
            same(out,oracle(n,pos/pages+1,pos+pages));g=out;
            assert(lfv_valid_bound(&g,8192,4096,128,32,4096));
        }
        assert(g.slots==4096&&g.members==128&&g.last_slots==32&&g.owner_end==4096);
        before=out;
        assert(lfv_append_bound(&g,4096,pages,1,8192,4096,128,32,4096,&out)==LFV_RETRY);
        same(before,out);
        assert(lfv_append_bound(&g,4096-pages,pages,1,8192,4096,128,32,4096,&out)==LFV_INVALID);
        same(before,out);
    }
    /* Separate native logical holes and dirty subpage masks; independent
     * oracle checks exact complete-owner capture and untouched retry output. */
    for(unsigned trial=0;trial<1000;trial++){
        unsigned n=0,owners=0;g=empty;
        for(unsigned pos=0;pos<4096;){
            unsigned pages=1u<<(random64()%5);
            while(pos%pages||pos+pages>4096)pages/=2;
            unsigned mask=1+(unsigned)(random64()%((1u<<pages)-1));
            unsigned next=append_oracle(n,pos,pages,mask);
            struct lfv_shape want=oracle(next,owners+1,pos+pages);before=out;
            int rc=lfv_append_bound(&g,pos,pages,mask,4096,4096,128,32,4096,&out);
            if(want.slots>4096||want.members>128){
                assert(n&&rc==LFV_RETRY);same(before,out);
                n=0;owners=0;g=empty;next=append_oracle(0,pos,pages,mask);
                want=oracle(next,1,pos+pages);
                rc=lfv_append_bound(&g,pos,pages,mask,4096,4096,128,32,4096,&out);
            }
            assert(rc==LFV_OK);same(out,want);g=out;n=next;owners++;pos+=pages;
        }
    }
    printf("EXPLICIT_WIDE_OWNER_SHAPES=%lu PASS\n",cases);
}
