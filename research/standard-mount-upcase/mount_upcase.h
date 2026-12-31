/* SPDX-License-Identifier: GPL-2.0-only */
/* Mount-only, explicit NORMAL: same native record and coherent block cache
 * as scalar read_file; only one bounded grouped exact DATA capture. */
#define UPC_WAVE_N (UPCASE_BYTES/RNTFS_SCRATCH)
static_assert(UPC_WAVE_N==32&&RNTFS_SCRATCH==4096);
extern int rntfs_mount_upcase_plan(void *,const void *,size_t,u16,u64 *,size_t,u8 *,size_t);
struct upcase_mount_work {u64 plan[UPC_WAVE_N];struct buffer_head *bh[UPC_WAVE_N];};
struct upcase_mount_counts {unsigned planned,refs,requested,waited,copied;size_t shadow_bytes;};
static int upcase_mount_wave(struct super_block *sb,const void *state,size_t state_size,u16 seq,u8 *table,u8 *scratch,struct upcase_mount_counts *counts)
{
    struct upcase_mount_work *w;size_t i,j;u64 end;int rc;
    if(!standard_upcase_wave||sb->s_root||sb->s_fs_info||sb->s_blocksize!=4096||PAGE_SIZE!=4096)return -EUCLEAN;
#ifdef RNTFS_TEST_UPCASE_FALLBACK
    return 0; /* separately compiled pre-submission resource fallback probe */
#endif
    w=kzalloc(sizeof(*w),GFP_NOFS);if(!w)return 0;
    rc=rntfs_mount_upcase_plan(sb,state,state_size,seq,w->plan,UPC_WAVE_N,scratch,RNTFS_SCRATCH);
    if(rc<=0)goto out;
    if(rc!=1){rc=-EUCLEAN;goto out;}
    counts->planned=UPC_WAVE_N;
    for(i=0;i<UPC_WAVE_N;i++){
        if(!IS_ALIGNED(w->plan[i],4096)||!w->plan[i]||check_add_overflow(w->plan[i],4096ULL,&end)||end>bdev_nr_bytes(sb->s_bdev)){rc=-EUCLEAN;goto out;}
        /* Original reader may accept unusual aliased layouts. Select the
         * original reader, NOT a duplicated candidate head, before I/O. */
        for(j=0;j<i;j++)if(w->plan[j]==w->plan[i]){rc=0;goto out;}
    }
    for(i=0;i<UPC_WAVE_N;i++){
        struct buffer_head *bh=sb_getblk(sb,w->plan[i]>>12);
        if(!bh){rc=0;goto out;} /* no candidate read submitted */
        w->bh[counts->refs++]=bh;
        if(!cold_bh_identity(sb,bh,w->plan[i]>>12)){rc=-EIO;goto out;}
    }
    counts->requested=UPC_WAVE_N;bh_read_batch(UPC_WAVE_N,w->bh);rc=1;
    for(i=0;i<UPC_WAVE_N;i++){
        struct buffer_head *bh=w->bh[i];wait_on_buffer(bh);counts->waited++;
        if(!cold_bh_identity(sb,bh,w->plan[i]>>12)||!buffer_uptodate(bh))rc=-EIO;
    }
    if(rc<0)goto out;
    for(i=0;i<UPC_WAVE_N;i++){
        struct buffer_head *bh=w->bh[i];lock_buffer(bh);
        if(!cold_bh_identity(sb,bh,w->plan[i]>>12)||!buffer_uptodate(bh))rc=-EIO;
        else{memcpy(table+i*4096,bh->b_data,4096);counts->copied++;}
        unlock_buffer(bh);if(rc<0)goto out;
    }
out:
    for(i=counts->refs;i;i--)brelse(w->bh[i-1]);
    kfree(w);return rc;
}
static int mount_upcase_read(struct super_block *sb,const void *state,size_t state_size,u16 seq,u8 *table,u8 *scratch)
{
    struct upcase_mount_counts c={};int selected=0,rc=0;size_t off;u8 *shadow=NULL;
    if(standard_upcase_wave){
        selected=upcase_mount_wave(sb,state,state_size,seq,table,scratch,&c);
        if(selected<0){rc=selected;goto out;}
        if(selected==1&&standard_upcase_shadow){shadow=kmalloc(RNTFS_SCRATCH,GFP_NOFS);if(!shadow){rc=-ENOMEM;goto out;}}
    }
    /* Original reader unchanged for normal/fallback; separate scratch for
     * scalar shadow, never compare two slices of the candidate destination. */
    if(!selected||shadow)for(off=0;off<UPCASE_BYTES;off+=RNTFS_SCRATCH){
        rc=rntfs_file_read(sb,state,10,seq,off,shadow?shadow:table+off,RNTFS_SCRATCH,scratch,RNTFS_SCRATCH);
        if(rc!=RNTFS_SCRATCH){rc=rc<0?rc:-EIO;goto out;}
        if(shadow){
#ifdef RNTFS_TEST_UPCASE_SHADOW_POISON
            if(off==UPCASE_BYTES-RNTFS_SCRATCH)shadow[RNTFS_SCRATCH-1]^=1;
#endif
            if(memcmp(shadow,table+off,RNTFS_SCRATCH)){rc=-EUCLEAN;goto out;}
            c.shadow_bytes+=RNTFS_SCRATCH;
        }
    }
    rc=0;
out:
    kfree(shadow);
    if(standard_upcase_wave)pr_info("MOUNT_UPCASE_WAVE rc=%d selected=%d fallback=%u planned=%u refs=%u requested=%u waited=%u copied=%u shadow_bytes=%zu\n",rc,selected,selected==0,c.planned,c.refs,c.requested,c.waited,c.copied,c.shadow_bytes);
    return rc;
}
