/* SPDX-License-Identifier: GPL-2.0-only
 * Pages 12..16 and 17..21 of the same pre-enrolled private control FILE.
 * D, never the payload header, chooses the generation and logical VCNs.
 */
static u64 jf_slot(u64 g){return SWAP_CTL+(12+5*(g&1))*B;}
static void jf_header(u8 *p,u64 epoch,u32 prior,u32 first,u32 pages,const u8 *mask)
{
 memset(p,0,B);memcpy(p,"RNJFWB01",8);memcpy(p+8,swap_cookie,32);
 put_unaligned_le64(epoch,p+40);put_unaligned_le32(prior,p+48);put_unaligned_le32(first,p+52);
 put_unaligned_le32(pages,p+56);put_unaligned_le32(SWAP_TARGET_SEQ,p+60);put_unaligned_le64(SWAP_TARGET,p+64);
 memcpy(p+80,mask,RMASK);
}
static int jf_witness(struct super_block *sb,struct typed_work *w,const struct ss_rec *d)
{
 unsigned int i,n=d->pages;int rc;size_t len=(1+2*n)*B;
 if(!d->gen||n<1||n>2||d->first>PS_N-n||!ps_valid(d->next)||memcmp(d->prior,d->next,RMASK))return -EUCLEAN;
 for(i=0;i<1+2*n;i++){rc=rntfs_read_disk(sb,jf_slot(d->gen)+i*B,w->desc+i*B,B);if(rc)return rc;}
 jf_header(w->a,d->gen,d->prev_tag,d->first,n,d->next);
 if(memcmp(w->a,w->desc,B)||typed_crc(w->desc,len)!=d->sum)return -EUCLEAN;
 for(i=0;i<n;i++){
  rc=rntfs_read_disk(sb,rphys(d->next,d->first+i),w->a,B);if(rc)return rc;
  if(memcmp(w->a,w->desc+(1+n+i)*B,B))return -EUCLEAN;
 }return 0;
}
