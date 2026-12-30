#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate conditional NORMAL mount fast experiment; no default or strict promotion."""
import argparse,hashlib,importlib.util,json,shutil
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-session-shadow'
sp=importlib.util.spec_from_file_location('std_shadow',P/'stage.py');base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
def stage(out):
 orig=base.stage(out);expected=json.loads((P/'staged-sources.json').read_text())['candidate'];assert orig['candidate']==expected
 def sub(n,a,b):
  p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:160],s.count(a));p.write_text(s.replace(a,b))
 def edit(n,first,last,a,b):
  p=out/n;s=p.read_text();i=s.index(first);j=s.index(last,i+len(first));x=s[i:j];assert x.count(a)==1,(n,first,a,x.count(a));p.write_text(s[:i]+x.replace(a,b)+s[j:])
 v='vfs.c';k='guest_swap_kernel.h';s='standard_kernel.h';q='session_kernel.h';pool='pool_map.h';r='parser.rs'
 sub(v,'static void standard_session_latch(struct rntfs_sb *);','static void standard_session_latch(struct rntfs_sb *);\nstatic int standard_fast_write_admission(struct inode *);')
 sub(v,'    struct standard_session_shadow *standard_session_shadow;\n    bool standard_normal_shadow_requested;', '''    struct standard_session_shadow *standard_session_shadow;
    bool standard_normal_shadow_requested,standard_normal_fast_requested;
    size_t standard_fast_volume_state_bytes;
    u64 standard_fast_map_generation;
    atomic_t standard_fast_observed_error;''')
 sub(v,'struct rntfs_context {\n    bool standard_normal_shadow_requested;','struct rntfs_context {\n    bool standard_normal_shadow_requested,standard_normal_fast_requested;')
 sub(v,'    mount->standard_normal_shadow_requested=opt->standard_normal_shadow_requested;', '''    mount->standard_normal_shadow_requested=opt->standard_normal_shadow_requested;
    mount->standard_normal_fast_requested=opt->standard_normal_fast_requested;
    mount->standard_fast_volume_state_bytes=state_size;
    mount->standard_fast_map_generation=1;
    atomic_set(&mount->standard_fast_observed_error,0);''')
 sub(v,'    if(opt->standard_normal_shadow_requested&&!standard_normal_contract_shadow)return -EOPNOTSUPP;', '''    if(opt->standard_normal_shadow_requested&&!standard_normal_contract_shadow)return -EOPNOTSUPP;
    if(opt->standard_normal_fast_requested&&!standard_normal_contract_fast)return -EOPNOTSUPP;
    if(opt->standard_normal_shadow_requested&&opt->standard_normal_fast_requested)return -EINVAL;''')
 sub(v,'    if(mnt->standard_normal_shadow_requested!=opt->standard_normal_shadow_requested){','    if(mnt->standard_normal_shadow_requested!=opt->standard_normal_shadow_requested||\n       mnt->standard_normal_fast_requested!=opt->standard_normal_fast_requested){')
 sub(v,'    if(strcmp(p->key,"standard_data_only"))return -ENOPARAM;', '''    if(!strcmp(p->key,"standard_normal_contract_fast_no_raw_metadata_writers")){
        if(p->type!=fs_value_is_flag)return -EINVAL;
        opt->standard_normal_fast_requested=true;return 0;
    }
    if(strcmp(p->key,"standard_data_only"))return -ENOPARAM;''')
 sub(v,'/* Called only by the synchronous parser in process context. No user pointer','''/* Terminal observation for conditional fast only. No mutex recursion: low
 * read callbacks may be under write_lock or on an ordinary reader. An
 * atomic latched observation is never cleared in this mount. The writer
 * checks it before admission/submit and after its actual checked fence. */
static bool standard_fast_error(const struct rntfs_sb *mnt)
{
    return mnt->standard_normal_fast_requested&&atomic_read(&mnt->standard_fast_observed_error);
}
static int standard_fast_note_error(struct super_block *sb,int rc)
{
    struct rntfs_sb *mnt=sb?sb->s_fs_info:NULL;
    if((rc==-EIO||rc==-EUCLEAN||rc==-ESTALE)&&mnt&&READ_ONCE(mnt->standard_normal_fast_requested))
        atomic_xchg(&mnt->standard_fast_observed_error,1);
    return rc;
}
/* Called only by the synchronous parser in process context. No user pointer''')
 # Exact reader errors, including bounds/read failures; no extra work for successful callback.
 edit(v,'int rntfs_read_disk(void *ctx, u64 off, u8 *dst, size_t count)\n{','int rntfs_compare_native_block','\t\treturn -EIO;\n\twhile (count)', '\t\treturn standard_fast_note_error(sb,-EIO);\n\twhile (count)')
 edit(v,'int rntfs_read_disk(void *ctx, u64 off, u8 *dst, size_t count)\n{','int rntfs_compare_native_block','\t\tif (!bh)\n\t\t\treturn -EIO;','\t\tif (!bh)\n\t\t\treturn standard_fast_note_error(sb,-EIO);')
 edit(v,'int rntfs_read_disk_window(void *ctx, u64 off, u8 *dst, size_t count, size_t window)\n{','int rntfs_read_disk_bulk(void *ctx','\t\treturn -EIO;\n\tinner', '\t\treturn standard_fast_note_error(sb,-EIO);\n\tinner')
 edit(v,'int rntfs_read_disk_window(void *ctx, u64 off, u8 *dst, size_t count, size_t window)\n{','int rntfs_read_disk_bulk(void *ctx','\tif (!bh)\n\t\treturn -EIO;','\tif (!bh)\n\t\treturn standard_fast_note_error(sb,-EIO);')
 edit(v,'int rntfs_read_disk_window(void *ctx, u64 off, u8 *dst, size_t count, size_t window)\n{','int rntfs_read_disk_bulk(void *ctx','return rc < 0 ? -EIO : 0;','return rc < 0 ? standard_fast_note_error(sb,-EIO) : 0;')
 edit(v,'int rntfs_read_disk_bulk(void *ctx, u64 off, u8 *dst, size_t count)\n{','void rntfs_readahead_disk(void *ctx, u64 off, size_t count)\n{','\t\treturn -EIO;\n\tif (count <','\t\treturn standard_fast_note_error(sb,-EIO);\n\tif (count <')
 edit(v,'int rntfs_read_disk_bulk(void *ctx, u64 off, u8 *dst, size_t count)\n{','void rntfs_readahead_disk(void *ctx, u64 off, size_t count)\n{','return bdev_rw_virt(sb->s_bdev, off >> 9, dst, count, REQ_OP_READ);','return standard_fast_note_error(sb,bdev_rw_virt(sb->s_bdev, off >> 9, dst, count, REQ_OP_READ));')
 edit(v,'int rntfs_compare_native_block(void *ctx,u64 off,const u8 *expected,size_t count)\n{','#include "native_validation.h"','end>bdev_nr_bytes(sb->s_bdev))return -EIO;','end>bdev_nr_bytes(sb->s_bdev))return standard_fast_note_error(sb,-EIO);')
 edit(v,'int rntfs_compare_native_block(void *ctx,u64 off,const u8 *expected,size_t count)\n{','#include "native_validation.h"','if(!bh)return -EIO;','if(!bh)return standard_fast_note_error(sb,-EIO);')
 # Observed parser/read errors returned to VFS, including metadata errors with no failed lower read.
 edit(v,'static struct dentry *rntfs_lookup(','struct rntfs_emit_context','\tif (rc < 0)\n\t\treturn ERR_PTR(rc);\n\tif (IS_ERR(inode))\n\t\treturn ERR_CAST(inode);','\tif (rc < 0)\n\t\treturn ERR_PTR(standard_fast_note_error(sb,rc));\n\tif (IS_ERR(inode)) {\n        standard_fast_note_error(sb,PTR_ERR(inode));\n\t\treturn ERR_CAST(inode);\n    }')
 edit(v,'static int rntfs_iterate(','static int rntfs_fill_folio','return rntfs_cached_dir_iterate(cached->entries, cached->count,\n\t\t\t\t\t\tcached->names, cached->name_capacity,\n\t\t\t\t\t\tctx->pos - 2, &emit);','return standard_fast_note_error(sb,rntfs_cached_dir_iterate(cached->entries, cached->count,\n\t\t\t\t\t\tcached->names, cached->name_capacity,\n\t\t\t\t\t\tctx->pos - 2, &emit));')
 edit(v,'static int rntfs_iterate(','static int rntfs_fill_folio','\treturn rc;\n}', '\treturn standard_fast_note_error(sb,rc);\n}')
 edit(v,'static int rntfs_statfs(','static int rntfs_redo_sync_fs','unlock:\n    mutex_unlock(&mnt->write_lock);','unlock:\n    standard_fast_note_error(sb,rc);\n    mutex_unlock(&mnt->write_lock);')
 edit(v,'static ssize_t rntfs_read_iter(','static ssize_t rntfs_splice_read','return generic_file_read_iter(iocb,to);','rc=generic_file_read_iter(iocb,to);if(rc<0)standard_fast_note_error(file_inode(iocb->ki_filp)->i_sb,(int)rc);return rc;')
 # Errors on the actual serialized buffered refill and write admission remain terminal.
 edit(v,'static int rntfs_buffered_fill_locked(','static int rntfs_buffered_read_folio','if(preserve>n || (preserve && n!=RNTFS_SCRATCH))return -EUCLEAN;','if(preserve>n || (preserve && n!=RNTFS_SCRATCH))return standard_fast_note_error(sb,-EUCLEAN);')
 edit(v,'static int rntfs_buffered_fill_locked(','static int rntfs_buffered_read_folio','if(borrow_folios&&folio_test_writeback(folio))return -EUCLEAN;','if(borrow_folios&&folio_test_writeback(folio))return standard_fast_note_error(sb,-EUCLEAN);')
 edit(v,'static int rntfs_buffered_fill_locked(','static int rntfs_buffered_read_folio','if (mnt->write_failed || mnt->redo_closing) {rc=-EIO;goto out;}','if(standard_fast_error(mnt)){rntfs_latch_write_failed_locked(mnt);rc=-EIO;goto out;}\n    if (mnt->write_failed || mnt->redo_closing) {rc=-EIO;goto out;}')
 edit(v,'static int rntfs_buffered_fill_locked(','static int rntfs_buffered_read_folio','if (rc==-EUCLEAN) {','if (rc==-EUCLEAN || (mnt->standard_normal_fast_requested&&(rc==-EIO||rc==-ESTALE))) {')
 edit(v,'static int rntfs_fsync(','static int rntfs_set_times_locked','if (READ_ONCE(mnt->write_failed) || READ_ONCE(mnt->redo_closing))','if (READ_ONCE(mnt->write_failed) || READ_ONCE(mnt->redo_closing)||standard_fast_error(mnt))')
 edit(v,'static int rntfs_fsync(','static int rntfs_set_times_locked','if (!rc && (mnt->write_failed || mnt->redo_closing)) rc=-EIO;','if(standard_fast_error(mnt))rntfs_latch_write_failed_locked(mnt);\n        if (!rc && (mnt->write_failed || mnt->redo_closing)) rc=-EIO;')
 # Unreachable old layout mutators must fail closed even if future accidental call edge appears.
 sub(k,'extern int rntfs_lab_cached_alloc_piece(const void *,const void *,u64,u64,u64 *,u64 *);','extern int rntfs_lab_cached_alloc_piece(const void *,const void *,u64,u64,u64 *,u64 *);\nextern int rntfs_lab_fast_cached_piece(const void *,size_t,const void *,size_t,u64,u64,u64 *,u64 *);')
 sub(k,'    rc=rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,0,mnt->profile->logical[0],&phys,&span);','''    if(mnt->standard_normal_fast_requested)
        rc=rntfs_lab_fast_cached_piece(mnt->parser,mnt->standard_fast_volume_state_bytes,data->parser,data->parser_bytes,0,mnt->profile->logical[0],&phys,&span);
    else rc=rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,0,mnt->profile->logical[0],&phys,&span);''')
 edit(k,'static int typed_drain_locked(','static void typed_worker','    if(!a)return 0;','    if(!a)return 0;\n    if(mnt->standard_normal_fast_requested){rntfs_latch_write_failed_locked(mnt);return -EROFS;}')
 edit(k,'static int typed_publish_locked(','static int standard_publish_locked(struct inode *,','    lockdep_assert_held(&mnt->write_lock);','    lockdep_assert_held(&mnt->write_lock);\n    if(mnt->standard_normal_fast_requested){rntfs_latch_write_failed_locked(mnt);return -EROFS;}')
 edit(k,'static ssize_t typed_buffered_write_iter(','struct future_proof','    inode_lock(inode);mutex_lock(&mnt->write_lock);','    inode_lock(inode);mutex_lock(&mnt->write_lock);\n    if(standard_fast_error(mnt)){rc=-EIO;goto refuse;}')
 edit(k,'static ssize_t typed_buffered_write_iter(','struct future_proof','    if(mnt->typed_pin!=inode){rc=-EUCLEAN;goto refuse;}','    if(mnt->typed_pin!=inode){rc=-EUCLEAN;goto refuse;}\n    if(mnt->standard_normal_fast_requested){rc=standard_fast_write_admission(inode);if(rc)goto refuse;}')
 edit(k,'static int typed_buffered_commit(','static void typed_shutdown','    if(mnt->write_failed||mnt->redo_closing){rc=-EIO;goto out;}','    if(mnt->write_failed||mnt->redo_closing||standard_fast_error(mnt)){rc=-EIO;goto out;}')
 sub(pool,' for(i=0;i<n;i++){\n  struct buffer_head *bh=w->bh[i];void *p;',' if(standard_fast_error(mnt)){rc=-EIO;goto out;} /* before first cache byte change */\n for(i=0;i<n;i++){\n  struct buffer_head *bh=w->bh[i];void *p;')
 # Shared adapter: preserve shadow and default routes, add explicit separate fast certificate.
 sub(q,' * NORMAL mounted-FS assumption, SHADOW ONLY. Every original exact live\n * check still dominates real DATA submission. No strict terminal proof.',' * Conditional NORMAL mount: shadow retains full exact validation; separate\n * fast opt-in may omit only repeated qualified native census. No strict terminal proof.')
 sub(q,'#include "session_gate.h"','#include "session_gate.h"\n#include "fast_binding.h"')
 sub(q,'module_param(standard_normal_contract_shadow,bool,0400);','module_param(standard_normal_contract_shadow,bool,0400);\nstatic bool standard_normal_contract_fast;\nmodule_param(standard_normal_contract_fast,bool,0400);')
 sub(q,'    u64 initial_maps, prospective_hits, exact_compares, map_pages, mismatches, oracle_rejects;','''    u64 initial_maps, prospective_hits, exact_compares, map_pages, mismatches, oracle_rejects;
    bool fast;
    struct rnsg_fast_cert fast_cert;
    u64 fast_full_census,fast_omitted_census;''')
 sub(q,'    if(!mnt->standard_normal_shadow_requested)return 0;\n    if(!standard_normal_contract_shadow||BITS_PER_LONG!=64||B!=RNSG_PAGE||','''    if(!mnt->standard_normal_shadow_requested&&!mnt->standard_normal_fast_requested)return 0;
    if((mnt->standard_normal_shadow_requested==mnt->standard_normal_fast_requested)||
       (mnt->standard_normal_shadow_requested&&!standard_normal_contract_shadow)||
       (mnt->standard_normal_fast_requested&&!standard_normal_contract_fast)||BITS_PER_LONG!=64||B!=RNSG_PAGE||''')
 sub(q,'    s->pages=PS_N;\n    mnt->standard_session_shadow=s;\n    pr_info("STANDARD_SESSION_SHADOW normal_contract=1 assumes_no_raw_writers=1 strict_terminal=0 live_exact=1 prospective_only=1\\n");','''    s->pages=PS_N;s->fast=mnt->standard_normal_fast_requested;
    mnt->standard_session_shadow=s;
    if(s->fast)pr_info("STANDARD_SESSION_FAST normal_contract=1 assumes_no_raw_metadata_writers=1 strict_terminal=0 live_home_control=1 checked_flush=1\\n");
    else pr_info("STANDARD_SESSION_SHADOW normal_contract=1 assumes_no_raw_writers=1 strict_terminal=0 live_exact=1 prospective_only=1\\n");''')
 sub(q,'    if(mnt->standard_session_shadow)rnsg_revoke(&mnt->standard_session_shadow->gate);','''    if(mnt->standard_session_shadow){
        struct standard_session_shadow *s=mnt->standard_session_shadow;
        if(s->fast)rnsg_fast_invalidate(&s->fast_cert,&s->gate,&mnt->standard_fast_map_generation);
        else rnsg_revoke(&s->gate);
    }''')
 sub(q,'    rnsg_revoke(&s->gate);\n    mnt->standard_session_shadow=NULL;kvfree(s);','''    if(s->fast)rnsg_fast_invalidate(&s->fast_cert,&s->gate,&mnt->standard_fast_map_generation);
    else rnsg_revoke(&s->gate);
    mnt->standard_session_shadow=NULL;kvfree(s);''')
 sub(q,'static int standard_session_build_map(struct inode *inode)','''/* This identity is sampled under the same mount write_lock as the native
 * oracle, synchronous writer, typed-map readers and terminal error latch. */
static int standard_fast_identity(struct inode *inode,struct rnsg_fast_identity *id)
{
    struct super_block *sb=inode->i_sb;struct rntfs_sb *mnt=sb->s_fs_info;
    struct rntfs_file_data *d=inode->i_private;
    lockdep_assert_held(&mnt->write_lock);
    if(!mnt->standard_normal_fast_requested||!mnt->typed_ready||mnt->typed_pin!=inode||
       !d||!d->parser||d->resident||d->compression_unit||d->parser_charge||
       d->parser_bytes!=rntfs_lab_file_state_size()||mnt->standard_fast_volume_state_bytes!=rntfs_state_size()||
       !mnt->profile||inode->i_ino!=mnt->profile->id[0]||inode->i_generation!=mnt->profile->seq[0]||
       !S_ISREG(inode->i_mode)||inode->i_nlink!=1||i_size_read(inode)!=mnt->profile->logical[0]||
       mnt->typed_epoch||d->typed_epoch||mnt->typed_layout||mnt->sc_layout||mnt->typed_pending||
       mnt->ss_serial||mnt->sc_epoch||mnt->sp_crc||mnt->journal||mnt->redo||mnt->redo_async||
       mnt->census_valid!=1||mnt->census_disabled||mnt->write_failed||mnt->redo_closing||
       standard_fast_error(mnt)||sb_rdonly(sb)||bdev_read_only(sb->s_bdev)||sb->s_blocksize!=B||PAGE_SIZE!=B||
       bdev_logical_block_size(sb->s_bdev)!=512||bdev_physical_block_size(sb->s_bdev)!=B||
       bdev_nr_bytes(sb->s_bdev)!=SWAP_VOLUME||memchr_inv(mnt->range_side,0,RMASK))return -EUCLEAN;
    *id=(struct rnsg_fast_identity){.mount=mnt,.sb=sb,.bdev=sb->s_bdev,.profile=mnt->profile,
        .volume_state=mnt->parser,.inode=inode,.file_state=d->parser,.census_current=mnt->census_current,.census_saved=mnt->census_saved,
        .volume_state_bytes=mnt->standard_fast_volume_state_bytes,.file_bytes=d->parser_bytes,.census_len=mnt->census_len,
        .owner=inode->i_ino,.sequence=inode->i_generation,.logical=mnt->profile->logical[0],.volume_bytes=bdev_nr_bytes(sb->s_bdev),
        .epoch=mnt->typed_epoch,.file_epoch=d->typed_epoch,.layout=mnt->typed_layout,.map_generation=mnt->standard_fast_map_generation};
    return rnsg_fast_identity_valid(id)?0:-EUCLEAN;
}
static int standard_fast_bound_now(struct inode *inode,struct standard_session_shadow *s)
{
    struct rnsg_fast_identity id;struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    int rc=standard_fast_identity(inode,&id);if(rc)return rc;
    return rnsg_fast_bound(&s->fast_cert,&s->gate,&id,standard_fast_error(mnt))?0:-EUCLEAN;
}
static int standard_fast_write_admission(struct inode *inode)
{
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;struct standard_session_shadow *s=mnt->standard_session_shadow;
    struct rnsg_fast_identity id;int rc;
    lockdep_assert_held(&mnt->write_lock);
    if(!s||!s->fast)return -EUCLEAN;
    rc=standard_fast_identity(inode,&id);if(rc)return rc;
    if(s->gate.phase==RNSG_NEW)return (!s->gate.published&&!s->fast_cert.valid)?0:-EUCLEAN;
    return rnsg_fast_can_omit(&s->fast_cert,&s->gate,&id,standard_fast_error(mnt))?0:-EUCLEAN;
}
/* 0: first full warm census must run, 1: ONLY that repeated census may
 * be omitted; negative: fail closed, never replace/requalify old cert. */
static int standard_fast_census_decision(struct inode *inode,int prediction)
{
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;struct standard_session_shadow *s=mnt->standard_session_shadow;
    struct rnsg_fast_identity id;int rc;
    lockdep_assert_held(&mnt->write_lock);
    if(!s||!s->fast)return -EUCLEAN;
    rc=standard_fast_identity(inode,&id);if(rc)return rc;
    if(s->gate.phase==RNSG_NEW){
        if(s->fast_full_census||s->fast_omitted_census||s->fast_cert.valid||s->gate.published)return -EUCLEAN;
        s->fast_full_census++;return 0;
    }
    if(prediction||s->initial_maps!=1||s->map_pages!=s->pages||s->fast_full_census!=1||
       !rnsg_fast_can_omit(&s->fast_cert,&s->gate,&id,standard_fast_error(mnt)))return -EUCLEAN;
    s->fast_omitted_census++;return 1;
}
static int standard_session_cached_piece(struct rntfs_sb *mnt,struct rntfs_file_data *data,u64 off,u64 *p,u64 *left)
{
    if(mnt->standard_normal_fast_requested)return rntfs_lab_fast_cached_piece(mnt->parser,
        mnt->standard_fast_volume_state_bytes,data->parser,data->parser_bytes,off,mnt->profile->logical[0],p,left);
    return rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,off,mnt->profile->logical[0],p,left);
}
static int standard_session_build_map(struct inode *inode)''')
 sub(q,'    u8 *seen;int rc=-EUCLEAN;','    u8 *seen;int rc=-EUCLEAN;struct rnsg_fast_identity id;')
 sub(q,'    seen=kvzalloc(bytes,GFP_NOFS);if(!seen)return -ENOMEM;','''    if(s->fast){
        if(s->fast_full_census!=1||s->fast_omitted_census)return -EUCLEAN;
        rc=standard_fast_identity(inode,&id);if(rc)return rc;
    }
    seen=kvzalloc(bytes,GFP_NOFS);if(!seen)return -ENOMEM;''')
 sub(q,'        rc=rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,(u64)i*B,\n            mnt->profile->logical[0],&live,&left);','        rc=standard_session_cached_piece(mnt,data,(u64)i*B,&live,&left);')
 sub(q,'    rc=rnsg_qualify(&s->gate);\n    if(!rc){s->initial_maps++;s->map_pages=s->pages;}','''    rc=rnsg_qualify(&s->gate);
    if(!rc&&s->fast)rc=rnsg_fast_certify(&s->fast_cert,&s->gate,&id,true,true,standard_fast_error(mnt));
    if(!rc){s->initial_maps++;s->map_pages=s->pages;}''')
 sub(q,'/* Check the prospective immutable-map decision BEFORE the ordinary live\n * oracle. No gate decision is allowed to skip that oracle. */','/* Check immutable map and bound identity before the remaining live\n * oracle. Shadow still executes every check; fast only may omit the repeated census. */')
 sub(q,'    for(i=0;i<batch->count;i++){\n        u64 off,p;','    if(s->fast&&standard_fast_bound_now(inode,s))return -EUCLEAN;\n    for(i=0;i<batch->count;i++){\n        u64 off,p;')
 sub(q,'        rnsg_revoke(&s->gate);\n    }\n    return rc;','        standard_session_latch(mnt);\n    }\n    return rc;')
 sub(q,'    if(prediction){rc=prediction;goto fail;}','    if(prediction){rc=prediction;goto fail;}\n    if(s->fast&&(rc=standard_fast_bound_now(inode,s)))goto fail;')
 sub(q,'    s->mismatches++;rnsg_revoke(&s->gate);return rc;','    s->mismatches++;standard_session_latch(mnt);return rc;')
 sub(q,'    if(!rnsg_sink_admitted(&s->gate,&s->token,batch,batch->count))return -EUCLEAN;','''    if(!rnsg_sink_admitted(&s->gate,&s->token,batch,batch->count))return -EUCLEAN;
    if(s->fast&&(!mnt->typed_pin||standard_fast_bound_now(mnt->typed_pin,s)))return -EUCLEAN;''')
 sub(q,'    return s?rnsg_publish(&s->gate,&s->token):0;','''    if(!s)return 0;
    /* Actual fence already succeeded. Atomic RMW linearizes any concurrent
     * read-error observation relative to ack; a later error revokes reuse. */
    if(s->fast&&(!mnt->typed_pin||standard_fast_bound_now(mnt->typed_pin,s)||
       atomic_cmpxchg(&mnt->standard_fast_observed_error,0,0))){standard_session_latch(mnt);return -EIO;}
    return rnsg_publish(&s->gate,&s->token);''')
 sub(q,'    pr_info("STANDARD_SESSION_SUMMARY normal_shadow=1 live_exact=1 strict_terminal=0 maps=%llu map_pages=%llu prospective=%llu full_compares=%llu acknowledgements=%llu mismatches=%llu oracle_rejects=%llu pending=%u\\n",','''    if(s->fast)pr_info("STANDARD_FAST_SUMMARY normal_fast=1 assumes_no_raw_metadata_writers=1 strict_terminal=0 live_home_control=1 maps=%llu map_pages=%llu prospective=%llu member_compares=%llu full_census=%llu omitted_census=%llu acknowledgements=%llu mismatches=%llu oracle_rejects=%llu pending=%u observed_error=%d\\n",
        s->initial_maps,s->map_pages,s->prospective_hits,s->exact_compares,s->fast_full_census,s->fast_omitted_census,s->gate.published,s->mismatches,s->oracle_rejects,rnsg_pending(&s->gate)?1:0,atomic_read(&mnt->standard_fast_observed_error));
    else pr_info("STANDARD_SESSION_SUMMARY normal_shadow=1 live_exact=1 strict_terminal=0 maps=%llu map_pages=%llu prospective=%llu full_compares=%llu acknowledgements=%llu mismatches=%llu oracle_rejects=%llu pending=%u\\n",''')
 sub(q,'    rnsg_revoke(&s->gate);\n}\n','    standard_session_latch(mnt);\n}\n')
 sub(s,'    if(mnt->standard_normal_shadow_requested){rc=standard_session_allocate(sb);if(rc)return rc;}','    if(mnt->standard_normal_shadow_requested||mnt->standard_normal_fast_requested){rc=standard_session_allocate(sb);if(rc)return rc;}')
 sub(s,'    /* The original independent live exact validator still dominates ALL submissions. */','    /* Home/control and independent per-member proof dominate all submissions.\n     * Only the separate qualified NORMAL fast mode may omit the repeated census. */')
 sub(s,'    rc=origin_audit(sb,w);if(rc)return mnt->standard_session_shadow?standard_session_legacy_failure(mnt,prediction,rc):rc;','''    if(mnt->standard_normal_fast_requested){
        rc=standard_fast_census_decision(inode,prediction);
        if(rc<0)return standard_session_legacy_failure(mnt,prediction,rc);
        if(!rc){rc=origin_audit(sb,w);if(rc)return standard_session_legacy_failure(mnt,prediction,rc);}
    }else{
        rc=origin_audit(sb,w);if(rc)return mnt->standard_session_shadow?standard_session_legacy_failure(mnt,prediction,rc):rc;
    }''')
 sub(s,'        rc=rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,off,mnt->profile->logical[0],&live,&left);','        rc=standard_session_cached_piece(mnt,data,off,&live,&left);')
 sub(s,'    if(rc)rntfs_latch_write_failed_locked(mnt);\n    if(mnt->standard_session_shadow)standard_session_shutdown(mnt);','    if(rc||standard_fast_error(mnt))rntfs_latch_write_failed_locked(mnt);\n    if(mnt->standard_session_shadow)standard_session_shutdown(mnt);')
 # Serialize parser-level invalidation before releasing the same writer lock.
 # The atomic latch still handles callbacks which cannot take write_lock.
 sub(v,'if((rc==-EIO||rc==-EUCLEAN||rc==-ESTALE)&&mnt&&READ_ONCE(mnt->standard_normal_fast_requested))',
       'if((rc==-EIO||rc==-EUCLEAN||rc==-ESTALE||rc==-EOVERFLOW||rc==-EBADMSG||rc==-EILSEQ||rc==-EREMOTEIO||rc==-ETIMEDOUT||rc==-ENODEV||rc==-ENXIO)&&mnt&&READ_ONCE(mnt->standard_normal_fast_requested))')
 sub(v,'/* Called only by the synchronous parser in process context. No user pointer','''static int standard_fast_note_io_error(struct super_block *sb,int rc)
{
    struct rntfs_sb *mnt=sb?sb->s_fs_info:NULL;
    if(rc<0&&mnt&&READ_ONCE(mnt->standard_normal_fast_requested))
        atomic_xchg(&mnt->standard_fast_observed_error,1);
    return rc;
}
/* Called only by the synchronous parser in process context. No user pointer''')
 sub(v,'return standard_fast_note_error(sb,bdev_rw_virt(sb->s_bdev, off >> 9, dst, count, REQ_OP_READ));',
       'return standard_fast_note_io_error(sb,bdev_rw_virt(sb->s_bdev, off >> 9, dst, count, REQ_OP_READ));')
 edit(v,'static struct dentry *rntfs_lookup(','struct rntfs_emit_context',
      'out:\n\tif (locked)\n\t\tmutex_unlock(&mount->write_lock);',
      'out:\n\t/* Parser discovered the error while serialized. Observe it before unlock. */\n\tstandard_fast_note_error(sb,rc);\n\tif(IS_ERR(inode))standard_fast_note_error(sb,PTR_ERR(inode));\n\tif (locked)\n\t\tmutex_unlock(&mount->write_lock);')
 edit(v,'static struct dentry *rntfs_lookup(','struct rntfs_emit_context',
      '\tif (rc < 0)\n\t\treturn ERR_PTR(standard_fast_note_error(sb,rc));\n\tif (IS_ERR(inode)) {\n        standard_fast_note_error(sb,PTR_ERR(inode));\n\t\treturn ERR_CAST(inode);\n    }',
      '\tif (rc < 0)\n\t\treturn ERR_PTR(rc);\n\tif (IS_ERR(inode))\n\t\treturn ERR_CAST(inode);')
 edit(v,'static int rntfs_iterate(','static int rntfs_fill_folio',
      '\t\tmutex_unlock(&mount->write_lock);',
      '\t\tstandard_fast_note_error(sb,rc);\n\t\tmutex_unlock(&mount->write_lock);')
 edit(v,'static int rntfs_iterate(','static int rntfs_fill_folio','\treturn standard_fast_note_error(sb,rc);\n}',
      '\treturn rc;\n}')
 edit(v,'static int rntfs_buffered_fill_locked(','static int rntfs_buffered_read_folio',
      'if (rc==-EUCLEAN || (mnt->standard_normal_fast_requested&&(rc==-EIO||rc==-ESTALE))) {',
      'standard_fast_note_error(sb,rc);\n    if (rc==-EUCLEAN || (rc<0&&standard_fast_error(mnt))) {')
 edit(v,'static ssize_t rntfs_read_iter(','static ssize_t rntfs_splice_read',
      'if (READ_ONCE(mnt->write_failed)||READ_ONCE(mnt->redo_closing))return -EIO;',
      'if (READ_ONCE(mnt->write_failed)||READ_ONCE(mnt->redo_closing)||standard_fast_error(mnt))return -EIO;')
 # Exact FFI implementation lives alongside old reader, not substituted for ordinary reader.
 p=out/r;p.write_text(p.read_text()+'\n'+(H/'fast_ffi.rs').read_text());shutil.copyfile(H/'fast_binding.h',out/'fast_binding.h')
 candidate={x.name:hashlib.sha256(x.read_bytes()).hexdigest()for x in sorted(out.iterdir())}
 changed={n for n in candidate if n not in expected or candidate[n]!=expected[n]};assert changed=={v,k,s,q,pool,r,'fast_binding.h'},changed
 return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
 a=argparse.ArgumentParser(description=__doc__);a.add_argument('--out',type=Path,required=True);print(json.dumps(stage(a.parse_args().out.absolute()),sort_keys=True,indent=2))
