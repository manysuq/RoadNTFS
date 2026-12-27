/* SPDX-License-Identifier: GPL-2.0-only
 * One small buffered user transaction can also return a bounded selection
 * of already occupied scratch slots. No page newly released by this D is a
 * destination until the NEXT transaction. Mutex held through selection/ACK.
 */
#define CE_MAX_EXTRA 8u
#define CE_MAX_USER 2u
static unsigned int ce_free(const u8 *map)
{
 unsigned int j,free=0;for(j=0;j<PS_K;j++)free+=!ps_val(map,j);return free;
}
static int ce_publish(struct inode *inode,const struct rntfs_buffered_batch *b,bool *unfit)
{
 struct rntfs_sb *m=inode->i_sb->s_fs_info;struct typed_work *p=NULL;
 u16 user[CE_MAX_USER],cold[CE_MAX_EXTRA],edit[CE_MAX_EXTRA+CE_MAX_USER];
 size_t v,i,c=0,u,k,n,j;unsigned char *payload=NULL;int rc=-EUCLEAN;bool cap=false;
 struct tr_input tx={};u8 mask[RMASK];
 lockdep_assert_held(&m->write_lock);*unfit=false;
 if(!b->count||b->count>CE_MAX_USER||m->typed_pin!=inode||!m->sp_crc||
    !ps_valid(m->range_side)||m->write_failed||m->redo_closing)return -EUCLEAN;
 for(i=0;i<b->count;i++){
   v=folio_pos(b->folios[i])/B;if(v>=PS_N||(i&&user[i-1]>=v))return -EUCLEAN;
   user[i]=v;
 }
 /* Cold here means "not in the current request", not a dirty-folio
  * or residency hint. Sorted VCN tie-break makes the choice reproducible. */
 for(v=0;v<PS_N&&c<CE_MAX_EXTRA;v++)if(rside(m->range_side,v)){
    for(i=0;i<b->count;i++)if(user[i]==v)break;
    if(i==b->count)cold[c++]=v;
 }
 p=kvzalloc(sizeof(*p),GFP_NOFS);if(!p)return -ENOMEM;
 for(k=1;k<=c;k++){
   memcpy(mask,m->range_side,RMASK);u=j=n=0;
   while(u<b->count||j<k){
     if(j==k||(u<b->count&&user[u]<cold[j]))edit[n++]=user[u++];
     else edit[n++]=cold[j++];
   }
   for(i=0;i<n;i++){rc=ps_change(m->range_side,mask,edit[i]);if(rc)break;}
   if(rc==-ENOSPC)continue;
   if(rc)goto out;
   if(ce_free(mask)<CE_MAX_USER)continue;
   rc=rntfs_range_expected(m->parser,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,m->typed_epoch+1,
     swap_group_at,SWAP_GROUPS,swap_initial_groups,mask,p->expected_new,p->decoded);
   if(rc==-ENOSPC)continue;
   if(rc)goto out;
   payload=kvcalloc(n,B,GFP_NOFS);if(!payload){rc=-ENOMEM;goto out;}
   for(i=u=0;i<n;i++){
      if(u<b->count&&edit[i]==user[u])memcpy(payload+i*B,b->data+(u++)*B,B);
      else{
       if(!rside(m->range_side,edit[i])||rside(mask,edit[i])){rc=-EUCLEAN;goto out;}
       rc=rntfs_read_disk(inode->i_sb,rphys(m->range_side,edit[i]),payload+i*B,B);
       if(rc)goto out;
       if(typed_crc(payload+i*B,B)!=le32_to_cpu(m->sp_crc[edit[i]])){rc=-EUCLEAN;goto out;}
      }
   }
   if(u!=b->count){rc=-EUCLEAN;goto out;}
   tx=(struct tr_input){.b=NULL,.page=edit,.src=payload,.n=n,.coalesced=true};
   rc=tr_publish_locked(inode,&tx,&cap);
   /* It was preflighted under the same lock. Do not retry after an error,
    * even if its numerical value is ENOSPC. */
   if(cap&&!rc)rc=-EUCLEAN;
   if(!rc)pr_info("POOL_COMBINED epoch=%llu user=%zu copy=%zu\n",m->typed_epoch,b->count,k);
   goto out;
 }
 *unfit=true;rc=-ENOSPC;
out:kvfree(p);kvfree(payload);return rc;
}
