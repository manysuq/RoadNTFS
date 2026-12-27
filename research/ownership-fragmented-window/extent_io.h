/* SPDX-License-Identifier: GPL-2.0-only */
/* Optional S DATA submission only. It never writes metadata, chooses ownership
 * or acknowledges durability. Caller retains the original DATA -> fence ->
 * selected D -> fence ordering and native allocation validation. */
#define EW_PAGES 256u
struct ew_span {
 struct bio *bio;
 struct completion complete;
 blk_status_t status;
 size_t first,n;
};
struct ew_work {
 struct buffer_head *bh[EW_PAGES];
 u64 phys[EW_PAGES];
 u16 order[EW_PAGES];
 struct ew_span span[EW_PAGES];
 u64 batches,blocks,bios,prepare_ns,copy_ns,device_ns;
};
static bool extent_submit=true;
module_param(extent_submit,bool,0400);
static void ew_endio(struct bio *bio)
{
 struct ew_span *s=bio->bi_private;s->status=bio->bi_status;complete(&s->complete);
}
static int wf_data(struct super_block *sb,const u8 *view,const struct rntfs_buffered_batch *batch)
{
 struct rntfs_sb *mnt=sb->s_fs_info;struct ew_work *w=mnt->extent_io;
 size_t n=batch->count,i,j,refs=0,locked=0,nspan=0,prepared=0;
 int rc=-EUCLEAN;bool sent=false;struct blk_plug plug;u64 begin=ktime_get_ns(),ready,copied;
 if(!extent_submit)return wf_data_small(sb,view,batch);
 lockdep_assert_held(&mnt->write_lock);
 if(!mnt->experimental_overwrite||!mnt->typed_ready||!w||!n||n>EW_PAGES||n>PS_K||
    sb_rdonly(sb)||bdev_read_only(sb->s_bdev)||sb->s_blocksize!=B||PAGE_SIZE!=B)return -EINVAL;
 /* Collect distinct, fully checked offsets and a shared sorted lock order. */
 for(i=0;i<n;i++){
  u64 p=rphys(mnt,view,folio_pos(batch->folios[i])/B),end;
  if(!IS_ALIGNED(p,B)||check_add_overflow(p,(u64)B,&end)||end>bdev_nr_bytes(sb->s_bdev))goto out;
  w->phys[i]=p;j=i;while(j&&w->phys[w->order[j-1]]>p){w->order[j]=w->order[j-1];j--;}
  if(j&&w->phys[w->order[j-1]]==p)goto out;
  w->order[j]=i;
 }
 for(i=0;i<n;i++){
  struct buffer_head *bh=sb_getblk(sb,w->phys[i]>>sb->s_blocksize_bits);
  if(!bh){rc=-ENOMEM;goto out;}
  w->bh[i]=bh;refs++;
  if(bh->b_bdev!=sb->s_bdev||bh->b_size!=B||
     bh_offset(bh)%B||bh_offset(bh)+B>folio_size(bh->b_folio))goto out;
 }
 /* All BIOs use exactly those pinned coherent cache pages. Construct before
  * touching or locking bytes. Splits at native physical boundaries and queue
  * segmentation are allowed without changing the enclosing fence. */
 for(i=0;i<n;){
  struct ew_span *span=&w->span[nspan++];size_t end=i+1;
  while(end<n&&end-i<BIO_MAX_VECS&&w->phys[end]==w->phys[i]+(end-i)*B)end++;
  span->first=i;span->n=end-i;
  span->bio=bio_kmalloc(span->n,GFP_NOFS);
  if(!span->bio){rc=-ENOMEM;goto out;}
  bio_init_inline(span->bio,sb->s_bdev,span->n,REQ_OP_WRITE|REQ_SYNC);prepared++;
  init_completion(&span->complete);span->status=BLK_STS_OK;
  span->bio->bi_iter.bi_sector=w->phys[i]>>SECTOR_SHIFT;
  span->bio->bi_private=span;span->bio->bi_end_io=ew_endio;
  for(j=i;j<end;j++){
   struct buffer_head *bh=w->bh[j];
   if(!bio_add_folio(span->bio,bh->b_folio,B,bh_offset(bh))){rc=-EOPNOTSUPP;goto out;}
  }
  if(span->bio->bi_iter.bi_size!=span->n*B)goto out;
  i=end;
 }
 for(i=0;i<n;i++){struct buffer_head *bh=w->bh[w->order[i]];lock_buffer(bh);locked++;
  if(buffer_dirty(bh)||buffer_write_io_error(bh)){rc=-EIO;goto out;}}
 ready=ktime_get_ns();
 for(i=0;i<n;i++){
  struct buffer_head *bh=w->bh[i];void *p;
  clear_buffer_uptodate(bh);
  p=kmap_local_folio(bh->b_folio,bh_offset(bh));memcpy(p,batch->data+i*B,B);kunmap_local(p);
  flush_dcache_folio(bh->b_folio);
 }
 copied=ktime_get_ns();sent=true;
 blk_start_plug(&plug);for(i=0;i<nspan;i++)submit_bio(w->span[i].bio);blk_finish_plug(&plug);
 rc=0;for(i=0;i<nspan;i++){
  struct ew_span *sp=&w->span[i];wait_for_completion(&sp->complete);
  if(sp->status)rc=blk_status_to_errno(sp->status);
 }
 /* Only publish clean uptodate cache buffers for individually completed
  * BIOs. All submissions have finished before any cache ref is released. */
 for(i=0;i<nspan;i++){struct ew_span *s=&w->span[i];
  for(j=s->first;j<s->first+s->n;j++){struct buffer_head *bh=w->bh[j];
   if(!s->status)set_buffer_uptodate(bh);
   else{set_buffer_write_io_error(bh);clear_buffer_uptodate(bh);}}}
 w->batches++;w->blocks+=n;w->bios+=nspan;
 w->prepare_ns+=ready-begin;w->copy_ns+=copied-ready;w->device_ns+=ktime_get_ns()-copied;
out:
 while(locked)unlock_buffer(w->bh[w->order[--locked]]);
 while(prepared){struct ew_span *s=&w->span[--prepared];bio_uninit(s->bio);kfree(s->bio);s->bio=NULL;}
 while(refs){refs--;brelse(w->bh[refs]);w->bh[refs]=NULL;}
 if(rc&&sent)pr_err_ratelimited("registered extent DATA completion returned %d\n",rc);
 return rc;
}
