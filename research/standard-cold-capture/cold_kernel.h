/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated cold native MFT capture, never a writer or an admission policy.
 * All references finish locally; only the full Rust census may qualify.
 */
#define COLD_MAX_WAVE 32U
static bool standard_cold_wave,standard_cold_shadow,standard_cold_shadow_poison;
module_param(standard_cold_wave,bool,0400);
module_param(standard_cold_shadow,bool,0400);
module_param(standard_cold_shadow_poison,bool,0400);

static bool cold_context(const struct rntfs_sb *mnt)
{
    return mnt&&mnt->standard_work&&!mnt->typed_ready&&mnt->census_valid==0&&
        mnt->census_current&&mnt->census_saved;
}
int rntfs_cold_capture_mode(void *ctx)
{
    struct super_block *sb=ctx;struct rntfs_sb *mnt=sb?sb->s_fs_info:NULL;
    if(!cold_context(mnt)||!mnt->standard_normal_fast_requested||!standard_cold_wave)return 0;
    return standard_cold_shadow_poison?3:standard_cold_shadow?2:1;
}
/* Inclusive diagnostic phases only. Never feed their values into any
 * read, validation, certificate, or error decision. */
void rntfs_cold_capture_mark(void *ctx,u32 phase)
{
    struct super_block *sb=ctx;struct rntfs_sb *mnt=sb?sb->s_fs_info:NULL;u64 now;
    if(!cold_context(mnt)||phase>6||phase!=mnt->cold_phase)return;
    now=ktime_get_ns();
    if(phase)mnt->cold_ns[phase-1]=now-mnt->cold_mark;
    mnt->cold_mark=now;mnt->cold_phase++;
}
void rntfs_cold_capture_count(void *ctx,u64 groups,u64 bytes)
{
    struct super_block *sb=ctx;struct rntfs_sb *mnt=sb?sb->s_fs_info:NULL;
    if(cold_context(mnt)){mnt->cold_native_groups=groups;mnt->cold_raw_bytes=bytes;}
}
void rntfs_cold_shadow_result(void *ctx,size_t bytes,bool equal)
{
    struct super_block *sb=ctx;struct rntfs_sb *mnt=sb?sb->s_fs_info:NULL;
    if(!cold_context(mnt))return;
    if(!equal){pr_info("COLD_MFT_SHADOW_MISMATCH bytes=%zu\n",bytes);return;}
    mnt->cold_shadow_compares++;mnt->cold_shadow_bytes+=bytes;
}

static bool cold_bh_identity(struct super_block *sb,struct buffer_head *bh,sector_t block)
{
    return bh&&bh->b_bdev==sb->s_bdev&&bh->b_blocknr==block&&
        bh->b_size==4096&&bh->b_data&&bh->b_folio&&
        bh_offset(bh)==0&&folio_size(bh->b_folio)>=4096&&
        buffer_mapped(bh)&&!buffer_dirty(bh)&&!buffer_write_io_error(bh);
}
/* Rust resolves EACH logical group independently before coalescing
 * adjacent full groups. FFI verifies exact destination membership and
 * physical bounds, then checks every pinned native block's identity.
 * The only partial page can be the final native record tail.
 */
int rntfs_cold_capture_span(void *ctx,u64 off,u8 *dst,size_t logical,size_t len)
{
    struct super_block *sb=ctx;struct rntfs_sb *mnt=sb?sb->s_fs_info:NULL;
    struct buffer_head **bhs=NULL;size_t raw,refs=0,i,pages,endlogical;u64 nr,end;
    int rc=-EUCLEAN;
    if(!cold_context(mnt)||!mnt->standard_normal_fast_requested||!standard_cold_wave||!dst||!len||len>32*4096||
       len%1024||logical%4096||!off||off%4096||sb->s_blocksize!=4096||PAGE_SIZE!=4096)
        goto out;
    nr=rntfs_record_count(mnt->parser);
    if(!nr||nr>CENSUS_MAX_RECORDS)goto out;
    raw=(size_t)nr*1024;
    if(check_add_overflow(logical,len,&endlogical)||endlogical>raw||
       CENSUS_KEY_BYTES+raw>mnt->census_len||
       ((len%4096)&&endlogical!=raw)||
       dst!=mnt->census_current+CENSUS_KEY_BYTES+logical)goto out;
    pages=DIV_ROUND_UP(len,4096U);
    if(!pages||pages>COLD_MAX_WAVE||
       check_add_overflow(off,(u64)pages*4096,&end)||end>bdev_nr_bytes(sb->s_bdev))goto out;
    bhs=kcalloc(COLD_MAX_WAVE,sizeof(*bhs),GFP_NOFS);
    if(!bhs){rc=-ENOMEM;goto out;}
    for(i=0;i<pages;i++){
        struct buffer_head *bh=sb_getblk(sb,(off>>12)+i);
        if(!bh){rc=-ENOMEM;goto out;}
        bhs[refs++]=bh;
        if(!cold_bh_identity(sb,bh,(off>>12)+i))goto out;
    }
    bh_read_batch(pages,bhs);
    rc=0;
    /* Drain every started completion even if one has failed. */
    for(i=0;i<pages;i++){
        wait_on_buffer(bhs[i]);
        if(!cold_bh_identity(sb,bhs[i],(off>>12)+i)||!buffer_uptodate(bhs[i]))rc=-EIO;
    }
    if(rc)goto out;
    for(i=0;i<pages;i++){
        struct buffer_head *bh=bhs[i];size_t at=i*4096,n=min_t(size_t,len-at,4096);
        lock_buffer(bh);
        if(!cold_bh_identity(sb,bh,(off>>12)+i)||!buffer_uptodate(bh))rc=-EIO;
        else memcpy(dst+at,bh->b_data,n);
        unlock_buffer(bh);if(rc)goto out;
    }
    mnt->cold_waves++;mnt->cold_wave_pages+=pages;mnt->cold_wave_bytes+=len;
    if(len%4096)mnt->cold_partial_waves++;
out:
    while(refs)brelse(bhs[--refs]);
    kfree(bhs);
    if(rc)pr_info("COLD_MFT_CAPTURE_FAIL rc=%d\n",rc);
    return standard_fast_note_error(sb,rc);
}
static void cold_capture_report(struct rntfs_sb *mnt)
{
    pr_info("COLD_MFT_CAPTURE mode=%u phases=%u capture=%llu shadow=%llu bitmap=%llu decode=%llu schedule=%llu save=%llu raw_bytes=%llu native_groups=%llu waves=%llu wave_pages=%llu wave_bytes=%llu partial=%llu shadow_compares=%llu shadow_bytes=%llu\n",
        standard_cold_shadow_poison?3:standard_cold_shadow?2:standard_cold_wave?1:0,mnt->cold_phase,
        mnt->cold_ns[0],mnt->cold_ns[1],mnt->cold_ns[2],mnt->cold_ns[3],mnt->cold_ns[4],mnt->cold_ns[5],
        mnt->cold_raw_bytes,mnt->cold_native_groups,mnt->cold_waves,mnt->cold_wave_pages,mnt->cold_wave_bytes,
        mnt->cold_partial_waves,mnt->cold_shadow_compares,mnt->cold_shadow_bytes);
}
