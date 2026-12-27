/* SPDX-License-Identifier: GPL-2.0-only
 * Fixture-only native VFS experiment; included by guest_swap_gate.py in a
 * disposable source copy of RoadNTFS. Not a mount option or production ABI.
 * Generated swap_fixture.h anchors literal boot, MFT groups, reservation
 * and control identities, extents and exactly three permitted generations.
 */
#include <linux/crc32.h>
#include <linux/delay.h>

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
#define SWAP_BLOCK 4096
#define SWAP_MAXGEN 6
#include "guest_swap_extent.h"
extern int rntfs_swap_build_groups(void *,const void *,u64,u16,u64,u16,u64,u64 *,u8 *,u8 *);
static u32 swap_crc(const u8 *p,size_t n) { return crc32_le(~0U,p,n)^~0U; }
static void swap_cert(u8 *out,u64 g,u32 sum)
{
    memset(out,0,SWAP_BLOCK);
    memcpy(out,"RNSW4K01",8);
    memcpy(out+8,swap_cookie,sizeof(swap_cookie));
    put_unaligned_le64(g,out+40);
    put_unaligned_le32(sum,out+48);
    put_unaligned_le32(swap_crc(out,SWAP_BLOCK-4),out+SWAP_BLOCK-4);
}
static int swap_select(struct super_block *sb,u8 *a,u8 *b,u64 *latest,u32 *digest)
{
    bool found=false;unsigned int i;
    for(i=0;i<4;i++) {
        u64 g;u32 sum;int rc=rntfs_read_disk(sb,SWAP_CTL+i*SWAP_BLOCK,a,SWAP_BLOCK);
        if(rc)return rc; /* real read error is not silently treated as a torn marker */
        if(memcmp(a,"RNSW4K01",8)||memcmp(a+8,swap_cookie,sizeof(swap_cookie))||
           swap_crc(a,SWAP_BLOCK-4)!=get_unaligned_le32(a+SWAP_BLOCK-4))
            continue;
        g=get_unaligned_le64(a+40);sum=get_unaligned_le32(a+48);
        if(g>SWAP_MAXGEN||i/2!=g%2||(!(g%2)&&sum))return -EUCLEAN;
        swap_cert(b,g,sum);
        if(memcmp(a,b,SWAP_BLOCK))return -EUCLEAN;
        if(found&&g==*latest&&sum!=*digest)return -EUCLEAN;
        if(!found||g>*latest) {*latest=g;*digest=sum;found=true;}
    }
    return found?0:-EUCLEAN;
}
static int swap_fence(struct super_block *sb)
{
    return blkdev_issue_flush(sb->s_bdev);
}
static int swap_pair(struct super_block *sb,u8 *b,u64 g,u32 sum)
{
    u64 p=SWAP_CTL+(g%2)*2*SWAP_BLOCK;int rc;
    swap_cert(b,g,sum);
    rc=rntfs_write_disk_raw(sb,p,b,SWAP_BLOCK);if(rc)return rc;
    rc=rntfs_write_disk_raw(sb,p+SWAP_BLOCK,b,SWAP_BLOCK);if(rc)return rc;
    return swap_fence(sb);
}
/* All 4KiB MFT bystanders pinned by immutable fixture. Each torn HOME
 * logical-sector subset must consist of whole, old or new 512B sectors.
 * An arbitrary damaged bystander is not overwritten; refuse the mount.
 * Plan locations are compile-time fixture facts, never decision input.
 */
static int swap_groups(struct super_block *sb,u8 *b,unsigned int old,unsigned int next,bool mixed)
{
    unsigned int i,j;int rc;
    if(old>3||next>3)return -EUCLEAN;
    for(i=0;i<SWAP_GROUPS;i++) {
        rc=rntfs_read_disk(sb,swap_group_at[i],b,SWAP_BLOCK);if(rc)return rc;
        for(j=0;j<SWAP_BLOCK;j+=512)
            if(memcmp(b+j,swap_groups_data[old][i]+j,512)&&
               (!mixed||memcmp(b+j,swap_groups_data[next][i]+j,512))) return -EUCLEAN;
    }
    return 0;
}
static int swap_data_digest(struct super_block *sb,u8 *b,unsigned int owner,u32 expected)
{
    size_t i;u32 crc=~0U;
    for(i=0;i<SWAP_BYTES;i+=SWAP_BLOCK) {
        int rc=rntfs_read_disk(sb,swap_ranges[owner]+i,b,SWAP_BLOCK);if(rc)return rc;
        crc=crc32_le(crc,b,SWAP_BLOCK);
    }
    return (crc^~0U)==expected?0:-EUCLEAN;
}
static int swap_home(struct super_block *sb,u8 *b,unsigned int epoch,bool phase_hooks,const u8 *dynamic)
{
    unsigned int i;int rc;
    for(i=0;i<SWAP_GROUPS;i++) {
        /* Repeatedly copying the SAME fully known block is idempotent.
         * rntfs_write_disk_raw is coherent with subsequent parser reads. */
        rc=rntfs_write_disk_raw(sb,swap_group_at[i],dynamic?dynamic+i*SWAP_BLOCK:swap_groups_data[epoch][i],SWAP_BLOCK);
        if(rc)return rc;
        if(!i)swap_pause(phase_hooks?3:7);
    }
    rc=swap_fence(sb);if(rc)return rc;
    if(phase_hooks)swap_pause(4);
    rc=swap_pair(sb,b,2*epoch,0);if(rc)return rc;
    if(phase_hooks)swap_pause(5);
    return swap_groups(sb,b,epoch,epoch,false);
}
/* Before root is exposed or any scratch reuse. Exact independently
 * generated boot and control owner group. No arbitrary drive addresses,
 * no resize/namespace/mmap/direct/splice path in this build. */
static int swap_mount(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;u8 *a=NULL,*b=NULL;
    u64 g=0;u32 sum=0;unsigned int epoch;int rc=-EUCLEAN;
    if(sb_rdonly(sb)||bdev_read_only(sb->s_bdev)||!mnt->experimental_overwrite||
       mnt->journal||mnt->redo||bdev_nr_bytes(sb->s_bdev)!=SWAP_VOLUME||
       bdev_logical_block_size(sb->s_bdev)!=512||bdev_physical_block_size(sb->s_bdev)!=4096)
        return -EOPNOTSUPP;
    a=kmalloc(SWAP_BLOCK,GFP_NOFS);b=kmalloc(SWAP_BLOCK,GFP_NOFS);
    if(!a||!b){rc=-ENOMEM;goto out;}
    rc=rntfs_read_disk(sb,0,a,sizeof(swap_boot));if(rc)goto out;
    if(memcmp(a,swap_boot,sizeof(swap_boot))){rc=-EUCLEAN;goto out;}
    rc=rntfs_read_disk(sb,SWAP_CONTROL_GROUP,a,SWAP_BLOCK);if(rc)goto out;
    if(memcmp(a,swap_control_group,SWAP_BLOCK)){rc=-EUCLEAN;goto out;}
    rc=swap_fence(sb);if(rc)goto out; /* warm guard */
    rc=swap_select(sb,a,b,&g,&sum);if(rc)goto out;
    epoch=(g+1)/2;
    if(g%2) {
        rc=swap_groups(sb,a,epoch-1,epoch,true);if(rc){pr_notice("OWNERSHIP_REFUSE_GROUP=%d\n",rc);goto out;}
        rc=swap_data_digest(sb,a,epoch%2,sum);if(rc){pr_notice("OWNERSHIP_REFUSE_DATA=%d\n",rc);goto out;}
        rc=swap_home(sb,b,epoch,false,NULL);if(rc)goto out;
        pr_info("OWNERSHIP_REPLAY epoch=%u\n",epoch);
    } else {
        rc=swap_groups(sb,a,epoch,epoch,false);if(rc)goto out;
        pr_info("OWNERSHIP_CLEAN epoch=%u\n",epoch);
    }
out:kfree(a);kfree(b);return rc;
}
static ssize_t swap_write(struct kiocb *iocb,struct iov_iter *from)
{
    struct inode *inode=file_inode(iocb->ki_filp);
    struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct rntfs_file_data *data=inode->i_private;
    struct address_space *mapping=inode->i_mapping;
    size_t count=iov_iter_count(from),mapsz=rntfs_file_state_size(),i;
    u8 *input=NULL,*a=NULL,*b=NULL,*future=NULL,*reserved=NULL,*planned=NULL,*decoded=NULL;
    u64 plan[2]={};
    u64 g=0,phys=0,span=0;u32 sum=0;unsigned int epoch;
    bool consumed=false,mutating=false,invalidating=false;
    ssize_t rc=-EOPNOTSUPP;
    if(inode->i_ino!=SWAP_TARGET||inode->i_generation!=SWAP_TARGET_SEQ||
       !data||!data->parser||data->resident||data->compression_unit||data->parser_charge||
       inode->i_nlink!=1||i_size_read(inode)!=SWAP_BYTES||!mapsz||mapsz>4096||
       count!=SWAP_BYTES||iocb->ki_pos!=0||!is_sync_kiocb(iocb)||
       (iocb->ki_flags & ~(IOCB_WRITE|IOCB_SYNC|IOCB_DSYNC)))return rc;
    input=kvmalloc(count,GFP_NOFS);a=kmalloc(SWAP_BLOCK,GFP_NOFS);
    b=kmalloc(SWAP_BLOCK,GFP_NOFS);future=kvzalloc(mapsz,GFP_NOFS);reserved=kvzalloc(mapsz,GFP_NOFS);
    planned=kvzalloc(2*SWAP_BLOCK,GFP_NOFS);decoded=kmalloc(1024,GFP_NOFS);
    if(!input||!a||!b||!future||!reserved||!planned||!decoded){rc=-ENOMEM;goto free;}
    if(!copy_from_iter_full(input,count,from)){rc=-EFAULT;goto free;}
    consumed=true;
    inode_lock(inode);mutex_lock(&mnt->write_lock);
    if(mnt->write_failed||sb_rdonly(sb)||bdev_read_only(sb->s_bdev)){rc=-EIO;goto out;}
    /* Every logical reader holds mount write_lock for the full read;
     * readahead bypass, mmap, splice, raw user IO and all other writers
     * were disabled in the laboratory build. No page cache writeback
     * exists. The invalidate must succeed BEFORE any old home recycling. */
    filemap_invalidate_lock(mapping);invalidating=true;
    rc=filemap_write_and_wait(mapping);if(!rc)rc=invalidate_inode_pages2(mapping);
    if(rc)goto out;
    rc=swap_fence(sb);if(rc)goto out;
    rc=swap_select(sb,a,b,&g,&sum);if(rc)goto out;
    if(g%2||g>=SWAP_MAXGEN){rc=-EUCLEAN;goto out;}
    epoch=g/2+1;
    rc=swap_groups(sb,a,epoch-1,epoch-1,false);if(rc)goto out;
    rc=rntfs_map_direct_span(mnt->parser,data->parser,0,SWAP_BLOCK,&phys,&span);
    if(rc!=1||phys!=swap_ranges[(epoch-1)%2]||span!=SWAP_BYTES){rc=-EUCLEAN;goto out;}
    rc=rntfs_verify_overwrite(sb,mnt->parser,data->parser,inode->i_ino,inode->i_generation,a,b);
    if(rc)goto out;
    rc=rntfs_cache_file(sb,mnt->parser,SWAP_RESERVED,SWAP_RESERVED_SEQ,a,reserved,mapsz,b);
    if(rc!=0){if(rc>0)rc=-EUCLEAN;goto out;}
    rc=rntfs_map_direct_span(mnt->parser,reserved,0,SWAP_BLOCK,&phys,&span);
    if(rc!=1||phys!=swap_ranges[epoch%2]||span!=SWAP_BYTES){rc=-EUCLEAN;goto out;}
    rc=rntfs_verify_overwrite(sb,mnt->parser,reserved,SWAP_RESERVED,SWAP_RESERVED_SEQ,a,b);
    if(rc)goto out;
    /* The real Rust Volume exposes the original checked MFT geometry.
     * Derive a unique physical group plan and reciprocal runlists from
     * media, then require byte-for-byte agreement with independent Python
     * fixture output before attempting *any* mutation. */
    rc=rntfs_swap_build_groups(sb,mnt->parser,inode->i_ino,inode->i_generation,
         SWAP_RESERVED,SWAP_RESERVED_SEQ,count,plan,planned,decoded);
    if(rc!=SWAP_GROUPS){if(rc>=0)rc=-EUCLEAN;goto out;}
    for(i=0;i<SWAP_GROUPS;i++)
        if(plan[i]!=swap_group_at[i]||memcmp(planned+i*SWAP_BLOCK,swap_groups_data[epoch][i],SWAP_BLOCK)){
            rc=-EUCLEAN;goto out;
        }
    if(memcmp(decoded,swap_target_decoded[epoch],1024)){rc=-EUCLEAN;goto out;}
    /* Preallocate and independently parse the permitted future FILE state
     * before any media write; no postcommit OOM or parser replacement.
     * Raw template is pre-decoded in the synthetic builder, checked record
     * ABI is the same one used by actual RoadNTFS lookup. */
    rc=rntfs_cache_file_checked_record(mnt->parser,inode->i_generation,
         decoded,future,mapsz,a);
    if(rc!=0){if(rc>0)rc=-EUCLEAN;goto out;}
    rc=rntfs_map_direct_span(mnt->parser,future,0,SWAP_BLOCK,&phys,&span);
    if(rc!=1||phys!=swap_ranges[epoch%2]||span!=SWAP_BYTES){rc=-EUCLEAN;goto out;}
    mutating=true;
    /* Re-stabilize both old CLEAN copies before reusing prior selector
     * bank or old physical home. The new DATA is not yet a user file. */
    rc=swap_pair(sb,b,g,0);if(rc)goto out;
    /* Immutable source, independently proven exact scratch ownership. Only
     * scratch DATA is batched, never a marker/metadata block. rntfs_write_
     * disk_run holds every target BH, takes ascending locks, submits each
     * clean BH under a bounded plug, then waits *all* completions. No
     * retry on an EIO: before ACTIVE the former target remains unchanged.
     * Each call is completion only, not a durable joint commit. */
    if (phys != swap_ranges[epoch%2] || count != SWAP_BYTES ||
        count % RNTFS_BATCH || RNTFS_BATCH % SWAP_BLOCK) {
        rc=-EUCLEAN;goto out;
    }
    {
        unsigned passed=0,fallback=0;
        for(i=0;i<count;i+=SX_WINDOW){
            bool submitted=false;size_t k;
            rc=sx_window(sb,phys,swap_ranges[epoch%2],i,epoch,input+i,&submitted);
            if(rc==-EOPNOTSUPP&&!submitted) {
                /* No mutation or submission in THIS window. Earlier completed
                 * windows are never resubmitted. Any uncertain error latches. */
                fallback++;
                for(k=0;k<SX_WINDOW;k+=RNTFS_BATCH){
                    rc=rntfs_write_disk_run(sb,phys+i+k,input+i+k,RNTFS_BATCH);if(rc)goto out;
                }
            }else if(rc){goto out;}else{passed++;}
        }
        pr_info("OWNERSHIP_EXTENT windows=%u fallback=%u bytes=%zu\n",passed,fallback,count);
    }
    rc=swap_fence(sb);if(rc)goto out;
    swap_pause(1);
    sum=swap_crc(input,count);
    rc=swap_pair(sb,b,g+1,sum);if(rc)goto out;
    swap_pause(2);
    rc=swap_home(sb,b,epoch,true,planned);if(rc)goto out;
    /* Stable-address parser storage and no extant reader/BIO with old
     * physical offsets. Logical target folios were invalidated before
     * DATA and remain excluded by the same reader lock. */
    memcpy(data->parser,future,mapsz);
    data->write_verified=false;
    iocb->ki_pos=count;rc=count;
    pr_info("OWNERSHIP_KERNEL_COMMIT epoch=%u data=%zu home_blocks=%u rust_group=1\n",epoch,count,SWAP_GROUPS);
out:
    if(rc<0&&(mutating||rc==-EUCLEAN||rc==-EIO)){WRITE_ONCE(mnt->write_failed,true);mapping_set_error(mapping,rc);}
    if(invalidating)filemap_invalidate_unlock(mapping);
    mutex_unlock(&mnt->write_lock);inode_unlock(inode);
free:
    if(rc<0&&consumed)iov_iter_revert(from,count);
    kfree(decoded);kvfree(planned);kvfree(reserved);kvfree(future);kfree(a);kfree(b);kvfree(input);
    return rc;
}
