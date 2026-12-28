extern int rntfs_lab_cached_alloc_piece(const void *,const void *,u64,u64,u64 *,u64 *);
/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated typed ownership ledger laboratory. The immutable generated
 * root pins only INITIAL native groups, never transaction postimages or
 * a runtime decision. No ordinary deployment or arbitrary disk inputs.
 */
#include <linux/crc32.h>
#include <linux/delay.h>

#define B 4096U
#define DES_PAGES 9U
#define DES_BYTES (DES_PAGES*B)
#define CTL_BYTES (JOINT_CONTROL_PAGES*B)
#define INIT 0U
#define GUARD 1U
#define ACTIVE 2U
#define CLEAN_OLD 3U
#define CLEAN_NEW 4U
#define LIMIT_EPOCH 1000000ULL

/* 0 original full per-record audit, 1 exact grouped snapshot/full audit,
 * 2 exact live witness (default), 3 witness plus original full audit. */
#define CENSUS_KEY_BYTES 4096U
#define CENSUS_MAX_RECORDS 4096U
static unsigned int census_mode=2;
module_param(census_mode,uint,0400);
static bool census_trace;
module_param(census_trace,bool,0400);
static int ownership_cut;
module_param(ownership_cut,int,0400);
static bool swap_hidden(const struct en_state *enp,u64 n) {return enp&&(n==SWAP_RESERVED||n==SWAP_CONTROL);}
static void swap_pause(unsigned int phase)
{
    if(ownership_cut==phase) {
        pr_notice("OWNERSHIP_CUT=%u\n",phase);
        for(;;) msleep(1000);
    }
}
extern int rntfs_swap_build_groups(void *,const void *,u64,u16,u64,u16,u64,u64 *,u8 *,u8 *);
extern int rntfs_typed_expected(const void *,u64,u16,u64,u16,u64,u64,const u64 *,size_t,const u8 *,u8 *,u8 *);
extern int rntfs_typed_guard(const void *,u64,u64,const u8 *,u8 *);
extern int rntfs_typed_clean_volume(void *,const void *,u8 *);
extern int rntfs_typed_audit(void *,const void *,const void *,u64 *,const u64 *,const u16 *,const u64 *,u64,u64,
    const u64 *,size_t,const u8 *,u64,u64,u64,const u8 *,u8 *,u8 *,u8 *,u32,u8 *,u8 *,size_t,u8 *,u64 *);

struct typed_choice {u64 seq,attempt,old_epoch;u32 state,digest;};
#define RMASK 512u
extern int rntfs_range_expected(const void *,const void *,u64,u16,u64,u16,u64,u64,const u64 *,size_t,const u8 *,const u8 *,u8 *,u8 *,u64 *,size_t);
extern int rntfs_window_plan(const void *,const void *,u64,u16,u64,u16,const u64 *,size_t,const u8 *,const u8 *,size_t,size_t,unsigned int,u8 *,u8 *,size_t *,u64 *,size_t);
#include "pool_map.h"
extern size_t rntfs_native_origin_size(void);
extern int rntfs_native_origin_derive(const void *,u64,u16,u64,u16,const u64 *,size_t,const u8 *,u8 *,void *);
struct typed_work {
    u64 fragment_census[72*5];
    u64 range_runs[S_NATIVE_RUNS*3]; /* private aligned native parser scratch, never disk-supplied */
    u64 range_plan[384]; /* fixed caller-owned predecessor/candidate/replay map workspace */

    u64 old_layout,new_layout;
    size_t pipe_first,pipe_count;
    u8 sc_home[2*B];__le32 sp_next[EN_MAX_TARGET_PAGES];
    u8 fixed_payload[2*JOINT_FIXED_MAX*B]; /* full OLD then NEW physical blocks */
    size_t packed_bytes;
    u8 prior[RMASK],next[RMASK];
    u8 desc[DES_BYTES],a[B],b[B],expected_old[2*B],expected_new[2*B],
       dirty_guard[2*B],decoded[1024],raw_plan[2*B],mft_bits[8192],vol_bits[B];
};
static u32 typed_crc(const u8 *p,size_t n) { return crc32_le(~0U,p,n)^~0U; }
static int fence(struct super_block *sb) { return blkdev_issue_flush(sb->s_bdev); }
#define OLD(w) ((w)->desc+B)
#define NEW(w) ((w)->desc+3*B)
#define MAIN_CLEAN(w) ((w)->desc+5*B)
#define MAIN_DIRTY(w) ((w)->desc+6*B)
#define MIRROR_CLEAN(w) ((w)->desc+7*B)
#define MIRROR_DIRTY(w) ((w)->desc+8*B)
static int expected(struct rntfs_sb *mnt,struct typed_work *w,u64 epoch)
{
 const struct en_state *enp=mnt->profile;

    int rc=rntfs_range_expected(mnt->parser,&mnt->fragment,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
           epoch,w->old_layout,swap_group_at,SWAP_GROUPS,swap_initial_groups,w->prior,w->expected_old,w->decoded,w->range_runs,ARRAY_SIZE(w->range_runs));
    /* Capacity of an already selected FILE is not permission to
     * try another write route. Only the next builder can report ENOSPC. */
    if(rc)return rc==-ENOSPC?-EUCLEAN:rc;
    rc=rntfs_range_expected(mnt->parser,&mnt->fragment,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
           epoch+1,w->new_layout,swap_group_at,SWAP_GROUPS,swap_initial_groups,w->next,w->expected_new,w->decoded,w->range_runs,ARRAY_SIZE(w->range_runs));
    if(rc)return rc;
    rc=rntfs_typed_guard(mnt->parser,SWAP_DIRTY_GROUP,SWAP_MIRROR_GROUP,swap_guard_clean,w->dirty_guard);
    return rc==-ENOSPC?-EUCLEAN:rc;
}
/* Decode a selected descriptor independently of current torn home bytes.
 * Its image/location fields are never trusted just because CRCs agree.
 * The initial fixture's immutable witness + native parser derives both
 * allowed record generations, guard blocks and exact wire shape. */
static int home_check(struct super_block *sb,struct typed_work *w,const u8 *old,const u8 *new,bool mixed)
{
 const struct en_state *enp=((struct rntfs_sb *)sb->s_fs_info)->profile;

    unsigned int i,j;int rc;
    for(i=0;i<SWAP_GROUPS;i++){
        rc=rntfs_read_disk(sb,swap_group_at[i],w->a,B);if(rc)return rc;
        for(j=0;j<B;j+=512)if(memcmp(w->a+j,old+i*B+j,512)&&(!mixed||memcmp(w->a+j,new+i*B+j,512)))return -EUCLEAN;
    }
    return 0;
}
/* Dirty guard can be old/dirty 512B sector mixtures only in GUARD or a
 * terminal CLEAN certificate. ACTIVE requires both fully stable dirty
 * groups. Return clean bool so a true clean mount does not write. */
static int guard_check(struct super_block *sb,struct typed_work *w,bool active,bool init,bool *clean)
{
 const struct en_state *enp=((struct rntfs_sb *)sb->s_fs_info)->profile;

    u64 at[2]={SWAP_DIRTY_GROUP,SWAP_MIRROR_GROUP};unsigned int i,j;int rc;
    *clean=true;
    for(i=0;i<2;i++){
        const u8 *c=swap_guard_clean+i*B,*d=w->dirty_guard+i*B;
        rc=rntfs_read_disk(sb,at[i],w->a,B);if(rc)return rc;
        if(memcmp(w->a,c,B))*clean=false;
        if(active){if(memcmp(w->a,d,B))return -EUCLEAN;continue;}
        if(init){if(memcmp(w->a,c,B))return -EUCLEAN;continue;}
        for(j=0;j<B;j+=512)if(memcmp(w->a+j,c+j,512)&&memcmp(w->a+j,d+j,512))return -EUCLEAN;
    }
    return 0;
}
static int guard_write(struct super_block *sb,struct typed_work *w,bool dirty,bool hooks)
{
 const struct en_state *enp=((struct rntfs_sb *)sb->s_fs_info)->profile;

    int rc;u64 at[2]={SWAP_DIRTY_GROUP,SWAP_MIRROR_GROUP};unsigned int i;
    const u8 *src=dirty?w->dirty_guard:swap_guard_clean;
    for(i=0;i<2;i++){
        rc=rntfs_write_disk_raw(sb,at[i],src+i*B,B);if(rc)return rc;
        if(!i&&hooks)swap_pause(dirty?11:10);
    }
    rc=fence(sb);if(rc)return rc;
    {bool clean=false;rc=guard_check(sb,w,dirty,!dirty,&clean);if(rc)return rc;}
    if(!dirty)return rntfs_typed_clean_volume(sb,((struct rntfs_sb *)sb->s_fs_info)->parser,w->a);
    return 0;
}
/* The original allocation census is independent of selected content.
 * Keep a complete live bystander/bitmap audit on every admission. */
static int origin_audit(struct super_block *sb,struct typed_work *w)
{
 const struct en_state *enp=((struct rntfs_sb *)sb->s_fs_info)->profile;

    struct rntfs_sb *mnt=sb->s_fs_info;
    u64 owners[3]={SWAP_TARGET,SWAP_RESERVED,SWAP_CONTROL};
    u16 seq[3]={SWAP_TARGET_SEQ,SWAP_RESERVED_SEQ,SWAP_CONTROL_SEQ};
    u64 ranges[3]={swap_ranges[0],swap_ranges[1],SWAP_CTL};
    u64 nr=rntfs_record_count(mnt->parser),stats[8]={};
    unsigned int mode=census_mode;u64 t0=census_trace?ktime_get_ns():0;int rc;
    if(mode>3)return -EOPNOTSUPP;
    /* Bounded optional mount-local memory. Allocation failure/unsupported
     * census size retains the complete original per-record audit. Never
     * use a witness from another mount, or one not fully validated. */
    if(mode&&(!nr||nr>CENSUS_MAX_RECORDS||mnt->census_disabled))mode=0;
    if(mode&&!mnt->census_current){
        size_t len=CENSUS_KEY_BYTES+(size_t)nr*1024+8192+B;
        mnt->census_current=kvzalloc(len,GFP_NOFS);
        mnt->census_saved=kvzalloc(len,GFP_NOFS);
        if(!mnt->census_current||!mnt->census_saved){
            kvfree(mnt->census_current);mnt->census_current=NULL;
            kvfree(mnt->census_saved);mnt->census_saved=NULL;
            mnt->census_disabled=true;mnt->census_len=0;mode=0;
        }else mnt->census_len=len;
    }
    rc=rntfs_typed_audit(sb,mnt->parser,&mnt->fragment,w->fragment_census,owners,seq,ranges,mnt->profile->logical[0],CTL_BYTES,
       swap_group_at,SWAP_GROUPS,swap_initial_groups,SWAP_DIRTY_GROUP,SWAP_MIRROR_GROUP,SWAP_CONTROL_GROUP,
       swap_guard_clean,w->a,w->mft_bits,w->vol_bits,mode,mnt->census_current,mnt->census_saved,mnt->census_len,&mnt->census_valid,stats);
    if(census_trace)pr_info("CENSUS_AUDIT mode=%u records=%llu reads=%llu decoded=%llu compared=%llu hit=%llu full=%llu blocks=%llu memory=%zu ns=%llu rc=%d\n",
       mode,stats[0],stats[1],stats[2],stats[3],stats[4],stats[5],stats[6],2*mnt->census_len,ktime_get_ns()-t0,rc);
    return rc;
}
static int check_payload(struct super_block *sb,struct typed_work *w,u64 epoch)
{
    struct rntfs_sb *mnt=sb->s_fs_info;size_t i;u32 sum=~0U;int rc;
    for(i=0;i<(mnt->profile->tp*(u64)B)/B;i++){
        if(rside(mnt,w->prior,i)==rside(mnt,w->next,i))continue;
        rc=rntfs_read_disk(sb,rphys(sb->s_fs_info,w->next,i),w->a,B);if(rc)return rc;
        sum=crc32_le(sum,w->a,B);
    }
    return (sum^~0U)==get_unaligned_le32(w->desc+72)?0:-EUCLEAN;
}
#include "session_wire.h"
/* New registered format: 0..11 H/D/C, 12..15 left zero,
 * 16..21 enrollment, 22..37 fixed banks (8 pages each).
 * The used prefix is count OLD then count NEW pages in VCN order. */
static u64 joint_bank(const struct en_state *ep,u64 gen)
{
    return ep->ctl+(22+2*JOINT_FIXED_MAX*(gen&1))*B;
}
/* Optional completion wave inside the existing F4 durable stages.
 * Compare to the original single-block transport in one build. WAL
 * OLD+NEW slots only, then the original fence; DATA HOME only after
 * the original fenced decision. No H/D/C or guard ordering change. */
static bool joint_fixed_wave;
module_param(joint_fixed_wave,bool,0400);
/* Kind-2 fixed DATA+SI pipeline (ordinary closed-session research).
 * Materialize the native HOME before ACK, but retain an immutable stable
 * redo until the next WAL fence or explicit drain makes HOME durable.
 * C remains the most recent *stable* checkpoint, not a volatile hint. */
static bool joint_fixed_pipeline;
module_param(joint_fixed_pipeline,bool,0400);
static bool joint_fixed_pack;
module_param(joint_fixed_pack,bool,0400);
static bool joint_fixed_late_checkpoint;
module_param(joint_fixed_late_checkpoint,bool,0400);
extern int rntfs_fixed_pack(const u8 *,size_t,u8 *,size_t);
extern int rntfs_fixed_unpack(const u8 *,size_t,size_t,u8 *,size_t);
extern int rntfs_fixed_verify(const u8 *,size_t,size_t,const u8 *,size_t);
static bool joint_fixed_trace;
module_param(joint_fixed_trace,bool,0400);
static int joint_wal_write(struct super_block *sb,struct typed_work *w,u64 gen,size_t count)
{
    struct rntfs_sb *mnt=sb->s_fs_info;u64 at=joint_bank(mnt->profile,gen);int rc;size_t i,pages=2*count;
    const u8 *payload=w->fixed_payload;
    if(!count||count>JOINT_FIXED_MAX)return -EUCLEAN;
    if(w->packed_bytes){
        if(w->packed_bytes>(2*count-1)*B)return -EUCLEAN;
        pages=DIV_ROUND_UP(w->packed_bytes,B);payload=w->desc;
    }
    lockdep_assert_held(&mnt->write_lock);
    if(joint_fixed_wave){
        /* Exact aligned, contiguous bank prefix; complete all writes
         * before the unchanged WAL fence or return an error. */
        rc=rntfs_write_disk_run(sb,at,payload,pages*B);if(rc)return rc;
    }else for(i=0;i<pages;i++){
        rc=rntfs_write_disk_raw(sb,at+i*B,payload+i*B,B);if(rc)return rc;
    }
    return fence(sb);
}
static int joint_check_clean(struct super_block *sb,struct typed_work *w,const struct ss_rec *d)
{
    struct rntfs_sb *mnt=sb->s_fs_info;u64 at=joint_bank(mnt->profile,d->gen),p;int rc;
    size_t i,n=d->fixed_count,pages;u8 *payload=w->fixed_payload;
    /* ss_verify_open has already required CLOSED and an exact C for
     * every fixed kind. Packed kind 3 recovers *both* full images exactly. */
    if(d->kind<1||d->kind>3||d->first>=PS_N||!n||n>JOINT_FIXED_MAX||n>PS_N-d->first)return -EUCLEAN;
    pages=2*n;
    if(d->kind==3){
        if(d->packed_bytes<16||d->packed_bytes>(2*n-1)*B)return -EUCLEAN;
        pages=DIV_ROUND_UP(d->packed_bytes,B);payload=w->desc;
    }
    for(i=0;i<pages;i++){
        rc=rntfs_read_disk(sb,at+i*B,payload+i*B,B);if(rc)return rc;
    }
    if(d->kind==3){
        if(typed_crc(payload,pages*B)!=d->packed_crc)return -EUCLEAN;
        rc=rntfs_fixed_unpack(payload,pages*B,d->packed_bytes,w->fixed_payload,2*n*B);if(rc)return rc;
    }
    if(typed_crc(w->fixed_payload,n*B)!=d->old_crc||
       typed_crc(w->fixed_payload+n*B,n*B)!=d->sum||
       typed_crc(w->fixed_payload,2*n*B)!=d->wal_crc)return -EUCLEAN;
    for(i=0;i<n;i++){
        p=rphys(mnt,d->next,d->first+i);if(p==U64_MAX)return -EUCLEAN;
        rc=rntfs_read_disk(sb,p,w->a,B);if(rc)return rc;
        if(memcmp(w->a,w->fixed_payload+(n+i)*B,B))return -EUCLEAN;
    }
    return 0;
}
#include "super_kernel.h"
#include "session_state.h"
static int swap_mount(struct super_block *sb)
{
 const struct en_state *enp=((struct rntfs_sb *)sb->s_fs_info)->profile;

    struct rntfs_sb *mnt=sb->s_fs_info;struct typed_work *w=NULL;
    int rc=-EUCLEAN;
    if(joint_s_layout>2||sb_rdonly(sb)||bdev_read_only(sb->s_bdev)||!mnt->experimental_overwrite||
       mnt->journal||mnt->redo||bdev_nr_bytes(sb->s_bdev)!=SWAP_VOLUME||
       bdev_logical_block_size(sb->s_bdev)!=512||bdev_physical_block_size(sb->s_bdev)!=4096)
        return -EOPNOTSUPP;
    w=kvzalloc(sizeof(*w),GFP_NOFS);if(!w)return -ENOMEM;
    rc=rntfs_read_disk(sb,0,w->a,sizeof(swap_boot));if(rc)goto out;
    if(memcmp(w->a,swap_boot,sizeof(swap_boot))){rc=-EUCLEAN;goto out;}
    rc=rntfs_read_disk(sb,SWAP_CONTROL_GROUP,w->a,B);if(rc)goto out;
    if(memcmp(w->a,swap_control_group,B)){rc=-EUCLEAN;goto out;}
    if(rntfs_native_origin_size()!=sizeof(mnt->fragment)){rc=-EUCLEAN;goto out;}
    rc=rntfs_native_origin_derive(mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
        swap_group_at,SWAP_GROUPS,swap_initial_groups,w->a,&mnt->fragment);if(rc)goto out;
    pr_info("NATIVE_FRAGMENT_BASIS groups=%u target_runs=%zu reserve_runs=%zu\n",
       SWAP_GROUPS,mnt->fragment.count[0],mnt->fragment.count[1]);
    if(mnt->fragment.pages[0]!=PS_N||mnt->fragment.pages[1]!=PS_K||memcmp(mnt->fragment.logical,mnt->profile->logical,sizeof(mnt->fragment.logical))){rc=-EUCLEAN;goto out;}
    rc=fence(sb);if(!rc)rc=ss_verify_open(sb,w);
out:kvfree(w);return rc;
}
/* SPDX-License-Identifier: GPL-2.0-only
 * A separate fixture-only buffered/async ledger experiment. The mount
 * admits a single fixed-size inode; no generic redo or namespace mutation.
 * Logical immutable folio capture, DATA and ACTIVE precede ACK, while
 * selected HOME replacement is serialized by the mount-owned worker.
 */
/* Resource policy, not wire geometry. Both choices retain the same
 * allocation proof, native owner and durable stage ordering. */
static unsigned int s_window_pages=256;
module_param(s_window_pages,uint,0400);
MODULE_PARM_DESC(s_window_pages,"Bound staged contiguous S pages (1..2048)");
/* 0 retains S; 1 permits F1 on proved future capacity only;
 * 2 prefers F1 for one-page windows, retaining S for all others. */
static unsigned int joint_policy;
module_param(joint_policy,uint,0400);
static unsigned int joint_fixed_pages=JOINT_FIXED_MAX;
module_param(joint_fixed_pages,uint,0400);
/* 1 is the canonical native affine check; 0/2 are ordinary proof
 * comparison controls, not changes to wire format or durability. */
static unsigned int admission_mode=1;
module_param(admission_mode,uint,0400);
static bool admission_trace;
module_param(admission_trace,bool,0400);
static unsigned int typed_delay_ms=30000;
module_param(typed_delay_ms,uint,0400);
struct typed_active {
    struct typed_work *w;
    struct typed_choice s;
    u64 generation;
    bool fixed_pipe;
};
static void rntfs_buffered_release_batch(struct rntfs_buffered_batch *b);
static void rntfs_buffered_error_locked(struct rntfs_sb *mnt,struct address_space *mapping,int rc);

/* The single admitted inode stays pinned from first successful admission
 * until shutdown, including across inactive gaps. This bounded pin ensures
 * lookup/refault never constructs a stale parser from unfinished HOME.
 * Only typed_epoch's target parser is mutable, under write_lock. */
static int typed_map(struct inode *inode,u64 epoch)
{
 const struct en_state *enp=((struct rntfs_sb *)inode->i_sb->s_fs_info)->profile;

    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct rntfs_file_data *data=inode->i_private;
    u64 phys=0,span=0;
    int rc;
    lockdep_assert_held(&mnt->write_lock);
    if(inode->i_ino!=SWAP_TARGET||inode->i_generation!=SWAP_TARGET_SEQ||
       !S_ISREG(inode->i_mode)||!data||!data->parser||data->resident||
       data->compression_unit||data->parser_charge||data->parser_bytes!=(joint_s_layout?rntfs_lab_file_state_size():rntfs_file_state_size())||inode->i_nlink!=1||
       i_size_read(inode)!=mnt->profile->logical[0]||data->typed_epoch!=epoch||mnt->typed_epoch!=epoch)
        return -EUCLEAN;
    rc=rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,0,mnt->profile->logical[0],&phys,&span);
    return rc==1&&phys==rphys(mnt,mnt->range_side,0)&&span>=B&&span<=(mnt->profile->tp*(u64)B)?0:-EUCLEAN;
}
/* Verify the complete preceding immutable WAL, its currently materialized
 * DATA and full native FILE home using the independently admitted map.
 * Bounds are retained from the validated batch, not disk-supplied LBAs.
 * Coherent completion does not assert persistence; only fence() does. */
static int pipe_verify(struct super_block *sb,const struct typed_active *a,struct typed_work *scratch)
{
    struct rntfs_sb *mnt=sb->s_fs_info;const struct typed_work *src=a->w;
    size_t i,n=src->pipe_count,pages;u64 at=joint_bank(mnt->profile,a->generation);int rc;
    const u8 *payload=src->fixed_payload;
    if(!a->fixed_pipe||!mnt->sp_crc||!n||n>JOINT_FIXED_MAX||src->pipe_first>=PS_N||
       n>PS_N-src->pipe_first||a->generation!=mnt->typed_epoch||
       src->new_layout!=mnt->typed_layout||mnt->sc_layout!=mnt->typed_layout||
       memcmp(mnt->sc_mask,src->next,496)||
       memcmp(src->next,mnt->range_side,RMASK))return -EUCLEAN;
    pages=2*n;
    if(src->packed_bytes){
        if(src->packed_bytes>(2*n-1)*B)return -EUCLEAN;
        pages=DIV_ROUND_UP(src->packed_bytes,B);payload=src->desc;
    }
    for(i=0;i<pages;i++){
        rc=rntfs_read_disk(sb,at+i*B,scratch->a,B);if(rc)return rc;
        if(memcmp(scratch->a,payload+i*B,B))return -EUCLEAN;
    }
    for(i=0;i<n;i++){
        u64 p=rphys(mnt,src->next,src->pipe_first+i);
        if(p==U64_MAX)return -EUCLEAN;
        rc=rntfs_read_disk(sb,p,scratch->a,B);if(rc)return rc;
        if(memcmp(scratch->a,src->fixed_payload+(n+i)*B,B)||
           cpu_to_le32(typed_crc(scratch->a,B))!=mnt->sp_crc[src->pipe_first+i])return -EUCLEAN;
    }
    return home_check(sb,scratch,src->expected_new,src->expected_new,false);
}
static int typed_drain_locked(struct rntfs_sb *mnt,const char *who)
{
    struct typed_active *a=mnt->typed_pending;
    struct inode *inode=mnt->typed_pin;
    int rc;
    lockdep_assert_held(&mnt->write_lock);
    if(!a)return 0;
    if(mnt->write_failed)return -EIO;
    if(!inode||a->generation!=mnt->typed_epoch||a->s.state!=ACTIVE||
       a->generation!=a->s.old_epoch+1||typed_map(inode,a->generation))return -EUCLEAN;
    if(a->fixed_pipe){
        /* All DATA and FILE HOME have already completed. Fence the
         * coherent native bytes before publishing the durable C.
         * No bank can be reclaimed while this checkpoint is in flight. */
        rc=pipe_verify(inode->i_sb,a,a->w);if(rc)return rc;
        rc=fence(inode->i_sb);if(rc)return rc;
        rc=super_gain(inode->i_sb,a->w);
        if(!rc)pr_info("F_PIPE_DRAIN epoch=%llu\n",a->generation);
    }else rc=ss_home(inode->i_sb,a->w);
    if(rc)return rc;
    pr_info("TYPED_DRAIN actor=%s epoch=%llu\n",who,a->generation);
    mnt->typed_pending=NULL;
    kvfree(a->w);kfree(a);
    return 0;
}
static void typed_worker(struct work_struct *work)
{
    struct rntfs_sb *mnt=container_of(to_delayed_work(work),struct rntfs_sb,typed_drain_work);
    int rc;
    mutex_lock(&mnt->write_lock);
    if(!mnt->redo_closing&&mnt->typed_pending&&!mnt->write_failed){
        /* Harness-only quiescent cut. Holding write_lock makes later HOME
         * impossible even if host serial collection is delayed. */
        if((ownership_cut==6&&mnt->typed_epoch==1)||(ownership_cut==14&&mnt->typed_epoch==2)){
            mutex_unlock(&mnt->write_lock);return;
        }
        rc=typed_drain_locked(mnt,"worker");
        if(rc){
            if(mnt->typed_pin)rntfs_buffered_error_locked(mnt,mnt->typed_pin->i_mapping,rc);
            else rntfs_latch_write_failed_locked(mnt);
        }
    }
    mutex_unlock(&mnt->write_lock);
}
/* CRC32 is linear before final XOR. For finalized CRC values A,B,
 * CRC(A || page_B) is shift_4096(A) xor CRC(page_B). Build the fixed
 * GF(2) shift table with the same kernel CRC implementation, once from
 * 32 basis vectors and a zero page. All native wire digests are unchanged.
 * The independent cold verifier still recomputes payload directly. */
static void borrow_crc_init(struct rntfs_buffered_batch *b,u8 *zero)
{
    u32 basis[32];unsigned int i,j,k;
    memset(zero,0,B);
    for(i=0;i<32;i++)basis[i]=crc32_le(1U<<i,zero,B);
    for(i=0;i<4;i++)for(j=0;j<256;j++){
        u32 x=0;
        for(k=0;k<8;k++)if(j&(1U<<k))x^=basis[8*i+k];
        b->crc_shift[i][j]=x;
    }
}
static u32 borrow_crc_join(const struct rntfs_buffered_batch *b,u32 a,u32 c)
{
    return c^b->crc_shift[0][a&255]^b->crc_shift[1][(a>>8)&255]^
             b->crc_shift[2][(a>>16)&255]^b->crc_shift[3][a>>24];
}
static int typed_buffered_setup(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    if(PAGE_SIZE!=B||typed_delay_ms>60000||joint_policy>2||admission_mode>2||!joint_fixed_pages||joint_fixed_pages>JOINT_FIXED_MAX||mnt->redo||mnt->journal||mnt->redo_async)return -EOPNOTSUPP;
    size_t cap;
    if((joint_fixed_pack&&(!joint_fixed_pipeline||!joint_fixed_wave))||
       (joint_fixed_late_checkpoint&&!joint_fixed_pipeline))return -EOPNOTSUPP;
    if(!s_window_pages||s_window_pages>EN_MAX_RESERVE_PAGES ||
       PS_K>RNTFS_ARENA_WB_PAGES)return -EOPNOTSUPP;
    cap=min_t(size_t,PS_K-!!(mnt->profile->logical[0]%B),s_window_pages);
    if(borrow_folios&&!extent_submit)return -EOPNOTSUPP;
    mnt->buffered_work=kvzalloc(struct_size(mnt->buffered_work,data,borrow_folios?0:cap*B),GFP_NOFS);
    mnt->redo_scratch=kmalloc(B,GFP_NOFS);
    if(extent_submit){mnt->extent_io=kvzalloc(sizeof(*mnt->extent_io),GFP_NOFS);if(!mnt->extent_io)return -ENOMEM;}
    mnt->time_folio=kvcalloc(PS_N,sizeof(*mnt->time_folio),GFP_NOFS);
    if(!mnt->time_folio||!mnt->buffered_work||!mnt->redo_scratch)return -ENOMEM;
    mnt->buffered_work->borrowed=borrow_folios;
    if(borrow_folios)borrow_crc_init(mnt->buffered_work,mnt->redo_scratch);
    pr_info("S_SOURCE borrowed=%d stage_bytes=%zu\n",borrow_folios,borrow_folios?0:cap*B);
    mnt->time_call.rank=get_unaligned_le64(mnt->range_side+496);
    mnt->buffered_work->capacity=cap;
    mnt->buffered_work->member_capacity=RNTFS_ARENA_WB_MEMBERS;
    INIT_DELAYED_WORK(&mnt->typed_drain_work,typed_worker);
    mnt->typed_ready=true;mnt->redo_buffered=true;mnt->redo_buffered_full_page=true;
    return 0;
}
static ssize_t typed_buffered_write_iter(struct kiocb *iocb,struct iov_iter *from)
{
 const struct en_state *enp=((struct rntfs_sb *)file_inode(iocb->ki_filp)->i_sb->s_fs_info)->profile;

    struct inode *inode=file_inode(iocb->ki_filp);
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct rntfs_file_data *data=inode->i_private;
    size_t count=iov_iter_count(from);
    ssize_t rc=-EOPNOTSUPP;
    if(!mnt->typed_ready||inode->i_ino!=SWAP_TARGET||!is_sync_kiocb(iocb)||
       (iocb->ki_flags&~(IOCB_WRITE|IOCB_SYNC|IOCB_DSYNC))||iocb->private||iocb->ki_write_stream||
       iocb->ki_pos<0||iocb->ki_pos>mnt->profile->logical[0]||count>mnt->profile->logical[0]-iocb->ki_pos)return rc;
    if(!count)return 0;
    if(iocb->ki_pos+count>rlimit(RLIMIT_FSIZE))return -EFBIG;
    inode_lock(inode);mutex_lock(&mnt->write_lock);
    if(mnt->write_failed||mnt->redo_closing||sb_rdonly(inode->i_sb)||bdev_read_only(inode->i_sb->s_bdev)){
        rc=-EIO;goto out;
    }
    rc=typed_map(inode,mnt->typed_epoch);if(rc)goto refuse;
    if(!mnt->typed_pin){
        mnt->typed_pin=igrab(inode);
        if(!mnt->typed_pin){rc=-ESTALE;goto refuse;}
        pr_info("TYPED_PIN ino=%lu generation=%u epoch=%llu\n",inode->i_ino,inode->i_generation,mnt->typed_epoch);
    }
    if(mnt->typed_pin!=inode){rc=-EUCLEAN;goto refuse;}
    if(mnt->time_call.rank==U64_MAX){rc=-EOVERFLOW;goto out;}
    rc=rntfs_ticks(current_time(inode),&mnt->time_call.ticks);if(rc)goto out;
    ++mnt->time_call.rank;
    WRITE_ONCE(data->write_verified,true);
    mutex_unlock(&mnt->write_lock);
    /* Generic VFS now owns all dirty accounting and throttling. Never
     * acquire, invalidate or wait for page folios under write_lock. */
    rc=generic_perform_write(iocb,from);
    if(rc>0){atomic64_inc(&mnt->buffered_calls);atomic64_add(rc,&mnt->buffered_bytes);}
    inode_unlock(inode);
    return rc>0?generic_write_sync(iocb,rc):rc;
refuse:
    rntfs_buffered_error_locked(mnt,inode->i_mapping,rc);
out:
    mutex_unlock(&mnt->write_lock);inode_unlock(inode);return rc;
}

struct future_proof {unsigned int runs,lookups;};
static int proof_check_run(struct rntfs_sb *mnt,const void *future,size_t v,u64 base,size_t count,
                           struct future_proof *p)
{
    u64 live=0,left=0;int rc;
    if(base==U64_MAX||!count||v>=PS_N||count>PS_N-v||++p->runs>(joint_s_layout?S_NATIVE_RUNS:32))return -EUCLEAN;
    rc=rntfs_lab_cached_alloc_piece(mnt->parser,future,v*B,mnt->profile->logical[0],&live,&left);
    if(rc!=1||base!=live||left!=count*(u64)B)return -EUCLEAN;
    return 0;
}
/* Retain the #57 every-page exhaustive check as an independent ordinary
 * comparison witness, including the original extra first-page lookup. */
static u64 proof_addr(struct rntfs_sb *mnt,const u8 *mask,size_t v,struct future_proof *p)
{
    p->lookups++;return rphys(mnt,mask,v);
}
static int prove_linear(struct rntfs_sb *mnt,const u8 *mask,const void *future,struct future_proof *p)
{
    size_t i=0;
    while(i<PS_N){
        size_t end=i+1;u64 base=proof_addr(mnt,mask,i,p),again;
        while(end<PS_N&&proof_addr(mnt,mask,end,p)==base+(end-i)*B)end++;
        again=proof_addr(mnt,mask,i,p);
        if(again!=base||proof_check_run(mnt,future,i,again,end-i,p))return -EUCLEAN;
        i=end;
    }
    return 0;
}
/* Compose independent native origin pieces into maximal physical runs.
 * Every target VCN is covered exactly once by an affine interval, even
 * across an owner exchange or a non-contiguous origin. The native parser
 * must return the same start AND entire maximal allocated run length.
 * Neither a sampled page nor an unverified native run can pass. */
static int prove_affine(struct rntfs_sb *mnt,const u8 *mask,const void *future,struct future_proof *p)
{
    size_t v=0,start=0,len=0,n;u64 base=0,disk;int rc;
    while(v<PS_N){
        p->lookups++;
        rc=rphys_piece(mnt,mask,v,&disk,&n);if(rc)return rc;
        if(len&&disk!=base+len*(u64)B){
            rc=proof_check_run(mnt,future,start,base,len,p);if(rc)return rc;
            len=0;
        }
        if(!len){start=v;base=disk;}
        if(!n||n>PS_N-v)return -EUCLEAN;
        len+=n;v+=n;
    }
    if(v!=PS_N||!len)return -EUCLEAN;
    return proof_check_run(mnt,future,start,base,len,p);
}
static int prove_future(struct rntfs_sb *mnt,const u8 *mask,const void *future)
{
    struct future_proof old={},now={};int rc;u64 t0,dt;
    if(admission_mode!=1){
        t0=admission_trace?ktime_get_ns():0;
        rc=prove_linear(mnt,mask,future,&old);if(rc)return rc;
        if(admission_trace){dt=ktime_get_ns()-t0;pr_info("NATIVE_PROOF mode=0 pages=%zu runs=%u lookups=%u ns=%llu\n",PS_N,old.runs,old.lookups,dt);}
    }
    if(admission_mode!=0){
        t0=admission_trace?ktime_get_ns():0;
        rc=prove_affine(mnt,mask,future,&now);if(rc)return rc;
        if(admission_mode==2&&old.runs!=now.runs)return -EUCLEAN;
        if(admission_trace){dt=ktime_get_ns()-t0;pr_info("NATIVE_PROOF mode=1 pages=%zu runs=%u lookups=%u ns=%llu\n",PS_N,now.runs,now.lookups,dt);}
    }
    return 0;
}
/* The common native admission boundary for S and F. Do not remove the
 * complete origin census or the exact current checkpoint comparison:
 * this optimization changes only how the full future parser is proved. */
static int native_future_admit(struct inode *inode,struct typed_work *w,void *future,size_t mapsz)
{
    struct super_block *sb=inode->i_sb;struct rntfs_sb *mnt=sb->s_fs_info;int rc;
    const struct en_state *enp=mnt->profile;
    u64 t0=admission_trace?ktime_get_ns():0,t1,t2,t3,t4;
    rc=super_checkpoint_group(mnt,w);if(rc)return rc;
    if(mnt->typed_pending&&mnt->typed_pending->fixed_pipe){
        /* C may lag, but actual native HOME is the prior immutable
         * decision. Verify it and its complete retained WAL, then use
         * the exact independently reconstructed previous native FILE
         * for HOME's unchanged-group optimization. */
        struct typed_active *p=mnt->typed_pending;
        if(w->new_layout!=w->old_layout||
           memcmp(p->w->expected_new,w->expected_old,SWAP_GROUPS*B))return -EUCLEAN;
        rc=pipe_verify(sb,p,w);if(rc)return rc;
        memcpy(w->sc_home,w->expected_old,SWAP_GROUPS*B);
    }else{
        rc=home_check(sb,w,w->sc_home,w->sc_home,false);if(rc)return rc;
    }
    t1=admission_trace?ktime_get_ns():0;
    rc=rntfs_cache_file_checked_record(mnt->parser,inode->i_generation,w->decoded,future,mapsz,w->a);
    if(rc)return rc>0?-EUCLEAN:rc;
    t2=admission_trace?ktime_get_ns():0;
    rc=prove_future(mnt,w->next,future);if(rc)return rc;
    t3=admission_trace?ktime_get_ns():0;
    rc=origin_audit(sb,w);if(rc)return rc;
    if(admission_trace){t4=ktime_get_ns();pr_info("NATIVE_ADMIT checkpoint_ns=%llu parser_ns=%llu proof_ns=%llu audit_ns=%llu total_ns=%llu\n",t1-t0,t2-t1,t3-t2,t4-t3,t4-t0);}
    return 0;
}

/* Publish one immutable, fully reconstructed logical file. Prior selected
 * layout is still checked cold and on each admission in this experiment;
 * do not reuse any earlier physical-target redo plan. No allocation or
 * fallible parser construction AFTER the ACTIVE decision. */
static int typed_publish_locked(struct inode *inode,struct rntfs_buffered_batch *batch)
{
    struct super_block *sb=inode->i_sb;struct rntfs_sb *mnt=sb->s_fs_info;
    struct rntfs_file_data *data=inode->i_private;
    struct typed_active *a=NULL;struct typed_work *w=NULL;u8 *future=NULL;
    struct typed_choice s={};struct ss_rec *decision=NULL;size_t mapsz=joint_s_layout?rntfs_lab_file_state_size():rntfs_file_state_size(),i,slot=0;
    u64 epoch=mnt->typed_epoch,fixed_phys[JOINT_FIXED_MAX]={};
    int rc=-EUCLEAN;u32 payload_sum=0;size_t first=0,wal_pages=0;bool fixed=false;
    const char *why="S";
    lockdep_assert_held(&mnt->write_lock);
    if(!mnt->sp_crc||mnt->typed_pin!=inode||typed_map(inode,epoch)||!mapsz||mapsz>4096)return rc;
    a=kzalloc(sizeof(*a),GFP_NOFS);w=kvzalloc(sizeof(*w),GFP_NOFS);future=kvzalloc(mapsz,GFP_NOFS);
    if(!a||!w||!future){rc=-ENOMEM;goto out;}
    if(epoch>=LIMIT_EPOCH){rc=-EOVERFLOW;goto out;}
    decision=kvzalloc(sizeof(*decision),GFP_NOFS);if(!decision){rc=-ENOMEM;goto out;}
    memcpy(w->prior,mnt->range_side,RMASK);
    first=folio_pos(batch->folios[0])/B;
    if(!batch->count||batch->count>PS_K||first>=PS_N||batch->count>PS_N-first){rc=-EOPNOTSUPP;goto out;}
    for(i=0;i<batch->count;i++)if(folio_pos(batch->folios[i])/B!=first+i){rc=-EUCLEAN;goto out;}
    if(!ps_valid(mnt->profile,w->prior))goto out;
    fixed=joint_policy==2&&batch->count<=joint_fixed_pages;
    if(fixed)why="small";
    else {
        if(joint_s_layout){
            const struct en_state *enp=mnt->profile;
            rc=rntfs_window_plan(mnt->parser,&mnt->fragment,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
                swap_group_at,SWAP_GROUPS,swap_initial_groups,w->prior,first,batch->count,joint_s_layout,w->decoded,w->next,&slot,w->range_plan,ARRAY_SIZE(w->range_plan));
        }else rc=rntfs_window_propose(PS_N,PS_K,!!(mnt->profile->logical[0]%B),w->prior,first,batch->count,w->next);
        if((rc==-EOPNOTSUPP||rc==-ENOSPC)&&joint_policy&&batch->count<=joint_fixed_pages){fixed=true;why=rc==-ENOSPC?"native-capacity":"relative-capacity";}
        else if(rc)goto out;
    }
    if(fixed){
        if(!joint_fixed_pipeline||!mnt->typed_pending||!mnt->typed_pending->fixed_pipe){
            rc=typed_drain_locked(mnt,"joint-f4");if(rc)goto out;
        }
        memcpy(w->next,w->prior,RMASK);
    }else if(!joint_fixed_late_checkpoint&&mnt->typed_pending&&mnt->typed_pending->fixed_pipe){
        /* The original conservative route drains before the pure builder.
         * The opt-in late path first asks whether a future S FILE fits. */
        rc=typed_drain_locked(mnt,"pipe-to-S");if(rc)goto out;
    }
    {
        u64 prev=get_unaligned_le64(w->prior+496);
        if(!batch->time_batch.rank){rc=-EUCLEAN;goto out;}
        if(prev>batch->time_batch.rank)memcpy(w->next+496,w->prior+496,16);
        else{put_unaligned_le64(batch->time_batch.rank,w->next+496);
             put_unaligned_le64(batch->time_batch.ticks,w->next+504);}
    }
    w->old_layout=mnt->typed_layout;
    w->new_layout=w->old_layout+!fixed;
    rc=expected(mnt,w,epoch);
    if(rc==-ENOSPC&&!fixed&&joint_policy&&batch->count<=joint_fixed_pages){
        /* Exact old proof succeeded; only the future builder's native
         * capacity failed. No payload or decision was written. */
        fixed=true;why="native-capacity";
        if(!joint_fixed_late_checkpoint||!mnt->typed_pending||!mnt->typed_pending->fixed_pipe){
            rc=typed_drain_locked(mnt,"joint-f4");if(rc)goto out;
        }
        memcpy(w->next,w->prior,496); /* retain the proposed content time */
        w->new_layout=w->old_layout;
        rc=expected(mnt,w,epoch);
    }
    if(rc)goto out;
    /* expected() only derives the immutable old/future FILE and guard.
     * Before actual admission/writes of a feasible S, checkpoint every
     * previous F. A capacity fallback leaves ownership unchanged. */
    if(!fixed&&mnt->typed_pending&&mnt->typed_pending->fixed_pipe){
        rc=typed_drain_locked(mnt,"pipe-to-S");if(rc)goto out;
    }
    rc=native_future_admit(inode,w,future,mapsz);if(rc)goto out;
    /* The complete future parser, physical destinations, preservation of
     * unrelated records and both possible masks are validated before OPEN. */
    batch->tail_valid=false;
    if(mnt->profile->logical[0]%B&&folio_pos(batch->folios[batch->count-1])/B==PS_N-1){
        size_t visible=mnt->profile->logical[0]%B;u64 dest=rphys(mnt,w->next,PS_N-1);
        /* Matched terminal ownership means neither hidden suffix can
         * become visible elsewhere. Preserve exact existing destination
         * physical suffix, not the zeroed logical pagecache slack.
         * Borrowed mode assembles only this one full physical page. */
        if(dest==U64_MAX){rc=-EUCLEAN;goto out;}
        rc=rntfs_read_disk(sb,dest,w->a,B);if(rc)goto out;
        if(batch->borrowed){
            struct folio *f=batch->folios[batch->count-1];const void *src;
            if(!folio_test_writeback(f)||!folio_test_uptodate(f)||folio_test_dirty(f)){rc=-EUCLEAN;goto out;}
            src=kmap_local_folio(f,0);memcpy(batch->tail_data,src,visible);kunmap_local(src);
            memcpy(batch->tail_data+visible,w->a+visible,B-visible);batch->tail_valid=true;
        }else memcpy(batch->data+(batch->count-1)*B+visible,w->a+visible,B-visible);
    }
    memcpy(w->sp_next,mnt->sp_crc,(PS_N*sizeof(*w->sp_next)));
    for(i=0;i<batch->count;i++){
        struct folio *f=batch->folios[i];
        u32 page_crc;
        if(batch->borrowed){
            const void *src;
            /* No re-lock/wait: a prospective mutator can be holding the
             * folio lock while waiting for this exact WB to complete. */
            if(!folio_test_writeback(f)||!folio_test_uptodate(f)||folio_test_dirty(f)){
                rc=-EUCLEAN;goto out;
            }
            if(batch->tail_valid&&i+1==batch->count)page_crc=typed_crc(batch->tail_data,B);
            else{src=kmap_local_folio(f,0);page_crc=typed_crc(src,B);kunmap_local(src);}
            payload_sum=borrow_crc_join(batch,payload_sum,page_crc);
        }else page_crc=typed_crc(batch->data+i*B,B);
        w->sp_next[folio_pos(f)/B]=cpu_to_le32(page_crc);
    }
    if(fixed){
        size_t n=batch->count;
        if(!n||n>joint_fixed_pages||n>JOINT_FIXED_MAX){rc=-EUCLEAN;goto out;}
        for(i=0;i<n;i++){
            u64 live,remaining;struct folio *f=batch->folios[i];u8 *old=w->fixed_payload+i*B,*new=w->fixed_payload+(n+i)*B;
            fixed_phys[i]=rphys(mnt,w->prior,first+i);
            if(fixed_phys[i]==U64_MAX||fixed_phys[i]!=rphys(mnt,w->next,first+i)){rc=-EUCLEAN;goto out;}
            rc=rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,(first+i)*B,mnt->profile->logical[0],&live,&remaining);
            if(rc!=1||live!=fixed_phys[i]||remaining<B){rc=-EUCLEAN;goto out;}
            rc=rntfs_read_disk(sb,fixed_phys[i],old,B);if(rc)goto out;
            if(cpu_to_le32(typed_crc(old,B))!=mnt->sp_crc[first+i]){rc=-EUCLEAN;goto out;}
            if(batch->borrowed){
                if(batch->tail_valid&&i+1==n)memcpy(new,batch->tail_data,B);
                else{const void *src=kmap_local_folio(f,0);memcpy(new,src,B);kunmap_local(src);}
            }else memcpy(new,batch->data+i*B,B);
            if(cpu_to_le32(typed_crc(new,B))!=w->sp_next[first+i]){rc=-EUCLEAN;goto out;}
        }
        decision->kind=joint_fixed_pipeline?2:1;decision->first=first;decision->fixed_count=n;
        w->pipe_first=first;w->pipe_count=n;
        decision->old_crc=typed_crc(w->fixed_payload,n*B);decision->wal_crc=typed_crc(w->fixed_payload,2*n*B);
        if(joint_fixed_pack){
            /* Full physical OLD+NEW already passed exact source checks.
             * Only a smaller, canonical lossless storage representation
             * may be chosen, and all old/new/whole digests remain raw. */
            rc=rntfs_fixed_pack(w->fixed_payload,2*n*B,w->desc,2*n*B);
            if(rc<0)goto out;
            if(rc){
                if(rc>(2*n-1)*B){rc=-EUCLEAN;goto out;}
                w->packed_bytes=rc;
                /* Walk the canonical decoded stripes and compare every
                 * byte to the original OLD+NEW before publishing D.
                 * The existing descriptor scratch holds the encoded
                 * bank; no extra per-transaction DATA allocation. */
                rc=rntfs_fixed_verify(w->desc,DIV_ROUND_UP(w->packed_bytes,B)*B,
                                      w->packed_bytes,w->fixed_payload,2*n*B);
                if(rc)goto out;
                decision->kind=3;decision->packed_bytes=w->packed_bytes;
                decision->packed_crc=typed_crc(w->desc,DIV_ROUND_UP(w->packed_bytes,B)*B);
            }
        }
    }
    if(fixed)wal_pages=w->packed_bytes?DIV_ROUND_UP(w->packed_bytes,B):2*batch->count;
    rc=ss_open(sb,w);if(rc)goto out;
    s=(struct typed_choice){.seq=epoch+1,.attempt=epoch+1,.old_epoch=epoch,.state=ACTIVE};
    if(fixed){
        /* Fully selected physical OLD+NEW -> fence -> one D -> fence.
         * Kind 1 fences DATA HOME separately; kind 2 completes DATA and
         * FILE HOME without claiming either stable until a later fence. */
        rc=joint_wal_write(sb,w,epoch+1,batch->count);if(rc)goto out;
        /* Before publishing D, the shared first fence has also made all
         * earlier completed native DATA and FILE HOME durable. The
         * selected bank was not touched. C can safely continue to lag. */
        if(joint_fixed_pipeline&&mnt->typed_pending)
            pr_info("F_PIPE_PRIOR_STABLE epoch=%llu\n",epoch);
        rc=ss_decide(sb,w,decision,epoch+1,typed_crc(w->fixed_payload+batch->count*B,batch->count*B));if(rc)goto out;
        if(joint_fixed_wave){
            /* The already admitted VCN-ordered, distinct physical
             * destinations can complete concurrently. The helper sorts
             * locks, pins coherent buffers, waits every completion and
             * reports all errors before the unchanged HOME fence. */
            rc=rntfs_write_disk_blocks(sb,fixed_phys,batch->count,
                                      w->fixed_payload+batch->count*B);if(rc)goto out;
        }else for(i=0;i<batch->count;i++){
            rc=rntfs_write_disk_raw(sb,fixed_phys[i],w->fixed_payload+(batch->count+i)*B,B);if(rc)goto out;
        }
        if(!joint_fixed_pipeline){rc=fence(sb);if(rc)goto out;}
    }else{
        rc=wf_data(sb,w->next,batch);if(rc)goto out;
        pr_info("RANGE_DATA pages=%zu bytes=%zu\n",batch->count,batch->count*(size_t)B);
        if(batch->borrowed)pr_info("S_BORROW_RANGE start=%llu pages=%zu\n",(unsigned long long)(folio_pos(batch->folios[0])/B),batch->count);
        rc=fence(sb);if(rc)goto out;
        rc=ss_decide(sb,w,decision,epoch+1,batch->borrowed?payload_sum:typed_crc(batch->data,batch->count*B));if(rc)goto out;
    }
    /* No operation can fail between durable ACTIVE and parser publication.
     * Pagecache data stays logically attached to the same inode. A cold
     * folio read under write_lock now consults this exact new parser. */
    memcpy(data->parser,future,mapsz);memcpy(mnt->range_side,w->next,RMASK);
    data->typed_epoch=++mnt->typed_epoch;
    mnt->typed_layout=w->new_layout;
    if(fixed){
        memcpy(mnt->sp_crc,w->sp_next,PS_N*sizeof(*w->sp_next));
        if(joint_fixed_pipeline){
            /* The stable D selects complete OLD+NEW. Native DATA has
             * completed above and FILE HOME completes here, so ordinary
             * cold folio reads and partial RMW use the latest bytes
             * without a special overlay. Do NOT claim these HOME writes
             * are stable yet, and do not advance durable C yet. */
            rc=ss_home_write(sb,w);if(rc)goto out;
            rc=home_check(sb,w,w->expected_new,w->expected_new,false);if(rc)goto out;
            a->w=w;a->s=s;a->generation=mnt->typed_epoch;a->fixed_pipe=true;
            if(mnt->typed_pending){
                struct typed_active *old=mnt->typed_pending;
                if(!old->fixed_pipe){rc=-EUCLEAN;goto out;}
                kvfree(old->w);kfree(old);
            }
            mnt->typed_pending=a;a=NULL;w=NULL;
            mod_delayed_work(system_dfl_wq,&mnt->typed_drain_work,msecs_to_jiffies(typed_delay_ms));
            pr_info("F_PIPE_ACK epoch=%llu checkpoint=%llu\n",mnt->typed_epoch,mnt->sc_epoch);
        }else{
            if(mnt->typed_pending){rc=-EUCLEAN;goto out;}
            rc=ss_home(sb,w);if(rc)goto out;
        }
        pr_info("JOINT_ROUTE epoch=%llu F first=%zu pages=%zu reason=%s\n",mnt->typed_epoch,first,batch->count,why);
        if(joint_fixed_trace)pr_info("F4_TRANSPORT wave=%u payload_pages=%zu home_pages=%zu completion_groups=%zu\n",
                joint_fixed_wave,wal_pages,batch->count,
                joint_fixed_wave?(size_t)2:wal_pages+batch->count);
        goto out;
    }
    pr_info("JOINT_ROUTE epoch=%llu S first=%zu pages=%zu reason=S\n",mnt->typed_epoch,first,batch->count);
    if(joint_s_layout)pr_info("S_INTERVAL epoch=%llu reserve=%zu\n",mnt->typed_epoch,slot);
    a->w=w;a->s=s;a->generation=mnt->typed_epoch;
    /* The worker holds write_lock for all native I/O. It either already
     * finished or has not started: no inaccessible half-finished HOME. */
    if(mnt->typed_pending){struct typed_active *old=mnt->typed_pending;
        pr_info("SUPER_SUPERSEDED epoch=%llu by=%llu\n",old->generation,a->generation);
        kvfree(old->w);kfree(old);
    }
    memcpy(mnt->sp_crc,w->sp_next,(PS_N*sizeof(*w->sp_next)));
    mnt->typed_pending=a;w=NULL;a=NULL;
    mod_delayed_work(system_dfl_wq,&mnt->typed_drain_work,msecs_to_jiffies(typed_delay_ms));
    pr_info("TYPED_BUFFERED_ACTIVE attempt=%llu epoch=%llu\n",s.attempt,mnt->typed_epoch);
    rc=0;
out:kvfree(decision);kvfree(future);kvfree(w);kfree(a);return rc;
}

/* Capture is by logical offset and stable owner identity, not stale LCN.
 * Full coverage directly borrows the immutable batch. A partial batch
 * overlays only captured folios onto the latest committed target bytes.
 * Uncaptured (possibly newer) dirty folios stay in the VM for a later WB.
 * Folio refs/writeback bits held by caller until outcome known. */
static int typed_buffered_commit(struct address_space *mapping,struct rntfs_buffered_batch *b)
{
    struct inode *inode=mapping->host;struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;struct rntfs_file_data *d=inode->i_private;
    size_t i,j,at=0;u64 end=0;
    int rc=-EUCLEAN;
    lockdep_assert_held(&mnt->buffered_wb_lock);
    mutex_lock(&mnt->write_lock);
    if(mnt->write_failed||mnt->redo_closing){rc=-EIO;goto out;}
    if(!mnt->typed_ready||mnt->typed_pin!=inode||!d||!d->write_verified||typed_map(inode,mnt->typed_epoch))goto out;
    if(!b->count||!b->nr||b->count>b->capacity||b->nr>b->member_capacity||
       b->borrowed!=borrow_folios||(b->borrowed&&!extent_submit))goto out;
    for(i=0;i<b->nr;i++){
        const struct rntfs_epoch_member *m=&b->items[i];
        if(m->file_state!=d->parser||m->owner!=inode->i_ino||m->sequence!=inode->i_generation||
           !m->slots||m->slots>RNTFS_BUFFERED_MEMBER_PAGES||at>b->count||m->slots>b->count-at||
           !IS_ALIGNED(m->off,B)||m->off<end||m->off>=mnt->profile->logical[0]||m->len!=min_t(u64,m->slots*B,mnt->profile->logical[0]-m->off)||
           m->input!=(b->borrowed?NULL:b->data+at*B)||m->plan!=b->plan+at)goto out;
        for(j=0;j<m->slots;j++){
            struct folio *f=b->folios[at+j];
            if(!f||f->mapping!=mapping||folio_size(f)!=B||!folio_test_writeback(f)||folio_pos(f)!=m->off+j*B||
               (b->borrowed&&(!folio_test_uptodate(f)||folio_test_dirty(f))))goto out;
        }
        end=m->off+m->len;at+=m->slots;
    }
    if(at!=b->count)goto out;
    /* Only one ACTIVE epoch; prior HOME+CLEAN before old extent reuse. */
    if(mnt->sc_epoch>mnt->typed_epoch){rc=-EUCLEAN;goto out;}
    if(mnt->typed_pending){
        struct typed_active *a=mnt->typed_pending;
        if(a->generation!=mnt->typed_epoch||a->s.state!=ACTIVE||a->s.old_epoch+1!=a->generation||mnt->sc_epoch>=a->generation){rc=-EUCLEAN;goto out;}
    }else if(mnt->sc_epoch!=mnt->typed_epoch){rc=-EUCLEAN;goto out;}
    if(mnt->typed_epoch-mnt->sc_epoch>=SUPER_DEPTH){rc=typed_drain_locked(mnt,"depth");if(rc)goto out;}
    rc=typed_publish_locked(inode,b);
    if(!rc){
        mnt->buffered_epochs++;mnt->buffered_pages+=b->count;mnt->buffered_members+=b->nr;
        mnt->buffered_max_pages=max_t(u64,mnt->buffered_max_pages,b->count);
        mnt->buffered_max_members=max_t(u64,mnt->buffered_max_members,b->nr);
        pr_info("TYPED_WB epoch=%llu pages=%zu members=%zu\n",mnt->typed_epoch,b->count,b->nr);
    }
out:
    if(rc)rntfs_buffered_error_locked(mnt,mapping,rc);
    mutex_unlock(&mnt->write_lock);rntfs_buffered_release_batch(b);return rc;
}
static void typed_shutdown(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct inode *pin;
    struct typed_active *a;
    int rc=0;
    if(!mnt->typed_ready)return;
    /* Pre-kill sync has full buffered admission; after its return never
     * schedule new work. VFS shutdown is already exclusive. */
    if(sb->s_root)rc=sync_filesystem(sb);
    mutex_lock(&mnt->write_lock);
    if(rc&&mnt->typed_pin)rntfs_buffered_error_locked(mnt,mnt->typed_pin->i_mapping,rc);
    if(rc)rntfs_latch_write_failed_locked(mnt);
    WRITE_ONCE(mnt->redo_closing,true);
    mutex_unlock(&mnt->write_lock);
    cancel_delayed_work_sync(&mnt->typed_drain_work);
    mutex_lock(&mnt->write_lock);
    if(!mnt->write_failed)rc=typed_drain_locked(mnt,"unmount");else rc=-EIO;
    if(!rc)rc=ss_shutdown_after_home(sb);
    if(rc)pr_err("TYPED_UNCLEAN_SHUTDOWN=%d\n",rc);
    a=mnt->typed_pending;mnt->typed_pending=NULL;pin=mnt->typed_pin;mnt->typed_pin=NULL;
    mnt->typed_ready=false;
    pr_info("TYPED_SHUTDOWN epoch=%llu wb_epochs=%llu pages=%llu members=%llu errors=%llu fill_reads=%lld\n",
        mnt->typed_epoch,mnt->buffered_epochs,mnt->buffered_pages,mnt->buffered_members,mnt->buffered_errors,
        atomic64_read(&mnt->buffered_fill_reads));
    mutex_unlock(&mnt->write_lock);
    if(a){kvfree(a->w);kfree(a);}if(pin)iput(pin);
}
