/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated READ-ONLY committed view. No writable folios, mmap or splice.
 * copy_to_iter receives bytes from the same buffer whose CRC was checked.
 * Normal COW index enrollment and writes are separate prototype work.
 */
#include <linux/crc32.h>
#define LF_B 4096u
#define LF_N 4096u
static u32 lf_crc(const u8 *p,size_t n){return crc32_le(~0U,p,n)^~0U;}
static int lf_load(struct super_block *sb)
{
    struct rntfs_sb *m=sb->s_fs_info;u8 *scratch=NULL,*resident=NULL,*page=NULL,*raw=NULL;
    void *fm=NULL;size_t mapsz=rntfs_file_state_size();int rc=-ENOMEM;u8 banks;
    u16 count;unsigned int j;u32 last=0;
    if(!sb_rdonly(sb)||!bdev_read_only(sb->s_bdev)||!mapsz||mapsz>4096)return -EROFS;
    scratch=kmalloc(LF_B,GFP_KERNEL);resident=kmalloc(LF_B,GFP_KERNEL);raw=kmalloc(LF_B,GFP_KERNEL);page=kmalloc(LF_B,GFP_KERNEL);
    fm=kvzalloc(mapsz,GFP_KERNEL);m->lf_table=kvzalloc(LF_N*sizeof(*m->lf_table),GFP_KERNEL);
    if(!fm||!scratch||!resident||!page||!raw||!m->lf_table)goto out;
    rc=rntfs_cache_file(sb,m->parser,LF_META_INO,LF_META_SEQ,scratch,fm,mapsz,resident);if(rc){if(rc>0)rc=-EUCLEAN;goto out;}
    rc=rntfs_cached_read(sb,m->parser,fm,NULL,0,raw,LF_B);if(rc!=LF_B){if(rc>=0)rc=-EIO;goto out;}
    banks=raw[20];count=get_unaligned_le16(raw+22);
    if(memcmp(raw,"RNLEAF01",8)||get_unaligned_le64(raw+8)!=LF_EPOCH||banks>=16||raw[21]!=4||count>128||
       memchr_inv(raw+40+count*6,0,LF_B-4-(40+count*6))||lf_crc(raw,LF_B-4)!=get_unaligned_le32(raw+LF_B-4)){rc=-EUCLEAN;goto out;}
    for(j=0;j<4;j++){
        u64 at=1+2*j+((banks>>j)&1);
        rc=rntfs_cached_read(sb,m->parser,fm,NULL,at*LF_B,page,LF_B);if(rc!=LF_B){if(rc>=0)rc=-EIO;goto out;}
        if(lf_crc(page,LF_B)!=get_unaligned_le32(raw+24+4*j)){rc=-EUCLEAN;goto out;}
        memcpy(m->lf_table+j*1024,page,LF_B);
    }
    for(j=0;j<count;j++){
        const u8 *p=raw+40+6*j;u32 v=get_unaligned_le16(p);
        if(v>=LF_N||(j&&v<=last)){rc=-EUCLEAN;goto out;}
        m->lf_table[v]=cpu_to_le32(get_unaligned_le32(p+2));last=v;
    }
    if(lf_crc((u8 *)m->lf_table,LF_N*4)!=get_unaligned_le32(raw+16)){rc=-EUCLEAN;goto out;}
    atomic64_set(&m->lf_checked,0);
    pr_info("LEAF_COLD index_bytes=20480 target_data_bytes=0 overlay=%u epoch=%llu\n",count,(unsigned long long)LF_EPOCH);
    rc=0;
out:kvfree(fm);kfree(scratch);kfree(resident);kfree(page);kfree(raw);return rc;
}
static ssize_t lf_read(struct kiocb *io,struct iov_iter *to)
{
    struct inode *ino=file_inode(io->ki_filp);struct rntfs_sb *m=ino->i_sb->s_fs_info;
    struct rntfs_file_data *f=ino->i_private;loff_t pos=io->ki_pos;
    size_t done=0;ssize_t rc=0;u8 *buf;
    if(!sb_rdonly(ino->i_sb)||!f||!m->lf_table||ino->i_generation!=LF_TARGET_SEQ||i_size_read(ino)!=(u64)LF_N*LF_B)return -EUCLEAN;
    if(io->ki_flags&(IOCB_DIRECT|IOCB_NOWAIT|IOCB_HIPRI))return -EOPNOTSUPP;
    if(pos<0)return -EINVAL;
    if(pos>=(u64)LF_N*LF_B||!iov_iter_count(to))return 0;
    buf=kmalloc(LF_B,GFP_KERNEL);if(!buf)return -ENOMEM;
    while(iov_iter_count(to)&&pos<(u64)LF_N*LF_B){
        size_t v=pos/LF_B,within=pos%LF_B,n=min_t(size_t,LF_B-within,iov_iter_count(to)),copied;
        rc=rntfs_cached_read(ino->i_sb,m->parser,f->parser,f->resident,(u64)v*LF_B,buf,LF_B);
        if(rc!=LF_B){if(rc>=0)rc=-EIO;break;}
        if(lf_crc(buf,LF_B)!=le32_to_cpu(m->lf_table[v])){rc=-EIO;break;}
        atomic64_inc(&m->lf_checked);copied=copy_to_iter(buf+within,n,to);done+=copied;pos+=copied;
        if(copied!=n){rc=-EFAULT;break;}rc=0;
    }
    kfree(buf);io->ki_pos=pos;return done?(ssize_t)done:rc;
}
