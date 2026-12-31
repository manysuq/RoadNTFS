/* SPDX-License-Identifier: GPL-2.0-only */
/* Mount-only exact capture of initial bound control region. No warm
 * cache certificate; every successfully observed page validated exactly
 * as before. Read failures recorded per logical slot, no retry. */
#include "initial_control_order.h"
static_assert(JOINT_CONTROL_PAGES==RNTFS_INITIAL_CTL_N&&B==4096);
struct initial_ctl_counts {u64 bad;unsigned planned,requested,waited,copied,validated;size_t shadow_bytes;};
struct initial_ctl_work {u8 slot[RNTFS_INITIAL_CTL_N];struct buffer_head *bh[RNTFS_INITIAL_CTL_WAVE];};
static int initial_ctl_capture(struct super_block *sb,struct standard_work *sw,struct initial_ctl_counts *c)
{
    struct rntfs_sb *mnt=sb->s_fs_info;const struct en_state *enp=mnt?mnt->profile:NULL;
    struct initial_ctl_work *w;u64 seen=0,end,off;unsigned i,j,start,n,refs=0;int slot,rc=1;
    if(!mnt||!enp||mnt->standard_work!=sw||!mnt->standard_normal_fast_requested||!standard_normal_contract_fast||
       !standard_initial_control_wave||mnt->typed_ready||mnt->census_valid||mnt->standard_session_shadow||sb->s_root||
       sb->s_blocksize!=B||PAGE_SIZE!=B||!IS_ALIGNED(SWAP_CTL,B)||
       check_add_overflow((u64)SWAP_CTL,(u64)CTL_BYTES,&end)||end>bdev_nr_bytes(sb->s_bdev))return -EUCLEAN;
#ifdef RNTFS_TEST_INITIAL_CONTROL_FALLBACK
    return 0; /* separately compiled resource-failure before any submission */
#endif
    w=kzalloc(sizeof(*w),GFP_NOFS);if(!w)return 0;
    /* Original h/i walk cross-checked against the independent bounded
     * slot order. No duplicate or uncovered page. */
    for(i=0;i<RNTFS_INITIAL_CTL_N;i++){
        slot=rntfs_initial_control_slot(i);if(slot<0||slot>=RNTFS_INITIAL_CTL_N){rc=-EUCLEAN;goto out;}
        off=i<12?ss_off(enp,i/4,i%4):SWAP_CTL+(u64)i*B;
        if(off<SWAP_CTL||off>=end||off!=SWAP_CTL+(u64)slot*B||seen&BIT_ULL(slot)){rc=-EUCLEAN;goto out;}
        seen|=BIT_ULL(slot);w->slot[i]=slot;
    }
    if(seen!=GENMASK_ULL(RNTFS_INITIAL_CTL_N-1,0)){rc=-EUCLEAN;goto out;}
    c->planned=RNTFS_INITIAL_CTL_N;
    for(start=0;start<RNTFS_INITIAL_CTL_N;start+=n){
        n=min_t(unsigned,RNTFS_INITIAL_CTL_WAVE,RNTFS_INITIAL_CTL_N-start);refs=0;
        for(j=0;j<n;j++){
            unsigned p=w->slot[start+j];sector_t block=(SWAP_CTL>>12)+p;
            struct buffer_head *bh=sb_getblk(sb,block);
            if(!bh){rc=c->requested?-ENOMEM:0;goto out;}
            w->bh[refs++]=bh;
            if(!cold_bh_identity(sb,bh,block)){rc=-EIO;goto out;}
        }
        c->requested+=n;bh_read_batch(n,w->bh);
        /* Drain every started completion before examining/copying bytes,
         * even on EIO. Record actual observed failure slot. The grouped
         * lower-layer request may fail more than one page; all are bad. */
        for(j=0;j<n;j++){
            unsigned p=w->slot[start+j];struct buffer_head *bh=w->bh[j];wait_on_buffer(bh);c->waited++;
            if(!cold_bh_identity(sb,bh,(SWAP_CTL>>12)+p)||!buffer_uptodate(bh))c->bad|=BIT_ULL(p);
        }
        for(j=0;j<n;j++){
            unsigned p=w->slot[start+j];struct buffer_head *bh=w->bh[j];
            if(c->bad&BIT_ULL(p))continue;
            lock_buffer(bh);
            if(!cold_bh_identity(sb,bh,(SWAP_CTL>>12)+p)||!buffer_uptodate(bh))c->bad|=BIT_ULL(p);
            else {memcpy(sw->control+(size_t)p*B,bh->b_data,B);c->copied++;}
            unlock_buffer(bh);
        }
        while(refs)brelse(w->bh[--refs]);
    }
    if(c->bad)standard_fast_note_io_error(sb,-EIO);
    if(c->requested!=RNTFS_INITIAL_CTL_N||c->waited!=c->requested||c->copied+hweight64(c->bad)!=c->requested)rc=-EUCLEAN;
out:
    while(refs)brelse(w->bh[--refs]);
    kfree(w);
    if(rc<0)standard_fast_note_error(sb,rc);
    return rc;
}
static int initial_ctl_observe(struct super_block *sb,struct standard_work *sw,const struct en_state *enp,size_t p,int selected,struct initial_ctl_counts *c,const u8 **bytes)
{
    struct typed_work *w=&sw->work;int rc;
    if(p>=CTL_BYTES||p%B)return -EUCLEAN;
    if(selected){
        if(c->bad&BIT_ULL(p/B))return -EIO; /* never retry this failed read */
        if(standard_initial_control_shadow){
            rc=rntfs_read_disk(sb,SWAP_CTL+p,w->a,B);if(rc)return rc;
#ifdef RNTFS_TEST_INITIAL_CONTROL_SHADOW_POISON
            if(p==CTL_BYTES-B)w->a[B-1]^=1;
#endif
            if(memcmp(w->a,sw->control+p,B))return -EUCLEAN;
            c->shadow_bytes+=B;
        }
        *bytes=sw->control+p;return 0;
    }
    rc=rntfs_read_disk(sb,SWAP_CTL+p,w->a,B);if(rc)return rc;
    *bytes=w->a;return 0;
}
static int standard_initial_controls(struct super_block *sb,struct standard_work *sw)
{
    struct rntfs_sb *mnt=sb->s_fs_info;const struct en_state *enp=mnt->profile;
    struct typed_work *w=&sw->work;struct initial_ctl_counts c={};const u8 *observed;
    unsigned h,i;size_t p,slot=16*B;int selected=0,rc=0;u8 digest[SHA256_DIGEST_SIZE];
    if(standard_initial_control_wave){selected=initial_ctl_capture(sb,sw,&c);if(selected<0){rc=selected;goto out;}}
    /* Keep exactly the original H/D/C, zero-bank, pad and registration
     * digest tests in their original order. If a later capture had I/O
     * failure, earlier completely observed semantic rejection still wins;
     * any observed bad page refuses when reached, never a successful mount. */
    for(h=0;h<3;h++){
        ss_wire(enp,w->b,h,&sw->initial);
        for(i=0;i<4;i++){
            p=ss_off(enp,h,i)-SWAP_CTL;
            rc=initial_ctl_observe(sb,sw,enp,p,selected,&c,&observed);if(rc)goto out;
            if(i<2?memcmp(observed,w->b,B):!!memchr_inv(observed,0,B)){rc=-EUCLEAN;goto out;}
            if(!selected)memcpy(sw->control+p,observed,B);
            c.validated++;
        }
    }
    for(i=12;i<JOINT_CONTROL_PAGES;i++){
        p=i*B;rc=initial_ctl_observe(sb,sw,enp,p,selected,&c,&observed);if(rc)goto out;
        if((p<slot||p>=ALIGN(slot+EN_LEN,B))&&memchr_inv(observed,0,B)){rc=-EUCLEAN;goto out;}
        if(!selected)memcpy(sw->control+p,observed,B);
        c.validated++;
    }
    if(memchr_inv(sw->control+slot+EN_LEN,0,ALIGN(EN_LEN,B)-EN_LEN)){rc=-EUCLEAN;goto out;}
    sha256(sw->control+slot,EN_LEN,digest);
    if(memcmp(digest,mnt->standard_enrollment_pin,sizeof(digest))){rc=-EKEYREJECTED;goto out;}
    if(c.validated!=RNTFS_INITIAL_CTL_N||c.bad)rc=-EUCLEAN;
out:
    if(standard_initial_control_wave)pr_info("MOUNT_INITIAL_CONTROL rc=%d selected=%d fallback=%u planned=%u requested=%u waited=%u copied=%u validated=%u bad=%llu shadow_bytes=%zu\n",rc,selected,selected==0,c.planned,c.requested,c.waited,c.copied,c.validated,c.bad,c.shadow_bytes);
    return rc;
}
