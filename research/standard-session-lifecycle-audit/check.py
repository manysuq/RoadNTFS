#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Source-only audit anchors for the exact staged shadow's Rust/C lifecycle.

Not a whole-program reachability proof or kernel runtime result.
"""
import argparse,hashlib,json,re
from pathlib import Path
BASE=Path(__file__).resolve().parent
LEX=re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"')
def scrub(s):
    return LEX.sub(lambda m: ''.join('\n' if c=='\n' else ' ' for c in m.group()),s)
class Sources:
    def __init__(self,path):
        self.files={p.name:p.read_text() for p in path.iterdir()}
        self.clean={k:scrub(v) for k,v in self.files.items()}
    def body(self,name,marker):
        s=self.files[name]
        # Markers are exact definition prefixes, not declarations.
        matches=[]
        for m in re.finditer(re.escape(marker),s):
            i=m.start()
            brace=s.find('{',i);semi=s.find(';',i)
            if brace>=0 and (name.endswith('.rs') or semi<0 or brace<semi):matches.append(i)
        assert len(matches)==1,(name,marker,matches)
        i=matches[0];j=s.index('{',i);q=scrub(s[j:]);n=1
        for k in range(1,len(q)):
            if q[k]=='{':n+=1
            if q[k]=='}':n-=1
            if n==0:
                return s[j+1:j+k],s[:j+1].count('\n')+1
        raise AssertionError((name,marker,'unclosed'))
    def check(self,label,name,marker,ordered=(),contains=(),absent=(),starts=None):
        s,line=self.body(name,marker)
        if starts is not None:assert s.lstrip().startswith(starts),(label,starts)
        i=0
        for a in ordered:
            j=s.find(a,i);assert j>=0,(label,a)
            i=j+len(a)
        for a in contains:assert a in s,(label,a)
        for a in absent:assert a not in s,(label,a)
        print(f'PASS {label}: {name}:{line}')
        return s

def run(path):
    expected=json.loads((BASE.parent/'standard-session-shadow'/'staged-sources.json').read_text())['candidate']
    actual={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in path.iterdir()}
    assert actual==expected,'staged source drift'
    print(f'PASS exact pinned shadow staged source manifest: {len(actual)} files')
    S=Sources(path);v='vfs.c';k='guest_swap_kernel.h';r='parser.rs';n='guest_swap_rust.rs';s='standard_kernel.h';p='pool_map.h';h='session_kernel.h'
    S.check('explicit synthetic Standard/shadow flags, strict and fast rejected',v,'static int rntfs_parse_param(',
       contains=('standard_strict_terminal_session','standard_normal_contract_fast','return -EOPNOTSUPP;',
                 'standard_normal_contract_shadow_no_raw_writers','opt->experimental_overwrite=true;'),
       absent=('experimental_journal=true','experimental_redo=true'))
    S.check('normal mount creates parser before complete native checks and setup',v,'static int rntfs_fill_super(',
       ordered=('rntfs_open(sb, state,','mount->parser = state;','en_native_bind(sb,&root_info)',
                'rntfs_setup_journal(sb, mount','standard_mount(sb)','standard_setup(sb)','d_make_root(root)'),
       absent=('rc = rntfs_open_recovery',))
    S.check('no journal or redo in qualified synthetic mount',s,'static int standard_mount(',
       ordered=('mnt->journal||mnt->redo||mnt->redo_async','standard_home(sb,sw)',
                'rntfs_native_origin_derive','rntfs_typed_clean_volume','standard_empty_log(sb,w)',
                'standard_controls(sb,sw,true)','origin_audit(sb,w)','mnt->census_valid!=1',
                'standard_session_allocate(sb)'))
    S.check('nonjournal setup refuses recovery marker rather than attaching',v,'static int rntfs_setup_journal(',
       ordered=('if (!opt->experimental_journal)', 'rntfs_journal_reserved', 'goto out;',
                'rntfs_journal_attach'))
    S.check('new inode binds exact parser allocation/epoch and frees failed init',v,'static int rntfs_init_file(',
       ordered=('rntfs_lab_file_state_size() : rntfs_file_state_size()','data->parser = kvzalloc(size, GFP_NOFS)',
                'rntfs_cache_file_checked_record','rntfs_cache_file(sb,','data->parser_bytes=size;',
                'data->typed_epoch=mount->typed_epoch;','inode->i_private = data;'))
    S.check('existing inode sequence checks; no writable large-folio mapping',v,'static struct inode *rntfs_iget(',
       ordered=('iget_locked(sb, number)','inode->i_generation != info->sequence','return inode;',
                'inode->i_generation = info->sequence','rntfs_init_file(inode, info, checked_record)',
                'sb_rdonly(sb) && !((struct rntfs_file_data *)inode->i_private)->resident',
                'mapping_set_folio_order_range'))
    S.check('Rust cache construction owns supplied bounded allocation',r,'pub unsafe extern "C" fn rntfs_cache_file(',
       ordered=('capacity_for_bytes(file_state_len)','slice::from_raw_parts_mut(', 'FileMapping::new_with_storage',
                'capacity,','file_state.cast::<CachedFile>().write(h)'))
    S.check('Rust cached resolver borrows raw header; C allocation length is a prerequisite',r,"unsafe fn cached_mapping<'a>(",
       ordered=('align_of::<CachedFile>()','h.count > h.capacity','slice::from_raw_parts(',
                'h.count,','Ok(FileMapping'),absent=('file_state_len',))
    S.check('Rust per-page cached allocator has no live disk IO or caller length',r,'pub unsafe extern "C" fn rntfs_lab_cached_alloc_piece(',
       ordered=('cached_mapping(file)','f.size!=logical||f.initialized!=logical','f.runs.from_offset(off)',
                'r.disk==SPARSE','p.checked_add(span)','*phys=p;*remaining=n;'),
       absent=('rntfs_read_disk','file_state_len','f.listed'))
    S.check('Rust ordinary native audit rejects lists/reparse points in writer records',r,"fn data_attr_observe<'a>(",
       contains=('a.kind == ATTR_LIST || a.kind == REPARSE_POINT','return Err(EOPNOTSUPP)'))
    S.check('reader-only list can enter cached reader creation',r,'fn new_with_storage(',
       ordered=('v.record(ctx, number, scratch)','attr_list(record)?','Self::from_list(',
                'Self::from_record_with_storage'))
    S.check('cached run lookup is binary search, not full fresh native record',r,'fn from_offset(',
       contains=('partition_point','r.logical.saturating_add(r.bytes)'))
    S.check('native origin constructed from fixed MFT roots and exact bounded basis',n,'pub unsafe extern "C" fn rntfs_native_origin_derive(',
       ordered=('u16_at(temp,16)?!=seqs[i]','data_attr_observe','a.nonresident(v.geometry,false)',
                'o.logical[i]=size','o.spans[i][j]','o.basis(v)?'))
    S.check('full Rust audit protects target/reserve/control/bitmap/MFT and all used records',n,'fn typed_audit(',
       ordered=('let [mb_disk,mb_len,vb_disk,vb_len]','for i in 0..3','bound.stream(i)?',
                'let protected=all.get(..count)','for q in &protected[..i]','for cluster in p.disk',
                'for n in 0..v.records','a.kind==ATTR_LIST','found[..count].iter().all'))
    S.check('live Rust exact census invalidates first and checks full context/current bytes',n,'pub unsafe extern "C" fn rntfs_typed_audit(',
       ordered=('let was_valid=unsafe{*valid}==1;','unsafe{*valid=0;}','census_snapshot(','*valid=cached as u8;'))
    S.check('live exact cache hit requires full live MFT and both current bitmap bytes',n,'fn census_snapshot(',
       ordered=('current_context==saved_context&&compare_mft_schedule','census_bitmaps','key==saved_key&&mb==&saved_mb',
                'capture_mft','typed_audit','saved.copy_from_slice(current)'))
    S.check('C Standard rejects replacement census rather than resurrecting authority',k,'static int origin_audit(',
       ordered=('rntfs_typed_audit(','stats[4]!=1','mnt->census_valid=0;rc=-EUCLEAN;'))
    S.check('target typed mapping binds inode, sequence, parser byte size and epoch',k,'static int typed_map(',
       ordered=('lockdep_assert_held(&mnt->write_lock)','inode->i_ino!=SWAP_TARGET||inode->i_generation!=SWAP_TARGET_SEQ',
                'data->parser_bytes!=(joint_s_layout?rntfs_lab_file_state_size():rntfs_file_state_size())',
                'data->typed_epoch!=epoch||mnt->typed_epoch!=epoch','rntfs_lab_cached_alloc_piece','phys==rphys('))
    S.check('VFS write and WB dispatch only to Standard typed routes',v,'static ssize_t rntfs_write_iter(',
       starts='return typed_buffered_write_iter(iocb,from);')
    S.check('write admission pins target inode, releases mount lock before dirty folio waits',k,'static ssize_t typed_buffered_write_iter(',
       ordered=('inode_lock(inode);mutex_lock(&mnt->write_lock);','typed_map(inode,mnt->typed_epoch)',
                'mnt->typed_pin=igrab(inode);','WRITE_ONCE(data->write_verified,true);',
                'mutex_unlock(&mnt->write_lock);','generic_perform_write(iocb,from)',
                'inode_unlock(inode);','generic_write_sync(iocb,rc)'))
    S.check('no writable mmap or splice path',v,'static int rntfs_mmap_prepare(',
       ordered=('if (true)','return -EOPNOTSUPP;','generic_file_readonly_mmap_prepare'))
    S.check('file operations lack splice_write/fallocate/ioctl/direct_write',v,'static const struct file_operations rntfs_file_fops =',
       contains=('.write_iter = rntfs_write_iter','.fsync = rntfs_fsync'),
       absent=('.splice_write','.fallocate','.unlocked_ioctl','.direct_IO'))
    for name in ('rntfs_create_entry','rntfs_namespace_edit','rntfs_hardlink_edit'):
        S.check('namespace mutation requires absent journal '+name,v,'static int '+name+'(',
           ordered=('!mnt->journal','return -EOPNOTSUPP;'))
    S.check('setattr/resize/time mutation requires absent journal',v,'static int rntfs_file_setattr(',
       ordered=('if(!mnt->journal||sb_rdonly(sb))return -EOPNOTSUPP;','rntfs_resize_locked','rntfs_set_times_locked'))
    S.check('write_begin waits for borrowed source WB while folio locked',v,'static int rntfs_buffered_write_begin(',
       ordered=('READ_ONCE(data->write_verified)','filemap_grab_folio','folio_wait_writeback(folio)',
                'READ_ONCE(mnt->write_failed)','*foliop=folio;'))
    S.check('Standard freezes native SI; generic pagecache dirtying remains volatile',v,'static int rntfs_buffered_write_end(',
       ordered=('if(false){ /* Standard intentionally freezes SI. */','folio_mark_dirty(folio)','folio_unlock(folio);folio_put(folio);'))
    S.check('read/refill cannot mutate borrowed writeback folio',v,'static int rntfs_buffered_fill_locked(',
       ordered=('if(borrow_folios&&folio_test_writeback(folio))return -EUCLEAN;',
                'mutex_lock(&mnt->write_lock)','typed_map(inode,mnt->typed_epoch)','rntfs_cached_read','memcpy(addr+preserve'))
    S.check('writepages retains parser identity and folio WB ref under shared batch lock',v,'static int rntfs_buffered_writepages(',
       ordered=('mutex_lock(&mnt->buffered_wb_lock)','writeback_iter(mapping,wbc,folio,&error)',
                '.file_state=data->parser,.owner=inode->i_ino','folio_get(folio);b->folios[b->count++]=folio;',
                'folio_start_writeback(folio);folio_unlock(folio);','mutex_unlock(&mnt->buffered_wb_lock)'))
    S.check('WB commit dispatch no legacy redo even after typed_ready clears',v,'static int rntfs_buffered_commit(',
       starts='return typed_buffered_commit(mapping,b);')
    S.check('typed commit checks owner, captured parser, folio WB, clean and exact current batch',k,'static int typed_buffered_commit(',
       ordered=('lockdep_assert_held(&mnt->buffered_wb_lock)','mutex_lock(&mnt->write_lock)',
                'mnt->write_failed||mnt->redo_closing','mnt->typed_pin!=inode','m->file_state!=d->parser',
                'f->mapping!=mapping','!folio_test_writeback(f)','folio_test_dirty(f)','standard_publish_locked(inode,b)',
                'if(rc)rntfs_buffered_error_locked(mnt,mapping,rc);','mutex_unlock(&mnt->write_lock);rntfs_buffered_release_batch(b);'),
       absent=('typed_publish_locked(',))
    S.check('old/live audit still dominates every shadow submit',s,'static int standard_publish_locked(',
       ordered=('standard_session_predict','standard_home(sb,sw)','standard_controls(sb,sw,false)',
                'origin_audit(sb,w)','rntfs_lab_cached_alloc_piece','standard_session_after_oracle',
                'mnt->standard_admitted=batch;','wf_data(sb,mnt->range_side,batch)',
                'standard_session_io_done','standard_session_fence_start','fence(sb)',
                'standard_session_fence_done','standard_session_publish'))
    S.check('expected complete shadow page map uses two independent range resolvers',h,'static int standard_session_build_map(',
       ordered=('mnt->typed_pin!=inode','rphys(mnt,mnt->range_side,i)','rntfs_lab_cached_alloc_piece',
                'rnsg_map_validate','rnsg_qualify'))
    S.check('lower sink pins coherent buffers, copies borrowed source, drains all BIOs',p,'static int wf_data(',
       ordered=('mnt->standard_admitted!=batch','standard_session_sink_check','p!=batch->plan[i]',
                'sort(w->order','sb_getblk','bio_init_inline','lock_buffer(bh)',
                'kmap_local_folio(batch->folios[i],0)','submit_bio(w->span[i].bio)',
                'wait_for_completion(&sp->complete)','set_buffer_write_io_error(bh)',
                'unlock_buffer(w->bh','bio_uninit','brelse('),
       absent=('mark_buffer_dirty(',))
    S.check('borrowed source WB refs end only after commit outcome',v,'static void rntfs_buffered_release_batch(',
       ordered=('folio_end_writeback(b->folios[i]);folio_put(b->folios[i]);','b->count=0;b->nr=0;'))
    S.check('checked application fsync waits range and observes mount failure',v,'static int rntfs_fsync(',
       ordered=('if (mnt->redo_buffered)','inode_lock(inode)','file_write_and_wait_range(file,start,end)',
                'mutex_lock(&mnt->write_lock)','mnt->write_failed || mnt->redo_closing',
                'inode_unlock(inode);','return rc;'))
    S.check('writeback failure invalidates shadow and records mapping+super errseq',v,'static void rntfs_buffered_error_locked(',
       ordered=('rntfs_latch_write_failed_locked(mnt)','mapping_set_error(mapping,rc)','errseq_set('))
    # vfs/guest declarations precede definitions: body search by exact marker
    # above may be ambiguous when a forward declaration shares its prefix.
    S.check('mount failure latch revokes prospective gate before failed bit',v,'static void rntfs_latch_write_failed_locked(struct rntfs_sb *mnt)',
       ordered=('standard_session_latch(mnt)','WRITE_ONCE(mnt->write_failed, true)'))
    S.check('shutdown syncs, then revokes gate, closes admission, drops pin',s,'static void standard_shutdown(',
       ordered=('sync_filesystem(sb)','mutex_lock(&mnt->write_lock)','standard_session_shutdown(mnt)',
                'WRITE_ONCE(mnt->redo_closing,true)','mnt->typed_pin=NULL;mnt->typed_ready=false;',
                'mutex_unlock(&mnt->write_lock)','iput(pin)'))
    S.check('freeze rejects live typed writer',v,'static int rntfs_redo_freeze(',
       contains=('mnt->redo_async||mnt->typed_ready','-EOPNOTSUPP'))
    S.check('reconfigure rejects',v,'static int rntfs_reconfigure(',starts='return -EOPNOTSUPP;')
    S.check('inode eviction final pagecache teardown before parser free',v,'static void rntfs_evict_inode(',
       ordered=('truncate_inode_pages_final','clear_inode','rntfs_free_file(inode->i_private)','inode->i_private = NULL'))
    for name in ('rntfs_write_block','rntfs_write_disk_raw','rntfs_write_disk_batch',
                 'rntfs_write_redo_record','rntfs_write_redo_spans','rntfs_write_redo_marker_fua'):
        S.check('alternate lower sink denied '+name,v,('static int ' if name in ('rntfs_write_block','rntfs_write_disk_batch') else 'int ')+name+'(',
           starts='return -EROFS;')
    S.check('retained non-Standard mutator changes parser IN PLACE without pointer change (unreachable in typed Standard dispatcher)',
       k,'static int typed_publish_locked(',ordered=('memcpy(data->parser,future,mapsz);',
                                                     'data->typed_epoch=++mnt->typed_epoch;'))
    writes=[m for m in re.finditer(r'WRITE_ONCE\(\s*\w+->write_failed\s*,\s*true\s*\)|\b\w+->write_failed\s*=\s*true',S.clean[v])]
    lines=[S.clean[v][:m.start()].count('\n')+1 for m in writes]
    assert len(lines)>1
    print('OBSERVED direct write_failed setters in retained vfs.c (not proven all reachable): '+','.join(map(str,lines)))
    print('PASS source-only lifecycle anchors; no kernel build/runtime or fast-path proof')

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('stage',type=Path);run(a.parse_args().stage)
