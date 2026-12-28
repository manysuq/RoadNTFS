/* SPDX-License-Identifier: GPL-2.0-only */
#define PS_K (mnt->profile->rp)
#define PS_N (mnt->profile->tp)
extern int rntfs_window_valid(size_t,size_t,u8,const u8 *);
extern int rntfs_window_relation(size_t,size_t,u8,const u8 *,const u8 *);
extern int rntfs_window_propose(size_t,size_t,u8,const u8 *,size_t,size_t,u8 *);
static bool ps_valid(const struct en_state *ep,const u8 *m){return (joint_s_layout||memcmp(m,"RWM2",4))&&!rntfs_window_valid(ep->tp,ep->rp,!!(ep->logical[0]%B),m);}
static bool ps_relation(const struct en_state *ep,const u8 *a,const u8 *b){return !rntfs_window_relation(ep->tp,ep->rp,!!(ep->logical[0]%B),a,b);}
static unsigned int rside(const struct rntfs_sb *mnt,const u8 *m,size_t v)
{
 unsigned int j,at=0;if(v>=PS_N)return UINT_MAX;if(!m[0])return v;
 if((memcmp(m,"RWM1",4)&&( !joint_s_layout||memcmp(m,"RWM2",4)))||
    !m[8]||m[8]>(!memcmp(m,"RWM2",4)?S_NATIVE_RUNS:32)||!m[9]||m[9]>(!memcmp(m,"RWM2",4)?S_NATIVE_RUNS:32)||
    m[8]+m[9]>(496-12)/4||get_unaligned_le16(m+4)!=PS_N||get_unaligned_le16(m+6)!=PS_K)return UINT_MAX;
 for(j=0;j<m[8];j++){
  unsigned int base=get_unaligned_le16(m+12+4*j),n=get_unaligned_le16(m+14+4*j);
  if(!n||at>PS_N||n>PS_N-at)return UINT_MAX;
  if(v<at+n){unsigned int code=base+(v-at);return code<PS_N+PS_K?code:UINT_MAX;}at+=n;
 }
 return UINT_MAX;
}
static u64 rphys(const struct rntfs_sb *mnt,const u8 *m,size_t v)
{
 unsigned int code=rside(mnt,m,v);size_t o,q,i;
 if(code>=PS_N+PS_K)return U64_MAX;o=code>=PS_N;q=o?code-PS_N:code;
 for(i=0;i<mnt->fragment.count[o];i++){
  const struct fragment_span *s=&mnt->fragment.spans[o][i];
  if(q>=s->vcn&&q-s->vcn<s->pages)return (s->lcn+q-s->vcn)*B;
 }
 return U64_MAX;
}
/* Independent C affine piece of the validated target view. The complete
 * piece is bounded by the relative owner-code interval, its original
 * stream boundary, and that original native extent. Unlike rphys(v),
 * this carries the number of consecutive pages proved by those two
 * immutable affine schedules. No candidate native run is trusted here. */
static int rphys_piece(const struct rntfs_sb *mnt,const u8 *m,size_t v,u64 *disk,size_t *pages)
{
 size_t i,q,left,at=0,o;unsigned int code=UINT_MAX;
 if(v>=PS_N)return -EUCLEAN;
 if(!m[0]){code=v;left=PS_N-v;}
 else{
  if((memcmp(m,"RWM1",4)&&(!joint_s_layout||memcmp(m,"RWM2",4)))||
     !m[8]||m[8]>(!memcmp(m,"RWM2",4)?S_NATIVE_RUNS:32)||!m[9]||m[9]>(!memcmp(m,"RWM2",4)?S_NATIVE_RUNS:32)||
     m[8]+m[9]>(496-12)/4||get_unaligned_le16(m+4)!=PS_N||get_unaligned_le16(m+6)!=PS_K)return -EUCLEAN;
  for(i=0;i<m[8];i++){
   size_t base=get_unaligned_le16(m+12+4*i),n=get_unaligned_le16(m+14+4*i);
   if(!n||at>PS_N||n>PS_N-at)return -EUCLEAN;
   if(v<at+n){q=v-at;code=base+q;left=n-q;break;}at+=n;
  }
 }
 if(code>=PS_N+PS_K)return -EUCLEAN;
 o=code>=PS_N;q=o?code-PS_N:code;
 left=min(left,(o?PS_K:PS_N)-q);
 for(i=0;i<mnt->fragment.count[o];i++){
  const struct fragment_span *sp=&mnt->fragment.spans[o][i];u64 lcn;
  if(q<sp->vcn||q-sp->vcn>=sp->pages)continue;
  if(check_add_overflow(sp->lcn,(u64)(q-sp->vcn),&lcn)||!lcn||lcn>=SWAP_VOLUME/B)return -EUCLEAN;
  left=min(left,sp->pages-(q-sp->vcn));
  if(!left||left>PS_N-v||left>SWAP_VOLUME/B-lcn)return -EUCLEAN;
  *disk=lcn*B;*pages=left;return 0;
 }
 return -EUCLEAN;
}
static int wf_data_small(struct super_block *sb,const u8 *m,const struct rntfs_buffered_batch *batch)
{
 struct rntfs_sb *mnt=sb->s_fs_info;size_t i=0;
 while(i<batch->count){
  u64 phys[RNTFS_BUFFERED_MEMBER_PAGES];size_t j,n=min_t(size_t,batch->count-i,ARRAY_SIZE(phys));int rc;
  for(j=0;j<n;j++){phys[j]=rphys(mnt,m,folio_pos(batch->folios[i+j])/B);if(phys[j]==U64_MAX)return -EUCLEAN;}
  rc=rntfs_write_disk_blocks(sb,phys,n,batch->data+i*B);if(rc)return rc;i+=n;
 }
 return 0;
}

/* SPDX-License-Identifier: GPL-2.0-only */
/* Optional S DATA submission only. It never writes metadata, chooses ownership
 * or acknowledges durability. Caller retains the original DATA -> fence ->
 * selected D -> fence ordering and native allocation validation. */
#define EW_PAGES 2048u
struct ew_span {
 struct bio *bio;
 struct completion complete;
 blk_status_t status;
 size_t first,n;
};
struct ew_order {u64 physical;u16 slot;};
static int ew_cmp(const void *a,const void *b)
{
 const struct ew_order *x=a,*y=b;
 return x->physical<y->physical?-1:x->physical>y->physical?1:0;
}
struct ew_work {
 struct buffer_head *bh[EW_PAGES];
 u64 phys[EW_PAGES];
 struct ew_order order[EW_PAGES];
 struct ew_span span[EW_PAGES];
};
/* Only this fixed registered overwrite profile may borrow file folios.
 * The writeback reference and bit protect the exact DATA until decision
 * completion. All modification paths wait for WB before mutation; mmap,
 * splice, direct IO, resize, generic namespace changes are absent. */
static bool borrow_folios;
module_param(borrow_folios,bool,0400);
static bool extent_submit;
module_param(extent_submit,bool,0400);
static void ew_endio(struct bio *bio)
{
 struct ew_span *s=bio->bi_private;s->status=bio->bi_status;complete(&s->complete);
}
static int wf_data(struct super_block *sb,const u8 *view,const struct rntfs_buffered_batch *batch)
{
 struct rntfs_sb *mnt=sb->s_fs_info;struct ew_work *w=mnt->extent_io;
 size_t n=batch->count,i,j,refs=0,locked=0,nspan=0,prepared=0;
 int rc=-EUCLEAN;bool sent=false;struct blk_plug plug;
 if(!extent_submit)return batch->borrowed?-EUCLEAN:wf_data_small(sb,view,batch);
 lockdep_assert_held(&mnt->write_lock);
 if(!mnt->experimental_overwrite||!mnt->typed_ready||!w||!n||n>EW_PAGES||n>PS_K||
    sb_rdonly(sb)||bdev_read_only(sb->s_bdev)||sb->s_blocksize!=B||PAGE_SIZE!=B)return -EINVAL;
 /* Collect distinct, fully checked offsets and a shared sorted lock order. */
 for(i=0;i<n;i++){
  u64 p=rphys(mnt,view,folio_pos(batch->folios[i])/B),end;
  if(!IS_ALIGNED(p,B)||check_add_overflow(p,(u64)B,&end)||end>bdev_nr_bytes(sb->s_bdev))goto out;
  w->phys[i]=p;w->order[i]=(struct ew_order){p,(u16)i};
 }
 sort(w->order,n,sizeof(w->order[0]),ew_cmp,NULL);
 for(i=1;i<n;i++)if(w->order[i-1].physical==w->order[i].physical)goto out;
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
 for(i=0;i<n;i++){struct buffer_head *bh=w->bh[w->order[i].slot];lock_buffer(bh);locked++;
  if(buffer_dirty(bh)||buffer_write_io_error(bh)){rc=-EIO;goto out;}}
 for(i=0;i<n;i++){
  struct buffer_head *bh=w->bh[i];void *p;
  clear_buffer_uptodate(bh);
  p=kmap_local_folio(bh->b_folio,bh_offset(bh));
  if(batch->borrowed&&batch->tail_valid&&i+1==n)memcpy(p,batch->tail_data,B);
  else if(batch->borrowed){
   const void *src=kmap_local_folio(batch->folios[i],0);
   memcpy(p,src,B);kunmap_local(src);
  }else memcpy(p,batch->data+i*B,B);
  kunmap_local(p);
  flush_dcache_folio(bh->b_folio);
 }
 sent=true;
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
out:
 while(locked)unlock_buffer(w->bh[w->order[--locked].slot]);
 while(prepared){struct ew_span *s=&w->span[--prepared];bio_uninit(s->bio);kfree(s->bio);s->bio=NULL;}
 while(refs){refs--;brelse(w->bh[refs]);w->bh[refs]=NULL;}
 if(rc&&sent)pr_err_ratelimited("registered extent DATA completion returned %d\n",rc);
 return rc;
}
