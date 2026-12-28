#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Optional exact cold checksum transport, with the original verifier retained."""
from pathlib import Path
import build as ordinary
def build(dst):
    ordinary.build(dst)
    p=dst/'super_kernel.h';s=p.read_text()
    anchor='static int super_restore_vector(struct super_block *sb,struct typed_work *w,const struct ss_rec *d)'
    assert s.count(anchor)==1
    s=s.replace(anchor,'''/* Retain every logical checksum and final whole-vector check. Mount has
 * already proved native owner geometry and is not exposed to file writers.
 * A bounded batch holds the exact coherent buffers through completion and
 * digest; no second lookup/copy or speculative neighbouring DATA reads. */
#define RESTORE_WAVE_PAGES 256u
static bool restore_wave;
module_param(restore_wave,bool,0400);
static int super_read_crc_wave(struct super_block *sb,const struct ss_rec *d)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct buffer_head **bhs;
    size_t i=0,refs=0,j,n;
    int rc=-ENOMEM;
    if(sb->s_blocksize!=B||PAGE_SIZE!=B)return -EOPNOTSUPP;
    bhs=kcalloc(RESTORE_WAVE_PAGES,sizeof(*bhs),GFP_NOFS);
    if(!bhs)return rc;
    for(;i<PS_N;i+=n){
        n=min_t(size_t,RESTORE_WAVE_PAGES,PS_N-i);
        rc=-EUCLEAN;
        for(j=0;j<n;j++){
            u64 at=rphys(mnt,d->next,i+j),end;
            struct buffer_head *bh;
            if(!IS_ALIGNED(at,B)||check_add_overflow(at,(u64)B,&end)||
               end>bdev_nr_bytes(sb->s_bdev))goto out;
            bh=sb_getblk(sb,at>>sb->s_blocksize_bits);
            if(!bh){rc=-ENOMEM;goto out;}
            bhs[refs++]=bh;
            if(bh->b_bdev!=sb->s_bdev||bh->b_size!=B||
               bh_offset(bh)%B||bh_offset(bh)+B>folio_size(bh->b_folio)||
               buffer_dirty(bh)||buffer_write_io_error(bh))goto out;
        }
        /* Every exact page is mandatory. Drain all before consuming any.
         * bh_read_batch uses the coherent kernel buffer read path. */
        bh_read_batch(n,bhs);
        rc=0;
        for(j=0;j<n;j++){
            wait_on_buffer(bhs[j]);
            if(!buffer_uptodate(bhs[j])||buffer_dirty(bhs[j])||
               buffer_write_io_error(bhs[j]))rc=-EIO;
        }
        if(rc)goto out;
        for(j=0;j<n;j++){
            struct buffer_head *bh=bhs[j];const void *bytes;
            lock_buffer(bh);
            if(!buffer_uptodate(bh)||buffer_dirty(bh)||buffer_write_io_error(bh)){
                unlock_buffer(bh);rc=-EIO;goto out;
            }
            bytes=kmap_local_folio(bh->b_folio,bh_offset(bh));
            mnt->sp_crc[i+j]=cpu_to_le32(typed_crc(bytes,B));
            kunmap_local(bytes);
            unlock_buffer(bh);
        }
        while(refs)brelse(bhs[--refs]);
    }
out:
    while(refs)brelse(bhs[--refs]);
    kfree(bhs);
    return rc;
}
'''+anchor)
    a='''    for(i=0;i<(m->profile->tp);){'''
    assert s.count(a)==1
    s=s.replace(a,'''    if(restore_wave){
        rc=super_read_crc_wave(sb,d);if(rc)return rc;
        pr_info("SUPER_CRC_WAVE pages=%zu\\n",(size_t)m->profile->tp);
    }else
'''+a)
    p.write_text(s)
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    z=p.parse_args().out.absolute()
    assert not z.exists() and not z.is_symlink();build(z)
