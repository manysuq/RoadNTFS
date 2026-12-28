#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Bounded S-only pinned writeback source, no private full DATA staging."""
from pathlib import Path
import sys
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'s-ordinary-wave'))
import build as ordinary
def build(dst):
    ordinary.build(dst)
    def replace(name,a,b):
        p=dst/name;s=p.read_text()
        assert s.count(a)==1,(name,a,s.count(a))
        p.write_text(s.replace(a,b))
    # This flag belongs only to the fixture-qualified S path. All generic
    # buffered/WAL modes keep their private immutable data snapshots.
    replace('vfs.c','    struct rntfs_buffered_batch *buffered_work;', '''    struct rntfs_buffered_batch *buffered_work;
    atomic64_t borrowed_waits;''')
    replace('vfs.c','    struct rntfs_dirtystamp time_batch;\n    size_t capacity,member_capacity,count,nr;','''    struct rntfs_dirtystamp time_batch;
    bool borrowed;
    u32 crc_shift[4][256];
    size_t capacity,member_capacity,count,nr;''')
    replace('pool_map.h','static bool extent_submit;','''/* Only this fixed registered overwrite profile may borrow file folios.
 * The writeback reference and bit protect the exact DATA until decision
 * completion. All modification paths wait for WB before mutation; mmap,
 * splice, direct IO, resize, generic namespace changes are absent. */
static bool borrow_folios;
module_param(borrow_folios,bool,0400);
static bool extent_submit;''')
    replace('pool_map.h',' if(!extent_submit)return wf_data_small(sb,view,batch);',''' if(!extent_submit)return batch->borrowed?-EUCLEAN:wf_data_small(sb,view,batch);''')
    replace('pool_map.h','  p=kmap_local_folio(bh->b_folio,bh_offset(bh));memcpy(p,batch->data+i*B,B);kunmap_local(p);','''  p=kmap_local_folio(bh->b_folio,bh_offset(bh));
  if(batch->borrowed){
   const void *src=kmap_local_folio(batch->folios[i],0);
   memcpy(p,src,B);kunmap_local(src);
  }else memcpy(p,batch->data+i*B,B);
  kunmap_local(p);''')
    replace('vfs.c','        addr=kmap_local_folio(folio,0);memcpy(b->data+b->count*RNTFS_SCRATCH,addr,RNTFS_SCRATCH);kunmap_local(addr);','''        /* While locked, select one exact uptodate page. Borrowed mode
         * publishes no byte pointer into the absent flexible tail.
         * folio_start_writeback below precedes releasing its lock. */
        if(!b->borrowed){
            addr=kmap_local_folio(folio,0);memcpy(b->data+b->count*RNTFS_SCRATCH,addr,RNTFS_SCRATCH);kunmap_local(addr);
        }''')
    replace('vfs.c','                .plan=b->plan+b->count,.slots=1,.input=b->data+b->count*RNTFS_SCRATCH,','''                .plan=b->plan+b->count,.slots=1,.input=b->borrowed?NULL:b->data+b->count*RNTFS_SCRATCH,''')
    replace('vfs.c','    /* WB owns a private immutable copy; nevertheless wait for its exact\n     * durable completion before re-dirtying this page. End-WB never takes\n     * a folio lock. This prevents lost redirty / active cache aliasing. */','''    /* Both source modes wait for exact durable completion before
     * re-dirtying. With the opt-in borrowed source, no one may mutate
     * these bytes while WB is set. End-WB never takes a file folio lock.
     * The inode/write_lock admission was released before taking this
     * folio lock. A waiting writer cannot block the WB source reader. */''')
    replace('vfs.c','    folio_wait_writeback(folio);\n    if (READ_ONCE(mnt->write_failed)', '''    if(borrow_folios&&folio_test_writeback(folio))atomic64_inc(&mnt->borrowed_waits);
    folio_wait_writeback(folio);
    if (READ_ONCE(mnt->write_failed)''')
    replace('vfs.c','    if(preserve>n || (preserve && n!=RNTFS_SCRATCH))return -EUCLEAN;','''    if(preserve>n || (preserve && n!=RNTFS_SCRATCH))return -EUCLEAN;
    /* A refill must never modify an in-flight borrowed source. The sole
     * ordinary writer already waits for WB, and normal reads of these
     * pages are uptodate. Refuse an inconsistent refill defensively. */
    if(borrow_folios&&folio_test_writeback(folio))return -EUCLEAN;''')
    replace('vfs.c','    if(mnt->buffered_work) {','''    if(mnt->buffered_work) {
        if(mnt->buffered_work->borrowed)pr_info("S_BORROW_WAIT count=%lld\\n",(long long)atomic64_read(&mnt->borrowed_waits));''')
    replace('guest_swap_kernel.h','static int typed_buffered_setup(struct super_block *sb)','''/* CRC32 is linear before final XOR. For finalized CRC values A,B,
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
static int typed_buffered_setup(struct super_block *sb)''')
    replace('guest_swap_kernel.h','    mnt->buffered_work=kvzalloc(struct_size(mnt->buffered_work,data,cap*B),GFP_NOFS);','''    if(borrow_folios&&!extent_submit)return -EOPNOTSUPP;
    mnt->buffered_work=kvzalloc(struct_size(mnt->buffered_work,data,borrow_folios?0:cap*B),GFP_NOFS);''')
    replace('guest_swap_kernel.h','    mnt->time_call.rank=get_unaligned_le64(mnt->range_side+496);','''    mnt->buffered_work->borrowed=borrow_folios;
    if(borrow_folios)borrow_crc_init(mnt->buffered_work,mnt->redo_scratch);
    pr_info("S_SOURCE borrowed=%d stage_bytes=%zu\\n",borrow_folios,borrow_folios?0:cap*B);
    mnt->time_call.rank=get_unaligned_le64(mnt->range_side+496);''')
    replace('guest_swap_kernel.h','    u64 epoch=mnt->typed_epoch,phys=0,span=0;int rc=-EUCLEAN;','    u64 epoch=mnt->typed_epoch,phys=0,span=0;int rc=-EUCLEAN;u32 payload_sum=0;')
    replace('guest_swap_kernel.h','    for(i=0;i<batch->count;i++)w->sp_next[folio_pos(batch->folios[i])/B]=cpu_to_le32(typed_crc(batch->data+i*B,B));','''    for(i=0;i<batch->count;i++){
        struct folio *f=batch->folios[i];
        u32 page_crc;
        if(batch->borrowed){
            const void *src;
            /* No re-lock/wait: a prospective mutator can be holding the
             * folio lock while waiting for this exact WB to complete. */
            if(!folio_test_writeback(f)||!folio_test_uptodate(f)||folio_test_dirty(f)){
                rc=-EUCLEAN;goto out;
            }
            src=kmap_local_folio(f,0);page_crc=typed_crc(src,B);kunmap_local(src);
            payload_sum=borrow_crc_join(batch,payload_sum,page_crc);
        }else page_crc=typed_crc(batch->data+i*B,B);
        w->sp_next[folio_pos(f)/B]=cpu_to_le32(page_crc);
    }''')
    replace('guest_swap_kernel.h','    rc=ss_decide(sb,w,decision,epoch+1,typed_crc(batch->data,batch->count*B));if(rc)goto out;','''    rc=ss_decide(sb,w,decision,epoch+1,batch->borrowed?payload_sum:typed_crc(batch->data,batch->count*B));if(rc)goto out;''')
    replace('guest_swap_kernel.h','    if(!b->count||!b->nr||b->count>b->capacity||b->nr>b->member_capacity)goto out;','''    if(!b->count||!b->nr||b->count>b->capacity||b->nr>b->member_capacity||
       b->borrowed!=borrow_folios||(b->borrowed&&!extent_submit))goto out;''')
    replace('guest_swap_kernel.h','           m->input!=b->data+at*B||m->plan!=b->plan+at)goto out;','''           m->input!=(b->borrowed?NULL:b->data+at*B)||m->plan!=b->plan+at)goto out;''')
    replace('guest_swap_kernel.h','            if(!f||f->mapping!=mapping||folio_size(f)!=B||!folio_test_writeback(f)||folio_pos(f)!=m->off+j*B)goto out;','''            if(!f||f->mapping!=mapping||folio_size(f)!=B||!folio_test_writeback(f)||folio_pos(f)!=m->off+j*B||
               (b->borrowed&&(!folio_test_uptodate(f)||folio_test_dirty(f))))goto out;''')
    # Non-timing witness of actual native logical decisions, useful for the
    # ordinary concurrent redraw/readback test without forcing scheduling.
    replace('guest_swap_kernel.h','    pr_info("RANGE_DATA pages=%zu bytes=%zu\\n",batch->count,batch->count*(size_t)B);','''    pr_info("RANGE_DATA pages=%zu bytes=%zu\\n",batch->count,batch->count*(size_t)B);
    if(batch->borrowed)pr_info("S_BORROW_RANGE start=%llu pages=%zu\\n",(unsigned long long)(folio_pos(batch->folios[0])/B),batch->count);''')
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    z=p.parse_args().out.absolute()
    assert not z.exists() and not z.is_symlink();build(z)
