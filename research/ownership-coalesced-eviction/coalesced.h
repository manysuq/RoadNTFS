/* SPDX-License-Identifier: GPL-2.0-only
 * Consume an already geometrically valid proposal under the same mount
 * write mutex; the common publisher still checks the complete native state. */
#include "coalesced_plan.h"
struct ce_check_ctx { struct rntfs_sb *mnt;struct typed_work *p; };
static int ce_current_native_fit(void *data,const u8 *candidate)
{
    struct ce_check_ctx *c=data;
    int rc=rntfs_range_expected(c->mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,
        SWAP_RESERVED,SWAP_RESERVED_SEQ,c->mnt->typed_epoch+1,swap_group_at,
        SWAP_GROUPS,swap_initial_groups,candidate,c->p->expected_new,c->p->decoded);
    /* This bounded compiler deliberately maps run/record-room exhaustion to
     * ENOSPC; it does not allocate or submit IO. All other errors are real. */
    return rc==-ENOSPC?CE_NO_FIT:rc;
}
static int ce_publish(struct inode *inode,const struct rntfs_buffered_batch *b,bool *unfit)
{
    struct rntfs_sb *m=inode->i_sb->s_fs_info; struct typed_work *p;
    struct ce_check_ctx ctx;struct ce_plan plan;
    u16 user[CE_MAX_USER];size_t v,i,u;u8 *payload=NULL;int rc;bool cap=false;
    struct tr_input tx={}; lockdep_assert_held(&m->write_lock);*unfit=false;
    if(!b->count||b->count>CE_MAX_USER||m->typed_pin!=inode||!m->sp_crc||
       m->write_failed||m->redo_closing)return -EUCLEAN;
    for(i=0;i<b->count;i++){
        v=folio_pos(b->folios[i])/B;if(v>=PS_N||(i&&user[i-1]>=v))return -EUCLEAN;user[i]=v;
    }
    p=kvzalloc(sizeof(*p),GFP_NOFS);if(!p)return -ENOMEM;
    ctx=(struct ce_check_ctx){.mnt=m,.p=p};
    /* Normal S was already tried by the caller: start at one extra page.
     * A before-pagecache joint dispatcher can start at zero instead. */
    rc=ce_plan_bounded(m->range_side,user,b->count,1,CE_MAX_EXTRA,CE_MAX_USER,
        ce_current_native_fit,&ctx,&plan);
    if(rc==CE_NO_FIT){*unfit=true;rc=-ENOSPC;goto out;}
    if(rc)goto out;
    payload=kvcalloc(plan.n,B,GFP_NOFS);if(!payload){rc=-ENOMEM;goto out;}
    for(i=u=0;i<plan.n;i++){
        if(u<b->count&&plan.edit[i]==user[u])memcpy(payload+i*B,b->data+(u++)*B,B);
        else{
            if(!rside(m->range_side,plan.edit[i])||rside(plan.next,plan.edit[i])){rc=-EUCLEAN;goto out;}
            rc=rntfs_read_disk(inode->i_sb,rphys(m->range_side,plan.edit[i]),payload+i*B,B);if(rc)goto out;
            if(typed_crc(payload+i*B,B)!=le32_to_cpu(m->sp_crc[plan.edit[i]])){rc=-EUCLEAN;goto out;}
        }
    }
    if(u!=b->count){rc=-EUCLEAN;goto out;}
    tx=(struct tr_input){.b=NULL,.page=plan.edit,.src=payload,.n=plan.n,.coalesced=true};
    rc=tr_publish_locked(inode,&tx,&cap);
    if(cap&&!rc)rc=-EUCLEAN;
    if(!rc)pr_info("POOL_COMBINED epoch=%llu user=%zu copy=%u\n",m->typed_epoch,b->count,plan.n_keep);
out:kvfree(p);kvfree(payload);return rc;
}
