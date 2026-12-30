#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Independent source anchors and reverse projection, not a whole-program proof."""
import argparse,hashlib,json
from pathlib import Path
H=Path(__file__).resolve().parent
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def sequence(s,*terms):
    pos=[s.index(t) for t in terms]
    assert pos==sorted(pos) and len(pos)==len(set(pos)),terms
def region(s,a,b):
    start=s.index(a);return s[start:s.index(b,start+len(a))]
def audit(old,new,manifest):
    m=json.loads(manifest.read_text())
    expected=json.loads((H.parent/'standard-session-shadow'/'staged-sources.json').read_text())['candidate']
    assert m['base']==expected
    a={n:sha(old/n) for n in expected}
    b={n:sha(new/n) for n in m['candidate']}
    assert a==expected and b==m['candidate']
    changed={n for n in b if n not in a or a[n]!=b[n]}
    assert changed=={'fast_binding.h','guest_swap_kernel.h','parser.rs','pool_map.h','session_kernel.h','standard_kernel.h','vfs.c'}
    orig=(old/'standard_kernel.h').read_text();p=(new/'standard_kernel.h').read_text();live=p
    def reverse(x,y):
        nonlocal live
        assert live.count(x)==1,(x[:100],live.count(x));live=live.replace(x,y)
    reverse('mnt->standard_normal_shadow_requested||mnt->standard_normal_fast_requested','mnt->standard_normal_shadow_requested')
    reverse('/* Home/control and independent per-member proof dominate all submissions.\n     * Only the separate qualified NORMAL fast mode may omit the repeated census. */','/* The original independent live exact validator still dominates ALL submissions. */')
    reverse('''if(mnt->standard_normal_fast_requested){
        rc=standard_fast_census_decision(inode,prediction);
        if(rc<0)return standard_session_legacy_failure(mnt,prediction,rc);
        if(!rc){rc=origin_audit(sb,w);if(rc)return standard_session_legacy_failure(mnt,prediction,rc);}
    }else{
        rc=origin_audit(sb,w);if(rc)return mnt->standard_session_shadow?standard_session_legacy_failure(mnt,prediction,rc):rc;
    }''','rc=origin_audit(sb,w);if(rc)return mnt->standard_session_shadow?standard_session_legacy_failure(mnt,prediction,rc):rc;')
    reverse('standard_session_cached_piece(mnt,data,off,&live,&left)','rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,off,mnt->profile->logical[0],&live,&left)')
    reverse('if(rc||standard_fast_error(mnt))rntfs_latch_write_failed_locked(mnt);','if(rc)rntfs_latch_write_failed_locked(mnt);')
    assert orig==live,'shadow writer changed beyond explicit fast test'
    s=(new/'pool_map.h').read_text()
    assert s.replace(' if(standard_fast_error(mnt)){rc=-EIO;goto out;} /* before first cache byte change */\n','')==(old/'pool_map.h').read_text()
    assert (new/'parser.rs').read_text()==(old/'parser.rs').read_text()+'\n'+(H/'fast_ffi.rs').read_text()
    print('PASS 48 old files unchanged; legacy standard+sink reverse projection and Rust append-only byte exact')
    mount=region(p,'static int standard_mount(','static int standard_setup(')
    sequence(mount,'standard_home(sb,sw)','rntfs_native_origin_derive','rntfs_typed_clean_volume','standard_empty_log(sb,w)','standard_controls(sb,sw,true)','origin_audit(sb,w)','mnt->census_valid!=1','standard_session_allocate')
    pub=region(p,'static int standard_publish_locked(','static void standard_shutdown(')
    sequence(pub,'lockdep_assert_held','standard_session_predict','standard_home(sb,sw)','standard_controls(sb,sw,false)','standard_fast_census_decision','if(!rc){rc=origin_audit','for(i=0;i<batch->count;i++)','rphys(mnt,','standard_session_cached_piece','p!=live','standard_session_after_oracle','mnt->standard_admitted=batch','wf_data(sb,mnt->range_side,batch)','mnt->standard_admitted=NULL','standard_session_io_done','standard_session_fence_start','rc=fence(sb)','standard_session_fence_done','standard_session_publish')
    sink=s[s.index('static int wf_data(struct'):];sequence(sink,'mnt->standard_admitted!=batch','standard_session_sink_check','rphys(mnt,','w->order[i-1].physical==w->order[i].physical','bio_add_folio','lock_buffer(bh)','standard_fast_error(mnt)','clear_buffer_uptodate(bh)','submit_bio(w->span[i].bio)','wait_for_completion(&sp->complete)','if(sp->status)rc=blk_status_to_errno','brelse(w->bh[refs])')
    k=(new/'guest_swap_kernel.h').read_text()
    wi=region(k,'static ssize_t typed_buffered_write_iter(','struct future_proof')
    sequence(wi,'inode_lock(inode);mutex_lock(&mnt->write_lock)','standard_fast_error(mnt)','typed_map(inode,','mnt->typed_pin=igrab(inode)','standard_fast_write_admission(inode)','WRITE_ONCE(data->write_verified,true)','mutex_unlock(&mnt->write_lock)','generic_perform_write')
    wb=region(k,'static int typed_buffered_commit(','static void typed_shutdown')
    sequence(wb,'lockdep_assert_held(&mnt->buffered_wb_lock)','mutex_lock(&mnt->write_lock)','standard_fast_error(mnt)','typed_map(inode,','m->file_state!=d->parser','folio_test_writeback(f)','standard_publish_locked(inode,b)','mnt->buffered_epochs++','rntfs_buffered_error_locked','rntfs_buffered_release_batch')
    assert 'if(mnt->standard_normal_fast_requested){rntfs_latch_write_failed_locked(mnt);return -EROFS;}' in region(k,'static int typed_drain_locked(','static void typed_worker')
    assert 'if(mnt->standard_normal_fast_requested){rntfs_latch_write_failed_locked(mnt);return -EROFS;}' in region(k,'static int typed_publish_locked(','static int standard_publish_locked(struct inode *,')
    print('PASS full mount and first warm admission, exact per-member/sink plan, all completions, checked fence before ack and folio release, old typed mutators refuse')
    q=(new/'session_kernel.h').read_text()
    d=region(q,'static int standard_fast_census_decision(','static int standard_session_cached_piece(')
    sequence(d,'standard_fast_identity(inode,&id)','s->gate.phase==RNSG_NEW','s->fast_full_census++;return 0','s->initial_maps!=1','s->fast_full_census!=1','rnsg_fast_can_omit','s->fast_omitted_census++;return 1')
    bm=region(q,'static int standard_session_build_map(','static int standard_session_predict(')
    sequence(bm,'lockdep_assert_held','standard_fast_identity','for(i=0;i<s->pages;i++)','rphys(mnt','standard_session_cached_piece','p!=live','rnsg_map_validate','rnsg_qualify','rnsg_fast_certify')
    publish=region(q,'static int standard_session_publish(','static void standard_session_shutdown(')
    sequence(publish,'standard_fast_bound_now','atomic_cmpxchg','standard_session_latch','rnsg_publish')
    f=(new/'fast_binding.h').read_text()
    assert 'g->phase==RNSG_READY&&!rnsg_pending(g)&&g->published>0' in f
    assert 'c->incarnation==g->incarnation' in f and 'c->gate_generation==g->generation' in f
    assert 'c->valid=false' in f and 'rnsg_revoke(g)' in f
    v=(new/'vfs.c').read_text()
    for x in ('if(opt->standard_normal_fast_requested&&!standard_normal_contract_fast)return -EOPNOTSUPP;',
              'if(opt->standard_normal_shadow_requested&&opt->standard_normal_fast_requested)return -EINVAL;',
              'mnt->standard_normal_fast_requested!=opt->standard_normal_fast_requested',
              'if(!strcmp(p->key,"standard_strict_terminal_session")||\n       !strcmp(p->key,"standard_normal_contract_fast"))return -EOPNOTSUPP;',
              'static int rntfs_reconfigure(struct fs_context *fc)\n{\n    return -EOPNOTSUPP;',
              'atomic_xchg(&mnt->standard_fast_observed_error,1)',
              'if(mnt->standard_session_shadow)standard_session_latch(mnt);\n    WRITE_ONCE(mnt->write_failed, true);'):
        assert x in v,x
    lk=region(v,'static struct dentry *rntfs_lookup(','struct rntfs_emit_context')
    sequence(lk,'out:\n','standard_fast_note_error(sb,rc)','standard_fast_note_error(sb,PTR_ERR(inode))','mutex_unlock(&mount->write_lock)')
    di=region(v,'static int rntfs_iterate(','static int rntfs_fill_folio')
    sequence(di,'rntfs_index_iterate','standard_fast_note_error(sb,rc)','mutex_unlock(&mount->write_lock)')
    rf=region(v,'static int rntfs_buffered_fill_locked(','static int rntfs_buffered_read_folio')
    sequence(rf,'out:\n','standard_fast_note_error(sb,rc)','if (rc==-EUCLEAN || (rc<0&&standard_fast_error(mnt)))','mapping_set_error','mutex_unlock(&mnt->write_lock)')
    assert 'return standard_fast_note_io_error(sb,bdev_rw_virt(' in v
    print('PASS parser-level read integrity failures observed before existing serialized unlock; lower bulk read failures terminal')
    for signature in ('static int rntfs_write_block(struct super_block *sb, u64 off, size_t inner,',
                      'int rntfs_write_disk_raw(void *ctx, u64 off, const u8 *src, size_t len)',
                      'static int rntfs_write_disk_batch(void *ctx, u64 base, const u64 *plan,'):
        b=v.index('{',v.index(signature));assert v[b:].startswith('{\n    return -EROFS; /* Standard has exactly one admitted DATA sink. */')
    assert '''static ssize_t rntfs_write_iter(struct kiocb *iocb, struct iov_iter *from)
{
    return typed_buffered_write_iter(iocb,from);''' in v
    for func,end,guard,mutation in (
      ('static int rntfs_create_entry(','static int rntfs_create(', 'if (!mnt->journal || sb_rdonly(sb))','rntfs_create_prepare('),
      ('static int rntfs_namespace_edit(','static int rntfs_hardlink_edit(','if (!mnt->journal || sb_rdonly(sb)','rntfs_time100ns('),
      ('static int rntfs_hardlink_edit(','static int rntfs_link_entry(','if(!mnt->journal||sb_rdonly(sb)','rntfs_time100ns('),
      ('static int rntfs_file_setattr(','static int rntfs_buffered_fill_locked(','if(!mnt->journal||sb_rdonly(sb))','rntfs_resize_locked(')):
        sequence(region(v,func,end),guard,'return -EOPNOTSUPP;',mutation)
    assert 'sb->s_xattr = NULL; /* disable raw metadata readers */' in v
    assert 'if (!data || !sb_rdonly(sb) || mnt->experimental_overwrite)\n\t\treturn NULL;' in v
    parser=region(v,'static int rntfs_parse_param(','static void rntfs_free_context(')
    assert 'if(strcmp(p->key,"standard_data_only"))return -ENOPARAM;' in parser
    assert 'opt->experimental_overwrite=true;' in parser and 'opt->experimental_redo' not in parser and 'opt->experimental_journal' not in parser
    print('PASS old raw/alternate write sinks refuse; namespace/resize require absent journal; actual write_iter only typed fixed DATA; no journal mount parameter')
    ffi=(H/'fast_ffi.rs').read_text()
    sequence(ffi,'state_len!=size_of::<Volume>()','file_len!=map_bytes(LAB_NATIVE_RUNS)','(sp<fe&&fp<se)','let v=unsafe{&*state.cast','let h=unsafe{&*file.cast','h.capacity!=LAB_NATIVE_RUNS','slice::from_raw_parts','r.disk==SPARSE','p.checked_add(span)','*phys=p;*remaining=n')
    print('PASS explicit dual opt-in, exact session binding/owner/epoch, full independent map, checked prior publish, latched read errors, no strict/default admission; FFI bounds before dereference')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('old',type=Path);p.add_argument('new',type=Path);p.add_argument('manifest',type=Path);a=p.parse_args();audit(a.old,a.new,a.manifest)
