/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated READ-ONLY kernel cohort gate; no metadata sink.
 */
#define DIRECT_BUNDLE_MAX (24U<<20)
static const u8 *direct_seed __ro_after_init;
static size_t direct_seed_len __ro_after_init;
static u8 direct_pin[SHA256_DIGEST_SIZE] __ro_after_init;

extern size_t rntfs_direct_workspace_size(void);
extern int rntfs_direct_capture_verify(void *,const u8 *,const u8 *,size_t,u8 *,const u64 *,void *,size_t,u64 *);
void rntfs_direct_sha(const u8 *data,size_t len,u8 *out);
void rntfs_direct_sha(const u8 *data,size_t len,u8 *out){sha256(data,len,out);}

static int __init direct_read_initramfs(const char *name,u8 *dst,size_t bytes)
{
    struct file *f=filp_open(name,O_RDONLY|O_NOFOLLOW,0);
    loff_t at=0;ssize_t n;int rc=-EINVAL;
    if(IS_ERR(f))return PTR_ERR(f);
    if(S_ISREG(file_inode(f)->i_mode)&&i_size_read(file_inode(f))==bytes){
        n=kernel_read(f,dst,bytes,&at);
        rc=n==bytes?0:n<0?n:-EIO;
    }
    filp_close(f,NULL);return rc;
}
static int __init direct_load(void)
{
    struct file *f;loff_t size,at=0;ssize_t n;u8 *seed=NULL;
    u8 digest[SHA256_DIGEST_SIZE];int rc;
    // The expected hash is a separate trusted initramfs entry. It is
    // never taken from the block device or derived from the supplied seed.
    rc=direct_read_initramfs("/roadntfs-direct-pin",direct_pin,sizeof(direct_pin));
    if(rc)return rc;
    f=filp_open("/roadntfs-direct-seed",O_RDONLY|O_NOFOLLOW,0);
    if(IS_ERR(f))return PTR_ERR(f);
    rc=-EINVAL;
    if(!S_ISREG(file_inode(f)->i_mode))goto out;
    size=i_size_read(file_inode(f));if(size<=0||size>DIRECT_BUNDLE_MAX)goto out;
    seed=kvmalloc(size,GFP_KERNEL);if(!seed){rc=-ENOMEM;goto out;}
    n=kernel_read(f,seed,size,&at);
    if(n!=size){rc=n<0?n:-EIO;goto out;}
    sha256(seed,size,digest);
    if(memcmp(digest,direct_pin,sizeof(digest))){rc=-EKEYREJECTED;goto out;}
    // No interface publishes or mutates this private allocation after init.
    direct_seed=seed;direct_seed_len=size;seed=NULL;rc=0;
out:
    kvfree(seed);filp_close(f,NULL);return rc;
}

/* The synchronous caller holds write_lock (and mount is physically RO).
 * sb_bread supplies a referenced, current bdev BH. A positive BH ref
 * prevents try_to_free_buffers from detaching it; keep an additional
 * explicit folio ref during both locks. Validate all identity/state under
 * the folio lock then the BH lock, copy, release in reverse order. No
 * reference, raw bh_data pointer or lock crosses the Rust return boundary.
 * This is not a lease on an arbitrary writable device or any raw writer.
 */
int rntfs_direct_locked_read(void *ctx,u64 off,u8 *out,size_t count);
int rntfs_direct_locked_read(void *ctx,u64 off,u8 *out,size_t count)
{
    struct super_block *sb=ctx;struct rntfs_sb *mnt=sb->s_fs_info;u64 end;
    struct address_space *mapping=sb->s_bdev->bd_mapping;
    lockdep_assert_held(&mnt->write_lock);
    if(!sb_rdonly(sb)||!bdev_read_only(sb->s_bdev)||!out||!count||
       PAGE_SIZE!=4096||sb->s_blocksize!=4096||
       check_add_overflow(off,(u64)count,&end)||end>bdev_nr_bytes(sb->s_bdev))return -EUCLEAN;
    while(count){
        pgoff_t index=off>>12;size_t inner=off&4095,n=min_t(size_t,count,4096-inner);
        struct buffer_head *bh=sb_bread(sb,index);struct folio *f;int rc=-EUCLEAN;
        if(!bh)return -EIO;
        f=bh->b_folio;
        if(!f){brelse(bh);return -EUCLEAN;}
        folio_get(f);
        folio_lock(f);
        if(folio_mapping(f)!=mapping||f->index!=index||folio_size(f)!=4096||
           folio_test_writeback(f)||folio_test_dirty(f)||!folio_test_private(f)||
           folio_buffers(f)!=bh)goto release;
        lock_buffer(bh);
        if(census_bh_ok(sb,f,bh,index)){
            memcpy(out,bh->b_data+inner,n);rc=0;
        }
        unlock_buffer(bh);
release:
        folio_unlock(f);folio_put(f);brelse(bh);
        if(rc)return rc;
        out+=n;off+=n;count-=n;
    }
    return 0;
}
static int direct_mount_capture(struct super_block *sb,struct typed_work *w)
{
    struct rntfs_sb *mnt=sb->s_fs_info;const struct en_state *ep=mnt->profile;
    struct rntfs_info root={};size_t ws=rntfs_direct_workspace_size();
    u64 ids[9],report[12]={},start=ktime_get_ns();u8 digest[SHA256_DIGEST_SIZE];
    void *work=NULL;u8 *live_bytes=NULL;int rc=-ENOMEM;
    lockdep_assert_held(&mnt->write_lock);
    if(!direct_seed||!direct_seed_len||!ws||ws>65536)return -EOPNOTSUPP;
    rc=rntfs_info(sb,mnt->parser,5,w->a,B,&root);if(rc)return rc;
    if(!root.directory||!root.sequence)return -EUCLEAN;
    ids[0]=ep->id[0];ids[1]=ep->seq[0];ids[2]=5;ids[3]=root.sequence;
    ids[4]=bdev_nr_bytes(sb->s_bdev)/B;ids[5]=ep->id[1];ids[6]=ep->seq[1];
    ids[7]=ep->id[2];ids[8]=ep->seq[2];
    rc=-ENOMEM;work=kvzalloc(ws,GFP_NOFS);live_bytes=kvmalloc(direct_seed_len,GFP_NOFS);
    if(!work||!live_bytes)goto out;
    rc=rntfs_direct_capture_verify(sb,direct_seed,direct_pin,direct_seed_len,live_bytes,ids,work,ws,report);
    if(rc)goto out;
    sha256(live_bytes,direct_seed_len,digest);
    // This first gate accepts only initial clean native state. Future dirty
    // / updated snapshots require exact new home checks before admission.
    if(!report[11]||memcmp(digest,direct_pin,sizeof(digest))||
       memcmp(live_bytes,direct_seed,direct_seed_len)){rc=-EUCLEAN;goto out;}
    pr_info("DIRECT_COHORT bytes=%zu workspace=%zu initialized=%llu allocated=%llu streams=%llu physical=%llu sparse=%llu protected=%llu clusters=%llu comparisons=%llu keys=%llu index=%llu depth=%llu initial=%llu ns=%llu sha=%*phN\n",
        direct_seed_len,ws,report[0],report[1],report[2],report[3],report[4],report[5],report[6],
        report[7],report[8],report[9],report[10],report[11],ktime_get_ns()-start,32,digest);
out:
    kvfree(live_bytes);kvfree(work);return rc;
}

