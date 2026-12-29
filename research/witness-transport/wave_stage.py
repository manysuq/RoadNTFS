#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Isolated ordinary Witness completion waves; not an atomic transport."""
from pathlib import Path
import argparse,subprocess,sys
h=Path(__file__).resolve().parent
def stage(out):
    subprocess.run([sys.executable,h.parent/'witness-profile'/'fast_stage.py','--out',out],check=True)
    def sub(name,old,new,n=1):
        p=out/name;s=p.read_text();assert s.count(old)==n,(name,old[:80],s.count(old));p.write_text(s.replace(old,new))
    g='guest_swap_kernel.h';v='vfs.c';w='session_wire.h'
    sub(v,'u64 ws_prior_hits,ws_cursor_hits,ws_scratch_hits;','''u64 ws_prior_hits,ws_cursor_hits,ws_scratch_hits;
    u64 wave_read_ns,wave_vote_ns,wave_d_ns,wave_fence_ns;
    u64 wave_reads,wave_groups,wave_decisions,wave_fences;''')
    sub(g,'static bool ws_fast,ws_shadow;','''static bool ws_fast,ws_shadow,ws_wave;
module_param(ws_wave,bool,0400);''')
    sub(g,'static int fence(struct super_block *sb) { return blkdev_issue_flush(sb->s_bdev); }','''static int fence(struct super_block *sb) {
    struct rntfs_sb *mnt=sb->s_fs_info;u64 t=ktime_get_ns();int rc=blkdev_issue_flush(sb->s_bdev);
    if(mnt->typed_ready){mnt->wave_fence_ns+=ktime_get_ns()-t;mnt->wave_fences++;}
    return rc;
}''')
    sub(g,'#include "session_wire.h"','''/* Only this isolated registered mount. References, geometry and all
 * target bounds are checked before submission. No raw device path or
 * REQ_ATOMIC. A four-read wave waits for EVERY buffer before copying. */
static bool wave_bound(struct super_block *sb,u64 p){
    struct rntfs_sb *mnt=sb->s_fs_info;u64 end;
    return mnt->typed_ready&&mnt->experimental_overwrite&&!mnt->write_failed&&
      !sb_rdonly(sb)&&!bdev_read_only(sb->s_bdev)&&sb->s_blocksize==B&&
      IS_ALIGNED(p,B)&&!check_add_overflow(p,(u64)B,&end)&&end<=bdev_nr_bytes(sb->s_bdev);
}
static bool wave_bh(struct super_block *sb,struct buffer_head *bh){
    return bh->b_bdev==sb->s_bdev&&bh->b_size==B&&IS_ALIGNED(bh_offset(bh),B)&&
      bh_offset(bh)+B<=folio_size(bh->b_folio);
}
static int wave_old4(struct super_block *sb,const u64 at[4],u8 *dst)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct buffer_head *bh[4];unsigned i,j,n=0;
    int rc=-EUCLEAN;
    lockdep_assert_held(&mnt->write_lock);
    for(i=0;i<4;i++){
        if(!wave_bound(sb,at[i]))goto out;
        for(j=0;j<i;j++)if(at[j]==at[i])goto out;
        bh[i]=sb_getblk(sb,at[i]>>sb->s_blocksize_bits);
        if(!bh[i]){rc=-ENOMEM;goto out;}
        n++;
        if(!wave_bh(sb,bh[i])||buffer_dirty(bh[i])||buffer_write_io_error(bh[i]))goto out;
    }
    bh_read_batch(4,bh);
    rc=0;
    for(i=0;i<4;i++){
        wait_on_buffer(bh[i]);
        if(!buffer_uptodate(bh[i])||buffer_dirty(bh[i])||buffer_write_io_error(bh[i]))rc=-EIO;
    }
    /* The existing exclusive mount lock and borrowed source writeback
     * protect these old destinations until DATA starts. Never pretend that
     * a copied coherent block is an untorn persistent write guarantee. */
    if(!rc)for(i=0;i<4;i++)memcpy(dst+i*B,bh[i]->b_data,B);
out:while(n)brelse(bh[--n]);return rc;
}
/* Two independent ordinary BIOs, exactly one modeled 4KiB unit each.
 * The block layer may merge requests; no end-to-end atomicity is claimed.
 * All refs and BIOs constructed first, ascending lock order. Wait for both
 * even if either reports error; the caller will not publish on error. */
static int wave_d2(struct super_block *sb,u64 p,const u8 *src)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct buffer_head *bh[2];
    struct ew_span span[2]={};unsigned i,refs=0,prepared=0,locked=0;
    struct blk_plug plug;int rc=-EUCLEAN;
    lockdep_assert_held(&mnt->write_lock);
    if(!wave_bound(sb,p)||!wave_bound(sb,p+B))return -EUCLEAN;
    for(i=0;i<2;i++){
        bh[i]=sb_getblk(sb,(p+i*B)>>sb->s_blocksize_bits);
        if(!bh[i]){rc=-ENOMEM;goto out;}refs++;
        if(!wave_bh(sb,bh[i]))goto out;
        span[i].bio=bio_kmalloc(1,GFP_NOFS);
        if(!span[i].bio){rc=-ENOMEM;goto out;}
        bio_init_inline(span[i].bio,sb->s_bdev,1,REQ_OP_WRITE|REQ_SYNC);prepared++;
        init_completion(&span[i].complete);span[i].status=BLK_STS_OK;
        span[i].bio->bi_iter.bi_sector=(p+i*B)>>SECTOR_SHIFT;
        span[i].bio->bi_private=&span[i];span[i].bio->bi_end_io=ew_endio;
        if(!bio_add_folio(span[i].bio,bh[i]->b_folio,B,bh_offset(bh[i]))||
           span[i].bio->bi_iter.bi_size!=B)goto out;
    }
    for(i=0;i<2;i++){lock_buffer(bh[i]);locked++;
        if(buffer_dirty(bh[i])||buffer_write_io_error(bh[i])){rc=-EIO;goto out;}
    }
    for(i=0;i<2;i++){
        void *ptr;clear_buffer_uptodate(bh[i]);
        ptr=kmap_local_folio(bh[i]->b_folio,bh_offset(bh[i]));memcpy(ptr,src,B);kunmap_local(ptr);
        flush_dcache_folio(bh[i]->b_folio);
    }
    blk_start_plug(&plug);for(i=0;i<2;i++)submit_bio(span[i].bio);blk_finish_plug(&plug);
    rc=0;for(i=0;i<2;i++){
        wait_for_completion(&span[i].complete);
        if(span[i].status){rc=blk_status_to_errno(span[i].status);set_buffer_write_io_error(bh[i]);clear_buffer_uptodate(bh[i]);}
        else set_buffer_uptodate(bh[i]);
    }
out:
    while(locked)unlock_buffer(bh[--locked]);
    while(prepared){i=--prepared;bio_uninit(span[i].bio);kfree(span[i].bio);}
    while(refs)brelse(bh[--refs]);
    return rc;
}
#include "session_wire.h"''')
    sub(w,'''    int rc;ss_wire(enp,w->a,header,r);
    rc=rntfs_write_disk_raw(sb,p,w->a,B);if(rc)return rc;
    rc=rntfs_write_disk_raw(sb,p+B,w->a,B);if(rc)return rc;
    return fence(sb);''','''    struct rntfs_sb *mnt=sb->s_fs_info;bool decision=!header&&r->gen;
    int rc;u64 t=ktime_get_ns();ss_wire(enp,w->a,header,r);
    t=ktime_get_ns();
    if(decision&&ws_wave)rc=wave_d2(sb,p,w->a);
    else{
        rc=rntfs_write_disk_raw(sb,p,w->a,B);
        if(!rc)rc=rntfs_write_disk_raw(sb,p+B,w->a,B);
    }
    if(decision){mnt->wave_d_ns+=ktime_get_ns()-t;mnt->wave_decisions++;}
    if(rc)return rc;
    rc=fence(sb);if(rc)return rc;
    /* Shadow positive control only: reread the entire current replicas
     * after the same fence. The timed arm never does these extra reads. */
    if(decision&&ws_wave&&ws_shadow)for(unsigned j=0;j<2;j++){
        rc=rntfs_read_disk(sb,p+j*B,w->b,B);if(rc)return rc;
        if(memcmp(w->a,w->b,B))return -EUCLEAN;
    }
    return 0;''')
    sub(g,'if((ws_shadow&&!ws_fast)||!witness_clean||joint_s_layout!=2','if((ws_shadow&&!ws_fast)||(ws_wave&&!ws_fast)||!witness_clean||joint_s_layout!=2')
    a='''        decision->wstart=first;
        for(i=0;i<4;i++){
            const u8 *src;struct folio *f=batch->folios[i];u64 dest=rphys(mnt,w->next,first+i);
            if(dest==U64_MAX||dest%B||folio_pos(f)/B!=first+i){rc=-EUCLEAN;goto out;}
            rc=rntfs_read_disk(sb,dest,w->a,B);if(rc)goto out;
            src=kmap_local_folio(f,0);decision->vote[i]=65536U;
            for(unsigned j=0;j<B;j++){
                u8 diff=src[j]^w->a[j];'''
    b='''        decision->wstart=first;
        u64 at[4],wt;
        for(i=0;i<4;i++){
            at[i]=rphys(mnt,w->next,first+i);
            if(!wave_bound(sb,at[i])||folio_pos(batch->folios[i])/B!=first+i){rc=-EUCLEAN;goto out;}
        }
        if(ws_wave){
            wt=ktime_get_ns();rc=wave_old4(sb,at,w->fixed_payload);
            mnt->wave_read_ns+=ktime_get_ns()-wt;mnt->wave_groups++;mnt->wave_reads+=4;
            if(rc)goto out;
            if(ws_shadow)for(i=0;i<4;i++){
                rc=rntfs_read_disk(sb,at[i],w->a,B);if(rc)goto out;
                if(memcmp(w->a,w->fixed_payload+i*B,B)){rc=-EUCLEAN;goto out;}
            }
        }
        for(i=0;i<4;i++){
            const u8 *src,*old;struct folio *f=batch->folios[i];
            if(ws_wave)old=w->fixed_payload+i*B;
            else{
                wt=ktime_get_ns();rc=rntfs_read_disk(sb,at[i],w->a,B);
                mnt->wave_read_ns+=ktime_get_ns()-wt;mnt->wave_reads++;mnt->wave_groups++;
                if(rc)goto out;old=w->a;
            }
            wt=ktime_get_ns();src=kmap_local_folio(f,0);decision->vote[i]=65536U;
            for(unsigned j=0;j<B;j++){
                u8 diff=src[j]^old[j];'''
    sub(g,a,b)
    sub(g,'kunmap_local(src);\n        }\n        rc=wf_data','kunmap_local(src);mnt->wave_vote_ns+=ktime_get_ns()-wt;\n        }\n        rc=wf_data')
    sub(g,'    pr_info("WS_FAST_COUNTS prior=','''    pr_info("WS_WAVE_COUNTS mode=%u read_ns=%llu vote_ns=%llu d_ns=%llu fence_ns=%llu reads=%llu groups=%llu decisions=%llu fences=%llu\\n",
       ws_wave,mnt->wave_read_ns,mnt->wave_vote_ns,mnt->wave_d_ns,mnt->wave_fence_ns,mnt->wave_reads,mnt->wave_groups,mnt->wave_decisions,mnt->wave_fences);
    pr_info("WS_FAST_COUNTS prior=''')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    stage(p.parse_args().out.absolute())
