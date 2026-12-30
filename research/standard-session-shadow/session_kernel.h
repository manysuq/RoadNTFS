/* SPDX-License-Identifier: GPL-2.0-only
 * NORMAL mounted-FS assumption, SHADOW ONLY. Every original exact live
 * check still dominates real DATA submission. No strict terminal proof.
 */
#include "session_gate.h"
static bool standard_normal_contract_shadow;
module_param(standard_normal_contract_shadow,bool,0400);
static DEFINE_MUTEX(standard_session_instance_lock);
static u64 standard_session_instance;

struct standard_session_shadow {
    struct rnsg_gate gate;
    struct rnsg_token token;
    size_t pages;
    u64 owner;
    u32 sequence;
    u64 initial_maps, prospective_hits, exact_compares, map_pages, mismatches, oracle_rejects;
    u64 map[];
};
static int standard_session_allocate(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct standard_session_shadow *s;
    u64 instance;
    if(!mnt->standard_normal_shadow_requested)return 0;
    if(!standard_normal_contract_shadow||BITS_PER_LONG!=64||B!=RNSG_PAGE||
       !PS_N||PS_N>RNSG_MAX_MAP||mnt->profile->logical[0]!=(u64)PS_N*B)
        return -EOPNOTSUPP;
    s=kvzalloc(struct_size(s,map,PS_N),GFP_NOFS);
    if(!s)return -ENOMEM;
    mutex_lock(&standard_session_instance_lock);
    if(standard_session_instance==U64_MAX){
        mutex_unlock(&standard_session_instance_lock);kvfree(s);return -EOVERFLOW;
    }
    instance=++standard_session_instance;
    mutex_unlock(&standard_session_instance_lock);
    if(rnsg_init(&s->gate,instance)){kvfree(s);return -EUCLEAN;}
    s->pages=PS_N;
    mnt->standard_session_shadow=s;
    pr_info("STANDARD_SESSION_SHADOW normal_contract=1 assumes_no_raw_writers=1 strict_terminal=0 live_exact=1 prospective_only=1\n");
    return 0;
}
static void standard_session_latch(struct rntfs_sb *mnt)
{
    lockdep_assert_held(&mnt->write_lock);
    if(mnt->standard_session_shadow)rnsg_revoke(&mnt->standard_session_shadow->gate);
}
static void standard_session_free(struct rntfs_sb *mnt)
{
    struct standard_session_shadow *s=mnt->standard_session_shadow;
    if(!s)return;
    /* Existing VFS teardown drains the synchronous wf_data path first.
     * Gate itself owns no BIO callbacks, folio refs or deferred work. */
    WARN_ON_ONCE(rnsg_pending(&s->gate));
    rnsg_revoke(&s->gate);
    mnt->standard_session_shadow=NULL;kvfree(s);
}
static int standard_session_build_map(struct inode *inode)
{
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct standard_session_shadow *s=mnt->standard_session_shadow;
    struct rntfs_file_data *data=inode->i_private;
    size_t bytes=DIV_ROUND_UP_ULL(SWAP_VOLUME/B,8),i;
    u8 *seen;int rc=-EUCLEAN;
    lockdep_assert_held(&mnt->write_lock);
    if(!s||s->gate.phase!=RNSG_NEW||!data||!data->parser||mnt->write_failed||
       mnt->census_valid!=1||mnt->typed_pin!=inode||inode->i_ino!=mnt->profile->id[0]||
       s->pages!=PS_N||mnt->profile->logical[0]!=(u64)s->pages*B||
       memchr_inv(mnt->range_side,0,RMASK))return -EUCLEAN;
    seen=kvzalloc(bytes,GFP_NOFS);if(!seen)return -ENOMEM;
    /* Caller has performed the complete live legacy audit and per-member
     * oracle before this. Resolve EVERY page independently through both
     * already validated native origin and the inode parser. */
    for(i=0;i<s->pages;i++){
        u64 p=rphys(mnt,mnt->range_side,i),live=0,left=0;
        rc=rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,(u64)i*B,
            mnt->profile->logical[0],&live,&left);
        if(rc!=1||p!=live||!p||p==U64_MAX||p%B||p>SWAP_VOLUME-B||left<B){
            rc=-EUCLEAN;goto out;
        }
        s->map[i]=p;
    }
    rc=rnsg_map_validate(s->map,s->pages,SWAP_VOLUME,seen,bytes);if(rc)goto out;
    s->owner=inode->i_ino;s->sequence=inode->i_generation;
    rc=rnsg_qualify(&s->gate);
    if(!rc){s->initial_maps++;s->map_pages=s->pages;}
out:
    kvfree(seen);return rc;
}
/* Check the prospective immutable-map decision BEFORE the ordinary live
 * oracle. No gate decision is allowed to skip that oracle. */
static int standard_session_predict(struct inode *inode,const struct rntfs_buffered_batch *batch)
{
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct standard_session_shadow *s=mnt->standard_session_shadow;
    size_t i;u64 previous=0;
    lockdep_assert_held(&mnt->write_lock);
    if(!s)return 0;
    if(s->gate.phase!=RNSG_READY||s->owner!=inode->i_ino||s->sequence!=inode->i_generation||
       mnt->typed_pin!=inode||mnt->write_failed||mnt->redo_closing||mnt->census_valid!=1||
       !batch->count||batch->count>RNSG_MAX_BATCH||batch->count>batch->capacity||
       s->pages!=PS_N||mnt->profile->logical[0]!=(u64)s->pages*B)return -EUCLEAN;
    for(i=0;i<batch->count;i++){
        u64 off,p;
        if(!batch->folios[i])return -EUCLEAN;
        off=folio_pos(batch->folios[i]);
        if((i&&off<previous)||rnsg_map_at(s->map,s->pages,SWAP_VOLUME,off,&p))return -EUCLEAN;
        previous=off+B; /* map_at bounded offset < pages*B */
    }
    return 0;
}
static int standard_session_legacy_failure(struct rntfs_sb *mnt,int prediction,int rc)
{
    struct standard_session_shadow *s=mnt->standard_session_shadow;
    lockdep_assert_held(&mnt->write_lock);
    if(s){
        s->oracle_rejects++;
        if(s->gate.phase==RNSG_READY&&!prediction)s->mismatches++;
        rnsg_revoke(&s->gate);
    }
    return rc;
}
static int standard_session_after_oracle(struct inode *inode,struct rntfs_buffered_batch *batch,
                                         int prediction)
{
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct standard_session_shadow *s=mnt->standard_session_shadow;
    size_t i;int rc;
    lockdep_assert_held(&mnt->write_lock);
    if(!s)return 0;
    if(s->gate.phase==RNSG_NEW){
        rc=standard_session_build_map(inode);if(rc)goto fail;
        prediction=standard_session_predict(inode,batch);
    }else if(!prediction)s->prospective_hits++;
    if(prediction){rc=prediction;goto fail;}
    for(i=0;i<batch->count;i++){
        u64 p,off=folio_pos(batch->folios[i]);
        rc=rnsg_map_at(s->map,s->pages,SWAP_VOLUME,off,&p);
        if(rc||p!=batch->plan[i]){rc=-EUCLEAN;goto fail;}
    }
    s->exact_compares++;
    rc=rnsg_begin(&s->gate,batch,batch->count,&s->token);if(rc)goto fail;
    rc=rnsg_submit(&s->gate,&s->token);if(rc)goto fail;
    return 0;
fail:
    s->mismatches++;rnsg_revoke(&s->gate);return rc;
}
static int standard_session_sink_check(struct rntfs_sb *mnt,const struct rntfs_buffered_batch *batch)
{
    struct standard_session_shadow *s=mnt->standard_session_shadow;
    size_t i;
    lockdep_assert_held(&mnt->write_lock);
    if(!s)return 0;
    if(!rnsg_sink_admitted(&s->gate,&s->token,batch,batch->count))return -EUCLEAN;
    for(i=0;i<batch->count;i++){
        u64 p;
        if(!batch->folios[i]||rnsg_map_at(s->map,s->pages,SWAP_VOLUME,
            folio_pos(batch->folios[i]),&p)||p!=batch->plan[i])return -EUCLEAN;
    }
    return 0;
}
static int standard_session_io_done(struct rntfs_sb *mnt,int rc)
{
    struct standard_session_shadow *s=mnt->standard_session_shadow;
    lockdep_assert_held(&mnt->write_lock);
    /* wf_data returned only after all of its actual lower BIO completions
     * (or before any submission on preflight failure). */
    if(!s)return rc;
    return rnsg_complete(&s->gate,&s->token,rc);
}
static int standard_session_fence_start(struct rntfs_sb *mnt)
{
    struct standard_session_shadow *s=mnt->standard_session_shadow;
    lockdep_assert_held(&mnt->write_lock);
    return s?rnsg_fence_begin(&s->gate,&s->token):0;
}
static int standard_session_fence_done(struct rntfs_sb *mnt,int rc)
{
    struct standard_session_shadow *s=mnt->standard_session_shadow;
    lockdep_assert_held(&mnt->write_lock);
    return s?rnsg_fence_complete(&s->gate,&s->token,rc):rc;
}
static int standard_session_publish(struct rntfs_sb *mnt)
{
    struct standard_session_shadow *s=mnt->standard_session_shadow;
    lockdep_assert_held(&mnt->write_lock);
    return s?rnsg_publish(&s->gate,&s->token):0;
}
static void standard_session_shutdown(struct rntfs_sb *mnt)
{
    struct standard_session_shadow *s=mnt->standard_session_shadow;
    lockdep_assert_held(&mnt->write_lock);
    if(!s)return;
    pr_info("STANDARD_SESSION_SUMMARY normal_shadow=1 live_exact=1 strict_terminal=0 maps=%llu map_pages=%llu prospective=%llu full_compares=%llu acknowledgements=%llu mismatches=%llu oracle_rejects=%llu pending=%u\n",
        s->initial_maps,s->map_pages,s->prospective_hits,s->exact_compares,s->gate.published,
        s->mismatches,s->oracle_rejects,rnsg_pending(&s->gate)?1:0);
    rnsg_revoke(&s->gate);
}
