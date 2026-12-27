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
#define CTL_BYTES ((4+2*DES_PAGES)*B)
#define INIT 0U
#define GUARD 1U
#define ACTIVE 2U
#define CLEAN_OLD 3U
#define CLEAN_NEW 4U
#define LIMIT_EPOCH 1000000ULL

static int ownership_cut;
module_param(ownership_cut,int,0400);
static bool swap_hidden(u64 n) { return n==SWAP_RESERVED || n==SWAP_CONTROL; }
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
extern int rntfs_typed_audit(void *,const void *,const u64 *,const u16 *,const u64 *,u64,u64,
    const u64 *,size_t,const u8 *,u64,u64,u64,const u8 *,u8 *,u8 *,u8 *);

struct typed_choice {u64 seq,attempt,old_epoch;u32 state,digest;};
struct typed_work {
    u8 desc[DES_BYTES],a[B],b[B],expected_old[2*B],expected_new[2*B],
       dirty_guard[2*B],decoded[1024],raw_plan[2*B],mft_bits[8192],vol_bits[B];
};
static u32 typed_crc(const u8 *p,size_t n) { return crc32_le(~0U,p,n)^~0U; }
static int fence(struct super_block *sb) { return blkdev_issue_flush(sb->s_bdev); }
static u64 desc_at(u64 attempt) { return SWAP_CTL+(4+(attempt%2)*DES_PAGES)*B; }
static u64 current_epoch(const struct typed_choice *s) { return s->old_epoch+(s->state==CLEAN_NEW); }
static bool same_choice(const struct typed_choice *a,const struct typed_choice *b)
{
    return a->seq==b->seq&&a->attempt==b->attempt&&a->old_epoch==b->old_epoch&&a->state==b->state&&a->digest==b->digest;
}
static bool valid_choice(const struct typed_choice *s,unsigned int bank)
{
    if(s->state==INIT)return !s->seq&&!s->attempt&&!s->old_epoch&&!s->digest&&!bank;
    return s->state<=CLEAN_NEW&&s->attempt>0&&s->attempt<=LIMIT_EPOCH&&s->old_epoch<s->attempt&&
        s->seq>=s->attempt&&s->seq<=LIMIT_EPOCH*3&&s->seq%2==bank;
}
static void marker(u8 *out,const struct typed_choice *s)
{
    memset(out,0,B);
    memcpy(out,"RNSW4K02",8);memcpy(out+8,swap_cookie,32);
    put_unaligned_le32(2,out+40);put_unaligned_le32(s->state,out+44);
    put_unaligned_le64(s->seq,out+48);put_unaligned_le64(s->attempt,out+56);
    put_unaligned_le64(s->old_epoch,out+64);put_unaligned_le32(s->digest,out+72);
    put_unaligned_le32(typed_crc(out,B-4),out+B-4);
}
static int select_marker(struct super_block *sb,struct typed_work *w,struct typed_choice *latest)
{
    struct typed_choice seen[4]={};bool valid[4]={},found=false;unsigned int i,j;int rc;
    for(i=0;i<4;i++){
        struct typed_choice *s=&seen[i];
        rc=rntfs_read_disk(sb,SWAP_CTL+i*B,w->a,B);if(rc)return rc;
        if(memcmp(w->a,"RNSW4K02",8)||memcmp(w->a+8,swap_cookie,32)||
           typed_crc(w->a,B-4)!=get_unaligned_le32(w->a+B-4))continue;
        *s=(struct typed_choice){.state=get_unaligned_le32(w->a+44),.seq=get_unaligned_le64(w->a+48),
            .attempt=get_unaligned_le64(w->a+56),.old_epoch=get_unaligned_le64(w->a+64),.digest=get_unaligned_le32(w->a+72)};
        if(!valid_choice(s,i/2))return -EUCLEAN;
        marker(w->b,s);if(memcmp(w->a,w->b,B))return -EUCLEAN;
        for(j=0;j<i;j++)if(valid[j]&&seen[j].seq==s->seq&&!same_choice(&seen[j],s))return -EUCLEAN;
        valid[i]=true;
        if(!found||s->seq>latest->seq){*latest=*s;found=true;}
    }
    return found?0:-EUCLEAN;
}
static int pair(struct super_block *sb,struct typed_work *w,const struct typed_choice *s)
{
    u64 p=SWAP_CTL+(s->seq%2)*2*B;int rc;
    if(!valid_choice(s,s->seq%2))return -EUCLEAN;
    marker(w->a,s);
    rc=rntfs_write_disk_raw(sb,p,w->a,B);if(rc)return rc;
    rc=rntfs_write_disk_raw(sb,p+B,w->a,B);if(rc)return rc;
    return fence(sb);
}
/* Warm stabilization: after a reliable flush and exact selected-state
 * validation, never touch a surviving valid copy merely to repair its
 * sibling. An interrupted repair must retain a selected decision even
 * when the replacement sector's CRC becomes invalid. A hard read EIO
 * remains conservative fail-closed, not a covered CRC erasure. */
static int stabilize(struct super_block *sb,struct typed_work *w,const struct typed_choice *s)
{
    u64 p=SWAP_CTL+(s->seq%2)*2*B;bool good[2]={};unsigned int i;int rc;
    rc=fence(sb);if(rc)return rc;
    marker(w->b,s);
    for(i=0;i<2;i++){
        rc=rntfs_read_disk(sb,p+i*B,w->a,B);if(rc)return rc;
        good[i]=!memcmp(w->a,w->b,B);
    }
    if(!good[0]&&!good[1])return -EUCLEAN;
    if(good[0]&&good[1])return 0;
    rc=rntfs_write_disk_raw(sb,p+(good[0]?B:0),w->b,B);if(rc)return rc;
    swap_pause(12);
    rc=fence(sb);if(rc)return rc;
    for(i=0;i<2;i++){
        rc=rntfs_read_disk(sb,p+i*B,w->a,B);if(rc)return rc;
        if(memcmp(w->a,w->b,B))return -EUCLEAN;
    }
    return 0;
}
static void desc_header(u8 *d,u64 guard_seq,u64 attempt,u64 epoch,u32 payload)
{
    memset(d,0,B);
    memcpy(d,"RNSWDS02",8);memcpy(d+8,swap_cookie,32);
    put_unaligned_le32(2,d+40);put_unaligned_le32(1,d+44); /* typed two-owner complete-run exchange */
    put_unaligned_le64(guard_seq,d+48);put_unaligned_le64(attempt,d+56);
    put_unaligned_le64(epoch,d+64);put_unaligned_le32(payload,d+72);put_unaligned_le32(SWAP_GROUPS,d+76);
    put_unaligned_le64(SWAP_TARGET,d+80);put_unaligned_le64(SWAP_RESERVED,d+88);put_unaligned_le64(SWAP_CONTROL,d+96);
    put_unaligned_le64(SWAP_BYTES,d+104);put_unaligned_le64(CTL_BYTES,d+112);
    put_unaligned_le64(swap_ranges[epoch%2],d+120);put_unaligned_le64(swap_ranges[1-epoch%2],d+128);
    put_unaligned_le64(swap_group_at[0],d+136);put_unaligned_le64(SWAP_GROUPS==2?swap_group_at[1]:0,d+144);
    put_unaligned_le64(SWAP_DIRTY_GROUP,d+152);put_unaligned_le64(SWAP_MIRROR_GROUP,d+160);
    put_unaligned_le64(SWAP_CONTROL_GROUP,d+168);
    put_unaligned_le16(SWAP_TARGET_SEQ,d+176);put_unaligned_le16(SWAP_RESERVED_SEQ,d+178);put_unaligned_le16(SWAP_CONTROL_SEQ,d+180);
}
#define OLD(w) ((w)->desc+B)
#define NEW(w) ((w)->desc+3*B)
#define MAIN_CLEAN(w) ((w)->desc+5*B)
#define MAIN_DIRTY(w) ((w)->desc+6*B)
#define MIRROR_CLEAN(w) ((w)->desc+7*B)
#define MIRROR_DIRTY(w) ((w)->desc+8*B)
static int expected(struct rntfs_sb *mnt,struct typed_work *w,u64 epoch)
{
    int rc=rntfs_typed_expected(mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
           SWAP_BYTES,epoch,swap_group_at,SWAP_GROUPS,swap_initial_groups,w->expected_old,w->decoded);
    if(rc)return rc;
    rc=rntfs_typed_expected(mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
           SWAP_BYTES,epoch+1,swap_group_at,SWAP_GROUPS,swap_initial_groups,w->expected_new,w->decoded);
    if(rc)return rc;
    return rntfs_typed_guard(mnt->parser,SWAP_DIRTY_GROUP,SWAP_MIRROR_GROUP,swap_guard_clean,w->dirty_guard);
}
/* Decode a selected descriptor independently of current torn home bytes.
 * Its image/location fields are never trusted just because CRCs agree.
 * The initial fixture's immutable witness + native parser derives both
 * allowed record generations, guard blocks and exact wire shape. */
static int load_desc(struct super_block *sb,struct typed_work *w,const struct typed_choice *s)
{
    struct rntfs_sb *mnt=sb->s_fs_info;u64 g,at;u32 payload;unsigned int i;int rc;
    at=desc_at(s->attempt);
    for(i=0;i<DES_PAGES;i++){rc=rntfs_read_disk(sb,at+i*B,w->desc+i*B,B);if(rc)return rc;}
    if(typed_crc(w->desc,DES_BYTES)!=s->digest)return -EUCLEAN;
    g=get_unaligned_le64(w->desc+48);payload=get_unaligned_le32(w->desc+72);
    if(!g||g>LIMIT_EPOCH*3-2||get_unaligned_le64(w->desc+56)!=s->attempt||
       get_unaligned_le64(w->desc+64)!=s->old_epoch||
       s->seq!=g+(s->state==GUARD?0:s->state==CLEAN_NEW?2:1))return -EUCLEAN;
    desc_header(w->a,g,s->attempt,s->old_epoch,payload);
    if(memcmp(w->a,w->desc,B))return -EUCLEAN;
    rc=expected(mnt,w,s->old_epoch);if(rc)return rc;
    if(memcmp(OLD(w),w->expected_old,2*B)||memcmp(NEW(w),w->expected_new,2*B)||
       memcmp(MAIN_CLEAN(w),swap_guard_clean,B)||memcmp(MIRROR_CLEAN(w),swap_guard_clean+B,B)||
       memcmp(MAIN_DIRTY(w),w->dirty_guard,B)||memcmp(MIRROR_DIRTY(w),w->dirty_guard+B,B))return -EUCLEAN;
    return 0;
}
static int home_check(struct super_block *sb,struct typed_work *w,const u8 *old,const u8 *new,bool mixed)
{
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
static int audit(struct super_block *sb,struct typed_work *w,u64 epoch,const u8 *homes)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    u64 owners[3]={SWAP_TARGET,SWAP_RESERVED,SWAP_CONTROL};
    u16 seq[3]={SWAP_TARGET_SEQ,SWAP_RESERVED_SEQ,SWAP_CONTROL_SEQ};
    u64 ranges[3]={swap_ranges[epoch%2],swap_ranges[1-epoch%2],SWAP_CTL};
    return rntfs_typed_audit(sb,mnt->parser,owners,seq,ranges,SWAP_BYTES,CTL_BYTES,
       swap_group_at,SWAP_GROUPS,homes,SWAP_DIRTY_GROUP,SWAP_MIRROR_GROUP,SWAP_CONTROL_GROUP,
       swap_guard_clean,w->a,w->mft_bits,w->vol_bits);
}
static int check_payload(struct super_block *sb,struct typed_work *w,u64 epoch)
{
    size_t i;u32 sum=~0U;int rc;
    for(i=0;i<SWAP_BYTES;i+=B){
        rc=rntfs_read_disk(sb,swap_ranges[(epoch+1)%2]+i,w->a,B);if(rc)return rc;
        sum=crc32_le(sum,w->a,B);
    }
    return (sum^~0U)==get_unaligned_le32(w->desc+72)?0:-EUCLEAN;
}
static int finish_home(struct super_block *sb,struct typed_work *w,struct typed_choice *s,bool hooks)
{
    unsigned int i;int rc;
    if(s->state!=ACTIVE)return -EUCLEAN;
    for(i=0;i<SWAP_GROUPS;i++){
        rc=rntfs_write_disk_raw(sb,swap_group_at[i],NEW(w)+i*B,B);if(rc)return rc;
        if(!i)swap_pause(hooks?5:7);
    }
    rc=fence(sb);if(rc)return rc;
    if(hooks)swap_pause(8);
    rc=home_check(sb,w,NEW(w),NEW(w),false);if(rc)return rc;
    /* Terminal clean certificate BEFORE restoring native clean flags.
     * A native mount after flags clear no longer sees a pending HOME. */
    s->state=CLEAN_NEW;s->seq++;
    rc=pair(sb,w,s);if(rc)return rc;
    if(hooks)swap_pause(9);
    return guard_write(sb,w,false,hooks);
}
static int prepare_view(struct super_block *sb,struct typed_work *w,struct typed_choice *s,bool *guard_clean)
{
    struct rntfs_sb *mnt=sb->s_fs_info;int rc;
    if(s->state==INIT){
        rc=expected(mnt,w,0);if(rc)return rc;
        rc=home_check(sb,w,w->expected_old,w->expected_old,false);if(rc)return rc;
        rc=guard_check(sb,w,false,true,guard_clean);if(rc)return rc;
        rc=audit(sb,w,0,w->expected_old);if(rc)pr_notice("TYPED_REFUSE_OWNER=%d\n",rc);
        return rc;
    }
    rc=load_desc(sb,w,s);if(rc){pr_notice("TYPED_REFUSE_DESC=%d\n",rc);return rc;}
    rc=guard_check(sb,w,s->state==ACTIVE,false,guard_clean);
    if(rc){pr_notice("TYPED_REFUSE_GUARD=%d\n",rc);return rc;}
    if(s->state==ACTIVE)rc=home_check(sb,w,OLD(w),NEW(w),true);
    else if(s->state==CLEAN_NEW)rc=home_check(sb,w,NEW(w),NEW(w),false);
    else rc=home_check(sb,w,OLD(w),OLD(w),false);
    if(rc){pr_notice("TYPED_REFUSE_HOME=%d\n",rc);return rc;}
    /* Inactive GUARD-to-CLEAN_OLD may contain arbitrary/unwritten shadow
     * DATA. Do not select or checksum it as user bytes. */
    if(s->state==ACTIVE||s->state==CLEAN_NEW){
        rc=check_payload(sb,w,s->old_epoch);if(rc){pr_notice("TYPED_REFUSE_DATA=%d\n",rc);return rc;}
    }
    rc=audit(sb,w,s->old_epoch+(s->state==ACTIVE||s->state==CLEAN_NEW),
       s->state==ACTIVE||s->state==CLEAN_NEW?NEW(w):OLD(w));
    if(rc)pr_notice("TYPED_REFUSE_OWNER=%d\n",rc);
    return rc;
}
static int swap_mount(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct typed_work *w=NULL;
    struct typed_choice s={};bool clean=false;int rc=-EUCLEAN;
    if(sb_rdonly(sb)||bdev_read_only(sb->s_bdev)||!mnt->experimental_overwrite||
       mnt->journal||mnt->redo||bdev_nr_bytes(sb->s_bdev)!=SWAP_VOLUME||
       bdev_logical_block_size(sb->s_bdev)!=512||bdev_physical_block_size(sb->s_bdev)!=4096)
        return -EOPNOTSUPP;
    w=kvzalloc(sizeof(*w),GFP_NOFS);if(!w)return -ENOMEM;
    rc=rntfs_read_disk(sb,0,w->a,sizeof(swap_boot));if(rc)goto out;
    if(memcmp(w->a,swap_boot,sizeof(swap_boot))){rc=-EUCLEAN;goto out;}
    rc=rntfs_read_disk(sb,SWAP_CONTROL_GROUP,w->a,B);if(rc)goto out;
    if(memcmp(w->a,swap_control_group,B)){rc=-EUCLEAN;goto out;}
    rc=fence(sb);if(rc)goto out;
    rc=select_marker(sb,w,&s);if(rc)goto out;
    rc=prepare_view(sb,w,&s,&clean);if(rc)goto out;
    rc=stabilize(sb,w,&s);if(rc)goto out;
    if(s.state==GUARD){
        s.seq++;s.state=CLEAN_OLD;
        rc=pair(sb,w,&s);if(rc)goto out;
        if(!clean){rc=guard_write(sb,w,false,false);if(rc)goto out;}
        pr_info("TYPED_ABORT attempt=%llu old_epoch=%llu\n",s.attempt,s.old_epoch);
    } else if(s.state==ACTIVE){
        rc=finish_home(sb,w,&s,false);if(rc)goto out;
        pr_info("TYPED_REPLAY epoch=%llu\n",current_epoch(&s));
    } else if(!clean){
        rc=guard_write(sb,w,false,false);if(rc)goto out;
        pr_info("TYPED_TERMINAL_GUARD_CLEAR epoch=%llu\n",current_epoch(&s));
    }
    rc=rntfs_typed_clean_volume(sb,mnt->parser,w->a);
    if(!rc)pr_info("TYPED_MOUNT state=%u seq=%llu attempt=%llu epoch=%llu\n",s.state,s.seq,s.attempt,current_epoch(&s));
out:kvfree(w);return rc;
}
static ssize_t swap_write(struct kiocb *iocb,struct iov_iter *from)
{
    struct inode *inode=file_inode(iocb->ki_filp);struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;struct rntfs_file_data *data=inode->i_private;
    struct address_space *mapping=inode->i_mapping;size_t count=iov_iter_count(from),mapsz=rntfs_file_state_size(),i;
    struct typed_work *w=NULL;u8 *input=NULL,*future=NULL;
    struct typed_choice selected={},s={};u64 epoch,phys=0,span=0,plan[2]={},at;u32 checksum;
    bool consumed=false,mutating=false,invalidating=false,clean=false;ssize_t rc=-EOPNOTSUPP;
    if(inode->i_ino!=SWAP_TARGET||inode->i_generation!=SWAP_TARGET_SEQ||
       !data||!data->parser||data->resident||data->compression_unit||data->parser_charge||
       inode->i_nlink!=1||i_size_read(inode)!=SWAP_BYTES||!mapsz||mapsz>4096||
       count!=SWAP_BYTES||iocb->ki_pos!=0||!is_sync_kiocb(iocb)||
       (iocb->ki_flags & ~(IOCB_WRITE|IOCB_SYNC|IOCB_DSYNC)))return rc;
    input=kvmalloc(count,GFP_NOFS);w=kvzalloc(sizeof(*w),GFP_NOFS);future=kvzalloc(mapsz,GFP_NOFS);
    if(!input||!w||!future){rc=-ENOMEM;goto free;}
    if(!copy_from_iter_full(input,count,from)){rc=-EFAULT;goto free;}
    consumed=true;checksum=typed_crc(input,count);
    inode_lock(inode);mutex_lock(&mnt->write_lock);
    if(mnt->write_failed||sb_rdonly(sb)||bdev_read_only(sb->s_bdev)){rc=-EIO;goto out;}
    filemap_invalidate_lock(mapping);invalidating=true;
    rc=filemap_write_and_wait(mapping);if(!rc)rc=invalidate_inode_pages2(mapping);if(rc)goto out;
    rc=fence(sb);if(rc)goto out;
    rc=select_marker(sb,w,&selected);if(rc)goto out;
    if(selected.state==GUARD||selected.state==ACTIVE||selected.attempt>=LIMIT_EPOCH){rc=-EUCLEAN;goto out;}
    rc=prepare_view(sb,w,&selected,&clean);if(rc)goto out;
    if(!clean){rc=-EUCLEAN;goto out;}
    epoch=current_epoch(&selected);
    rc=expected(mnt,w,epoch);if(rc)goto out;
    rc=rntfs_map_direct_span(mnt->parser,data->parser,0,B,&phys,&span);
    if(rc!=1||phys!=swap_ranges[epoch%2]||span!=SWAP_BYTES){rc=-EUCLEAN;goto out;}
    /* Dynamic actual groups derived from media. Compare the independent
     * canonical initial witness and audit both partitions BEFORE DATA. */
    rc=rntfs_swap_build_groups(sb,mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
       count,plan,w->raw_plan,w->decoded);
    if(rc!=SWAP_GROUPS){if(rc>=0)rc=-EUCLEAN;goto out;}
    for(i=0;i<SWAP_GROUPS;i++)if(plan[i]!=swap_group_at[i]||memcmp(w->raw_plan+i*B,w->expected_new+i*B,B)){rc=-EUCLEAN;goto out;}
    rc=rntfs_cache_file_checked_record(mnt->parser,inode->i_generation,w->decoded,future,mapsz,w->a);
    if(rc!=0){if(rc>0)rc=-EUCLEAN;goto out;}
    rc=rntfs_map_direct_span(mnt->parser,future,0,B,&phys,&span);
    if(rc!=1||phys!=swap_ranges[(epoch+1)%2]||span!=SWAP_BYTES){rc=-EUCLEAN;goto out;}
    rc=audit(sb,w,epoch+1,w->expected_new);if(rc)goto out;
    s=(struct typed_choice){.seq=selected.seq+1,.attempt=selected.attempt+1,.old_epoch=epoch,.state=GUARD};
    memset(w->desc,0,DES_BYTES);
    desc_header(w->desc,s.seq,s.attempt,epoch,checksum);
    memcpy(OLD(w),w->expected_old,2*B);memcpy(NEW(w),w->raw_plan,2*B);
    memcpy(MAIN_CLEAN(w),swap_guard_clean,B);memcpy(MIRROR_CLEAN(w),swap_guard_clean+B,B);
    memcpy(MAIN_DIRTY(w),w->dirty_guard,B);memcpy(MIRROR_DIRTY(w),w->dirty_guard+B,B);
    s.digest=typed_crc(w->desc,DES_BYTES);
    mutating=true;
    rc=stabilize(sb,w,&selected);if(rc)goto out;
    /* New attempt uses the opposite descriptor bank: selected predecessor
     * retains its complete descriptor until GUARD is durable. */
    at=desc_at(s.attempt);
    for(i=0;i<DES_PAGES;i++){rc=rntfs_write_disk_raw(sb,at+i*B,w->desc+i*B,B);if(rc)goto out;if(!i)swap_pause(13);}
    rc=fence(sb);if(rc)goto out;
    rc=pair(sb,w,&s);if(rc)goto out;
    swap_pause(1);
    /* Native dirty guard MUST be stable before modifying the reservation.
     * No normal native RW mount should start while HOME may be mixed.
     * This is advisory, not a substitute for exclusive mount and ACLs. */
    rc=guard_write(sb,w,true,true);if(rc)goto out;
    swap_pause(2);
    for(i=0;i<count;i+=B){rc=rntfs_write_disk_raw(sb,phys+i,input+i,B);if(rc)goto out;}
    rc=fence(sb);if(rc)goto out;
    swap_pause(3);
    s.state=ACTIVE;s.seq++;
    rc=pair(sb,w,&s);if(rc)goto out;
    swap_pause(4);
    rc=finish_home(sb,w,&s,true);if(rc)goto out;
    memcpy(data->parser,future,mapsz);data->write_verified=false;iocb->ki_pos=count;rc=count;
    pr_info("TYPED_KERNEL_COMMIT attempt=%llu epoch=%llu data=%zu home_blocks=%u\n",s.attempt,current_epoch(&s),count,SWAP_GROUPS);
out:
    if(rc<0&&(mutating||rc==-EUCLEAN||rc==-EIO)){WRITE_ONCE(mnt->write_failed,true);mapping_set_error(mapping,rc);}
    if(invalidating)filemap_invalidate_unlock(mapping);
    mutex_unlock(&mnt->write_lock);inode_unlock(inode);
free:
    if(rc<0&&consumed)iov_iter_revert(from,count);
    kvfree(future);kvfree(w);kvfree(input);return rc;
}
