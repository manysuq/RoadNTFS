#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate Witness clean test: bounded scratch recycling and exact deterministic predecessor artifacts."""
import argparse,sys,subprocess
from pathlib import Path
here=Path(__file__).resolve().parent
def stage(out):
    subprocess.run([sys.executable,here.parent/'witness-virtual'/'stage.py','--out',out],check=True)
    def sub(name,old,new,n=1):
        p=out/name;s=p.read_text();assert s.count(old)==n,(name,old[:96],s.count(old));p.write_text(s.replace(old,new))
    g='guest_swap_kernel.h';v='vfs.c'
    sub(v,'struct typed_active *typed_pending;','''struct typed_active *typed_pending;
    struct typed_work *ws_idle;
    u64 ws_prior_hits,ws_cursor_hits,ws_scratch_hits;
''')
    sub(g,'struct typed_work {','''static bool ws_fast,ws_shadow;
module_param(ws_fast,bool,0400);
module_param(ws_shadow,bool,0400);
struct typed_work {
    /* Only generated immutable bytes, never a cached successful live read. */
    const void *ws_parser,*ws_profile;
    u64 ws_ce,ws_cl,ws_cs;
    u32 ws_ct;
    u8 ws_cm[RMASK];
    bool ws_bound;
''')
    sub(g,'static void rntfs_buffered_release_batch','''/* Called only under write_lock. At most one idle object per mount.
 * Every recycled object is freshly zeroed, exactly as kvzalloc, before any use.
 * The pending predecessor remains separately owned until superseded/drained. */
static struct typed_work *ws_work_get(struct rntfs_sb *mnt)
{
    struct typed_work *w;
    lockdep_assert_held(&mnt->write_lock);
    if(!ws_fast||!mnt->ws_idle)return kvzalloc(sizeof(*w),GFP_NOFS);
    w=mnt->ws_idle;mnt->ws_idle=NULL;memset(w,0,sizeof(*w));
    mnt->ws_scratch_hits++;
    return w;
}
static void ws_work_put(struct rntfs_sb *mnt,struct typed_work *w)
{
    lockdep_assert_held(&mnt->write_lock);
    if(!w)return;
    if(ws_fast&&!mnt->ws_idle)mnt->ws_idle=w;
    else kvfree(w);
}
/* Only a successfully published, current S predecessor is eligible.
 * No disk-supplied state, cross-mount handle, stale layout or OPEN replay. */
static const struct typed_work *ws_prior(const struct rntfs_sb *mnt, const struct typed_work *w,u64 epoch)
{
    const struct typed_active *a=mnt->typed_pending;
    if(!ws_fast||!mnt->typed_ready||mnt->write_failed||!a||a->fixed_pipe||
       !a->w||!a->w->ws_bound||a->w->ws_parser!=mnt->parser||
       a->w->ws_profile!=mnt->profile||a->generation!=epoch||
       epoch!=mnt->typed_epoch||a->s.state!=ACTIVE||a->s.old_epoch+1!=epoch||
       a->w->new_layout!=w->old_layout||w->old_layout!=mnt->typed_layout||
       memcmp(a->w->next,w->prior,RMASK)||memcmp(w->prior,mnt->range_side,RMASK))
        return NULL;
    return a->w;
}
static int ws_expected(struct rntfs_sb *mnt,struct typed_work *w,u64 epoch)
{
    const struct en_state *enp=mnt->profile;
    const struct typed_work *p=ws_prior(mnt,w,epoch);
    int rc;
    if(!p)return expected(mnt,w,epoch);
    memcpy(w->expected_old,p->expected_new,2*B);
    if(ws_shadow){
        rc=rntfs_range_expected(mnt->parser,&mnt->fragment,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
            epoch,w->old_layout,swap_group_at,SWAP_GROUPS,swap_initial_groups,w->prior,w->raw_plan,w->decoded,w->range_runs,ARRAY_SIZE(w->range_runs));
        if(rc||memcmp(w->raw_plan,w->expected_old,2*B))return -EUCLEAN;
    }
    mnt->ws_prior_hits++;
    /* All future FILE capacity, mapping, guard and live proof checks remain. */
    rc=rntfs_range_expected(mnt->parser,&mnt->fragment,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
           epoch+1,w->new_layout,swap_group_at,SWAP_GROUPS,swap_initial_groups,w->next,w->expected_new,w->decoded,w->range_runs,ARRAY_SIZE(w->range_runs));
    if(rc)return rc;
    rc=rntfs_typed_guard(mnt->parser,SWAP_DIRTY_GROUP,SWAP_MIRROR_GROUP,swap_guard_clean,w->dirty_guard);
    return rc==-ENOSPC?-EUCLEAN:rc;
}
static int ws_checkpoint(struct rntfs_sb *mnt,struct typed_work *w)
{
    const struct typed_work *p=ws_prior(mnt,w,mnt->typed_epoch);
    int rc;
    if(!p||p->ws_ce!=mnt->sc_epoch||p->ws_cl!=mnt->sc_layout||
       p->ws_cs!=mnt->sc_serial||p->ws_ct!=mnt->sc_tag||memcmp(p->ws_cm,mnt->sc_mask,RMASK))
        return super_checkpoint_group(mnt,w);
    if(ws_shadow){
        rc=super_checkpoint_group(mnt,w);
        if(rc||memcmp(w->sc_home,p->sc_home,2*B))return -EUCLEAN;
    }else memcpy(w->sc_home,p->sc_home,2*B);
    mnt->ws_cursor_hits++;
    return 0;
}
static void rntfs_buffered_release_batch''')
    sub(g,'if(!witness_clean||joint_s_layout!=2','if((ws_shadow&&!ws_fast)||!witness_clean||joint_s_layout!=2')
    sub(g,'a=kzalloc(sizeof(*a),GFP_NOFS);w=kvzalloc(sizeof(*w),GFP_NOFS);future=kvzalloc(mapsz,GFP_NOFS);','a=kzalloc(sizeof(*a),GFP_NOFS);w=ws_work_get(mnt);future=kvzalloc(mapsz,GFP_NOFS);')
    sub(g,'rc=expected(mnt,w,epoch);','rc=ws_expected(mnt,w,epoch);',2)
    sub(g,'rc=super_checkpoint_group(mnt,w);if(rc)return rc;','rc=ws_checkpoint(mnt,w);if(rc)return rc;')
    sub(g,'rc=origin_audit(sb,w);if(rc)return rc;\n    if(admission_trace)', '''rc=origin_audit(sb,w);if(rc)return rc;
    w->ws_parser=mnt->parser;w->ws_profile=mnt->profile;
    w->ws_ce=mnt->sc_epoch;w->ws_cl=mnt->sc_layout;w->ws_cs=mnt->sc_serial;w->ws_ct=mnt->sc_tag;
    memcpy(w->ws_cm,mnt->sc_mask,RMASK);w->ws_bound=true;
    if(admission_trace)''')
    sub(g,'    kvfree(a->w);kfree(a);\n    return 0;','    ws_work_put(mnt,a->w);kfree(a);\n    return 0;')
    sub(g,'kvfree(old->w);kfree(old);','ws_work_put(mnt,old->w);kfree(old);',2)
    sub(g,'out:kvfree(decision);kvfree(future);kvfree(w);kfree(a);return rc;','out:kvfree(decision);kvfree(future);ws_work_put(mnt,w);kfree(a);return rc;')
    sub(g,'mnt->typed_ready=false;\n    pr_info("TYPED_SHUTDOWN', '''mnt->typed_ready=false;
    pr_info("WS_FAST_COUNTS prior=%llu cursor=%llu scratch=%llu shadow=%u\\n",
       mnt->ws_prior_hits,mnt->ws_cursor_hits,mnt->ws_scratch_hits,ws_shadow);
    pr_info("TYPED_SHUTDOWN''')
    sub(g,'if(a){kvfree(a->w);kfree(a);}if(pin)iput(pin);','if(a){kvfree(a->w);kfree(a);}kvfree(mnt->ws_idle);mnt->ws_idle=NULL;if(pin)iput(pin);')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    stage(p.parse_args().out.absolute())
