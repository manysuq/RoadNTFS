/* SPDX-License-Identifier: GPL-2.0-only
 * Normal capacity maintenance only; not a fallback for invalid mappings,
 * I/O failure, malformed ownership, an opened failing guard or a torn HOME.
 * Caller holds both captured-folio writeback mutex and mount write_lock.
 */
static int tr_recenter(struct inode *inode,const struct rntfs_buffered_batch *b)
{
 struct rntfs_sb *m=inode->i_sb->s_fs_info;struct typed_work *p=NULL;
 u16 pg[PS_K];size_t n=0,v,i;u8 *payload=NULL;int rc=-EUCLEAN;bool cap=false;struct tr_input tx;
 lockdep_assert_held(&m->write_lock);
 if(!b->count||b->count>PS_K||!m->sp_crc||m->typed_pin!=inode||m->typed_epoch>LIMIT_EPOCH-2||
    !ps_valid(m->range_side)||m->write_failed||m->redo_closing)return -ENOSPC;
 /* No maintenance if a real two-FILE candidate from a freshly empty
  * reserve cannot serve this request (e.g. too many disjoint ranges). */
 p=kvzalloc(sizeof(*p),GFP_NOFS);if(!p)return -ENOMEM;
 for(i=0;i<b->count;i++){
   v=folio_pos(b->folios[i])/B;if(v>=PS_N||(i&&folio_pos(b->folios[i-1])>=folio_pos(b->folios[i])))goto out;
   rc=ps_change(p->prior,p->next,v);if(rc)goto out;
 }
 rc=rntfs_range_expected(m->parser,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,m->typed_epoch+2,
      swap_group_at,SWAP_GROUPS,swap_initial_groups,p->next,p->expected_new,p->decoded);
 if(rc)goto out;
 /* Read the last durable logical version, NEVER a dirty user-cache folio.
  * Checking the selected physical DATA against the current full manifest
  * precedes even opening a new transaction or issuing a replacement. */
 for(v=0;v<PS_N;v++)if(rside(m->range_side,v)){if(n==PS_K){rc=-EUCLEAN;goto out;}pg[n++]=v;}
 if(!n){rc=-ENOSPC;goto out;}
 payload=kvcalloc(n,B,GFP_NOFS);if(!payload){rc=-ENOMEM;goto out;}
 for(i=0;i<n;i++){
   rc=rntfs_read_disk(inode->i_sb,rphys(m->range_side,pg[i]),payload+i*B,B);if(rc)goto out;
   if(typed_crc(payload+i*B,B)!=le32_to_cpu(m->sp_crc[pg[i]])){rc=-EUCLEAN;goto out;}
 }
 tx=(struct tr_input){.b=NULL,.page=pg,.src=payload,.n=n};
 rc=tr_publish_locked(inode,&tx,&cap);if(rc)goto out;
 /* Successful maintenance is a real DATA+D transaction. It is not the
  * user's ACK. No slot is made available until that D is durable. */
 if(memchr_inv(m->range_side,0,RMASK)){rc=-EUCLEAN;goto out;}
 pr_info("POOL_RECENTER epoch=%llu same_user_pages=%zu bytes=%zu\n",m->typed_epoch,n,n*(size_t)B);
out:kvfree(p);kvfree(payload);return rc;
}
static int typed_publish_locked(struct inode *inode,const struct rntfs_buffered_batch *b)
{
 struct rntfs_sb *m=inode->i_sb->s_fs_info;struct tr_input tx={.b=b,.page=NULL,.src=b->data,.n=b->count};
 bool cap=false;int rc=tr_publish_locked(inode,&tx,&cap);
 if(!cap)return rc;
 if(rc!=-ENOSPC)return -EUCLEAN;
 rc=tr_recenter(inode,b);if(rc)return rc;
 /* A maintenance decision may itself reach the bound. Never let a user
  * decision exceed the same cursor-depth invariant used by ordinary S. */
 if(m->sc_epoch>m->typed_epoch)return -EUCLEAN;
 if(m->typed_epoch-m->sc_epoch>=SUPER_DEPTH){rc=typed_drain_locked(m,"turnover-depth");if(rc)return rc;}
 cap=false;return tr_publish_locked(inode,&tx,&cap);
}
