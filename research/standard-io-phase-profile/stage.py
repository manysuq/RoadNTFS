#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate aggregate phase diagnostic for residual read and ordinary pwrite cost."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-read-window'
def stage(out):
    sp=importlib.util.spec_from_file_location('std_read_window_prof',P/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate']
    expected=json.loads((P/'staged-sources.json').read_text())['candidate']
    assert original==expected,'prior read-window source drift'
    def sub(n,a,b):
        p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    def section(n,start,end,edits):
        p=out/n;s=p.read_text();a=s.index(start);b=s.index(end,a+len(start));part=s[a:b]
        for x,y in edits:
            assert part.count(x)==1,(n,start,x[:100],part.count(x));part=part.replace(x,y)
        p.write_text(s[:a]+part+s[b:])
    v='vfs.c';k='guest_swap_kernel.h';s='standard_kernel.h';r='read_wave.h'
    sub(v,'module_param(standard_read_wave,bool,0400);',
        'module_param(standard_read_wave,bool,0400);\nstatic bool standard_io_phase_profile;\nmodule_param(standard_io_phase_profile,bool,0400);')
    sub(v,'struct rntfs_sb {','''struct rntfs_sb {
    /* Diagnostic only. Scalar read and wave counters under mount
     * write_lock, ordinary accepted writer counters under pinned
     * inode i_rwsem, no production authority or coverage. */
    struct {
        u64 scalar_calls,scalar_bytes,scalar_lock_ns,scalar_total_ns,scalar_zero_ns;
        u64 scalar_map_ns,scalar_cached_ns,scalar_bulk_calls,scalar_bulk_bytes,scalar_bulk_ns;
        u64 scalar_bulk_fallback,scalar_fallback_ns,scalar_copy_ns;
        struct task_struct *scalar_owner;
        u64 wave_calls,wave_pages,wave_lock_ns,wave_hold_ns,wave_map_ns,wave_build_ns;
        u64 wave_submit_wait_ns,wave_check_mark_ns,wave_cleanup_ns;
        u64 write_calls,write_requested_bytes,write_done_bytes,write_lock_ns,write_admit_ns;
        u64 write_typed_map_ns,write_gate_ns,write_generic_ns;
        u64 begin_calls,begin_ns,grab_ns,wb_wait_ns,end_calls,end_ns,dirty_ns;
    } io_phase;''')
    section(v,'int rntfs_read_disk_bulk(void *ctx, u64 off, u8 *dst, size_t count)\n{','/* Kick the block-buffer cache',[
      ('\tstruct super_block *sb = ctx;\n\tu64 end;',
       '''\tstruct super_block *sb = ctx;
    struct rntfs_sb *mnt=sb->s_fs_info;
    bool diag=standard_io_phase_profile&&mnt&&READ_ONCE(mnt->io_phase.scalar_owner)==current;
    u64 tick=0;
    int rc;
\tu64 end;'''),
      ('\t\treturn rntfs_read_disk(ctx, off, dst, count);\n\treturn standard_fast_note_io_error(sb,bdev_rw_virt(sb->s_bdev, off >> 9, dst, count, REQ_OP_READ));',
       '''    {
        if(diag)tick=ktime_get_ns();
        rc=rntfs_read_disk(ctx,off,dst,count);
        if(diag){mnt->io_phase.scalar_bulk_fallback++;mnt->io_phase.scalar_fallback_ns+=ktime_get_ns()-tick;}
        return rc;
    }
    if(diag)tick=ktime_get_ns();
    rc=standard_fast_note_io_error(sb,bdev_rw_virt(sb->s_bdev,off>>9,dst,count,REQ_OP_READ));
    if(diag){mnt->io_phase.scalar_bulk_calls++;mnt->io_phase.scalar_bulk_bytes+=count;
        mnt->io_phase.scalar_bulk_ns+=ktime_get_ns()-tick;}
    return rc;''')])
    section(v,'static int rntfs_buffered_fill_locked(struct folio *folio,size_t preserve)\n{','static int rntfs_buffered_read_folio',[
      ('    int rc=0;\n    void *addr;',
       '''    int rc=0;
    void *addr;
    bool diag=standard_io_phase_profile&&mnt->standard_normal_fast_requested&&mnt->profile&&
        inode->i_ino==mnt->profile->id[0]&&!preserve;
    u64 start=0,tick=0;'''),
      ('    mutex_lock(&mnt->write_lock);\n    if(standard_fast_error(mnt))',
       '''    if(diag)start=ktime_get_ns();
    mutex_lock(&mnt->write_lock);
    if(diag){tick=ktime_get_ns();mnt->io_phase.scalar_calls++;mnt->io_phase.scalar_bytes+=n;
        mnt->io_phase.scalar_lock_ns+=tick-start;}
    if(standard_fast_error(mnt))'''),
      ('    memset(mnt->redo_scratch,0,RNTFS_SCRATCH);\n    if (n)',
       '''    if(diag)tick=ktime_get_ns();
    memset(mnt->redo_scratch,0,RNTFS_SCRATCH);
    if(diag)mnt->io_phase.scalar_zero_ns+=ktime_get_ns()-tick;
    if (n)'''),
      ('            if(inode->i_ino==mnt->profile->id[0] && typed_map(inode,mnt->typed_epoch)){rc=-EUCLEAN;goto out;}',
       '''            if(diag)tick=ktime_get_ns();
            if(inode->i_ino==mnt->profile->id[0] && typed_map(inode,mnt->typed_epoch)){rc=-EUCLEAN;goto out;}
            if(diag)mnt->io_phase.scalar_map_ns+=ktime_get_ns()-tick;'''),
      ('            rc=rntfs_cached_read(sb,mnt->parser,data->parser,data->resident,pos,mnt->redo_scratch,n);',
       '''            if(diag){tick=ktime_get_ns();WRITE_ONCE(mnt->io_phase.scalar_owner,current);}
            rc=rntfs_cached_read(sb,mnt->parser,data->parser,data->resident,pos,mnt->redo_scratch,n);
            if(diag){WRITE_ONCE(mnt->io_phase.scalar_owner,NULL);mnt->io_phase.scalar_cached_ns+=ktime_get_ns()-tick;}'''),
      ('    addr=kmap_local_folio(folio,0);','    if(diag)tick=ktime_get_ns();\n    addr=kmap_local_folio(folio,0);'),
      ('    folio_mark_uptodate(folio);\n    rc=0;',
       '    folio_mark_uptodate(folio);\n    if(diag)mnt->io_phase.scalar_copy_ns+=ktime_get_ns()-tick;\n    rc=0;'),
      ('    mutex_unlock(&mnt->write_lock);\n    return rc;',
       '    if(diag)mnt->io_phase.scalar_total_ns+=ktime_get_ns()-start;\n    mutex_unlock(&mnt->write_lock);\n    return rc;')])
    section(k,'static ssize_t typed_buffered_write_iter(struct kiocb *iocb,struct iov_iter *from)\n{','struct future_proof',[
      ('    ssize_t rc=-EOPNOTSUPP;',
       '''    ssize_t rc=-EOPNOTSUPP;
    bool diag=standard_io_phase_profile&&mnt->standard_normal_fast_requested;
    u64 start=0,held=0,tick=0;'''),
      ('    inode_lock(inode);mutex_lock(&mnt->write_lock);',
       '''    if(diag)start=ktime_get_ns();
    inode_lock(inode);mutex_lock(&mnt->write_lock);
    if(diag){held=ktime_get_ns();mnt->io_phase.write_calls++;mnt->io_phase.write_requested_bytes+=count;
        mnt->io_phase.write_lock_ns+=held-start;}'''),
      ('    rc=typed_map(inode,mnt->typed_epoch);if(rc)goto refuse;',
       '''    if(diag)tick=ktime_get_ns();
    rc=typed_map(inode,mnt->typed_epoch);
    if(diag)mnt->io_phase.write_typed_map_ns+=ktime_get_ns()-tick;
    if(rc)goto refuse;'''),
      ('    if(mnt->standard_normal_fast_requested){rc=standard_fast_write_admission(inode);if(rc)goto refuse;}',
       '''    if(mnt->standard_normal_fast_requested){
        if(diag)tick=ktime_get_ns();
        rc=standard_fast_write_admission(inode);
        if(diag)mnt->io_phase.write_gate_ns+=ktime_get_ns()-tick;
        if(rc)goto refuse;
    }'''),
      ('    WRITE_ONCE(data->write_verified,true);\n    mutex_unlock(&mnt->write_lock);',
       '    WRITE_ONCE(data->write_verified,true);\n    if(diag)mnt->io_phase.write_admit_ns+=ktime_get_ns()-held;\n    mutex_unlock(&mnt->write_lock);'),
      ('    rc=generic_perform_write(iocb,from);\n    if(rc>0)',
       '''    if(diag)tick=ktime_get_ns();
    rc=generic_perform_write(iocb,from);
    if(diag){mnt->io_phase.write_generic_ns+=ktime_get_ns()-tick;
        if(rc>0)mnt->io_phase.write_done_bytes+=rc;}
    if(rc>0)''')])
    section(v,'static int rntfs_buffered_write_begin(const struct kiocb *iocb,struct address_space *mapping,','static int rntfs_buffered_write_end',[
      ('    int rc=0;',
       '    int rc=0;\n    bool diag=standard_io_phase_profile&&mnt->standard_normal_fast_requested;\n    u64 start=0,tick=0;'),
      ('    nofs=memalloc_nofs_save();\n    folio=filemap_grab_folio(mapping,pos>>PAGE_SHIFT);\n    memalloc_nofs_restore(nofs);',
       '''    if(diag){start=ktime_get_ns();mnt->io_phase.begin_calls++;}
    nofs=memalloc_nofs_save();
    folio=filemap_grab_folio(mapping,pos>>PAGE_SHIFT);
    memalloc_nofs_restore(nofs);
    if(diag)mnt->io_phase.grab_ns+=ktime_get_ns()-start;'''),
      ('    folio_wait_writeback(folio);',
       '    if(diag)tick=ktime_get_ns();\n    folio_wait_writeback(folio);\n    if(diag)mnt->io_phase.wb_wait_ns+=ktime_get_ns()-tick;'),
      ('    *foliop=folio;return 0;',
       '    *foliop=folio;\n    if(diag)mnt->io_phase.begin_ns+=ktime_get_ns()-start;\n    return 0;')])
    section(v,'static int rntfs_buffered_write_end(const struct kiocb *iocb,struct address_space *mapping,','static void rntfs_buffered_release_batch',[
      ('    int rc=copied;',
       '    int rc=copied;\n    bool diag=standard_io_phase_profile&&mnt->standard_normal_fast_requested;\n    u64 start=diag?ktime_get_ns():0,tick=0;\n    if(diag)mnt->io_phase.end_calls++;'),
      ('        folio_mark_dirty(folio);',
       '        if(diag)tick=ktime_get_ns();\n        folio_mark_dirty(folio);\n        if(diag)mnt->io_phase.dirty_ns+=ktime_get_ns()-tick;'),
      ('    folio_unlock(folio);folio_put(folio);return rc;',
       '    folio_unlock(folio);folio_put(folio);\n    if(diag)mnt->io_phase.end_ns+=ktime_get_ns()-start;\n    return rc;')])
    section(r,'static noinline int srw_read_locked','static void srw_readahead',[
      ('    bool sent=false;',
       '    bool sent=false,diag=standard_io_phase_profile;\n    u64 tick=0;'),
      ('    rc=srw_plan_locked(inode,w);if(rc)goto out;',
       '''    if(diag)tick=ktime_get_ns();
    rc=srw_plan_locked(inode,w);
    if(diag){mnt->io_phase.wave_map_ns+=ktime_get_ns()-tick;tick=ktime_get_ns();}
    if(rc)goto out;'''),
      ('    if(rr<0||!prepared||at!=w->count){rc=-EUCLEAN;goto out;}',
       '    if(diag)mnt->io_phase.wave_build_ns+=ktime_get_ns()-tick;\n    if(rr<0||!prepared||at!=w->count){rc=-EUCLEAN;goto out;}'),
      ('    sent=true;',
       '    sent=true;\n    if(diag){mnt->io_phase.wave_calls++;mnt->io_phase.wave_pages+=w->count;tick=ktime_get_ns();}'),
      ('    mnt->srw_drained++;',
       '    mnt->srw_drained++;\n    if(diag){mnt->io_phase.wave_submit_wait_ns+=ktime_get_ns()-tick;tick=ktime_get_ns();}'),
      ('out:\n    while(prepared)',
       '    if(diag&&sent)mnt->io_phase.wave_check_mark_ns+=ktime_get_ns()-tick;\nout:\n    if(diag)tick=ktime_get_ns();\n    while(prepared)'),
      ('    if(WARN_ON_ONCE(*fallback&&sent))',
       '    if(diag)mnt->io_phase.wave_cleanup_ns+=ktime_get_ns()-tick;\n    if(WARN_ON_ONCE(*fallback&&sent))'),
      ('    bool fallback;size_t i;int rc;\n    mutex_lock(&mnt->write_lock);\n    rc=srw_read_locked(inode,w,&fallback);\n    mutex_unlock(&mnt->write_lock);',
       '''    bool fallback,diag=standard_io_phase_profile;size_t i;int rc;
    u64 tick=diag?ktime_get_ns():0,held=0;
    mutex_lock(&mnt->write_lock);
    if(diag){held=ktime_get_ns();mnt->io_phase.wave_lock_ns+=held-tick;}
    rc=srw_read_locked(inode,w,&fallback);
    if(diag)mnt->io_phase.wave_hold_ns+=ktime_get_ns()-held;
    mutex_unlock(&mnt->write_lock);''')])
    sub(s,'    if((standard_read_window_pages!=32',
        '    if(standard_io_phase_profile&&(!mnt->standard_normal_fast_requested||!standard_normal_contract_fast))return -EINVAL;\n    if((standard_read_window_pages!=32')
    sub(s,'    if(standard_read_wave)pr_info("STANDARD_READ_WINDOW',
        '''    if(standard_io_phase_profile){
        pr_info("STANDARD_IO_SCALAR calls=%llu bytes=%llu lock_ns=%llu total_ns=%llu zero_ns=%llu map_ns=%llu cached_ns=%llu bulk_calls=%llu bulk_bytes=%llu bulk_ns=%llu bulk_fallback=%llu fallback_ns=%llu copy_ns=%llu active=%u\\n",
            mnt->io_phase.scalar_calls,mnt->io_phase.scalar_bytes,mnt->io_phase.scalar_lock_ns,mnt->io_phase.scalar_total_ns,mnt->io_phase.scalar_zero_ns,
            mnt->io_phase.scalar_map_ns,mnt->io_phase.scalar_cached_ns,mnt->io_phase.scalar_bulk_calls,mnt->io_phase.scalar_bulk_bytes,mnt->io_phase.scalar_bulk_ns,
            mnt->io_phase.scalar_bulk_fallback,mnt->io_phase.scalar_fallback_ns,mnt->io_phase.scalar_copy_ns,mnt->io_phase.scalar_owner!=NULL);
        pr_info("STANDARD_IO_READ_WAVE calls=%llu pages=%llu lock_ns=%llu hold_ns=%llu map_ns=%llu build_ns=%llu submit_wait_ns=%llu check_mark_ns=%llu cleanup_ns=%llu\\n",
            mnt->io_phase.wave_calls,mnt->io_phase.wave_pages,mnt->io_phase.wave_lock_ns,mnt->io_phase.wave_hold_ns,mnt->io_phase.wave_map_ns,
            mnt->io_phase.wave_build_ns,mnt->io_phase.wave_submit_wait_ns,mnt->io_phase.wave_check_mark_ns,mnt->io_phase.wave_cleanup_ns);
        pr_info("STANDARD_IO_WRITE calls=%llu requested_bytes=%llu done_bytes=%llu lock_ns=%llu admit_ns=%llu typed_map_ns=%llu gate_ns=%llu generic_ns=%llu begin_calls=%llu begin_ns=%llu grab_ns=%llu wb_wait_ns=%llu end_calls=%llu end_ns=%llu dirty_ns=%llu\\n",
            mnt->io_phase.write_calls,mnt->io_phase.write_requested_bytes,mnt->io_phase.write_done_bytes,mnt->io_phase.write_lock_ns,mnt->io_phase.write_admit_ns,
            mnt->io_phase.write_typed_map_ns,mnt->io_phase.write_gate_ns,mnt->io_phase.write_generic_ns,mnt->io_phase.begin_calls,mnt->io_phase.begin_ns,
            mnt->io_phase.grab_ns,mnt->io_phase.wb_wait_ns,mnt->io_phase.end_calls,mnt->io_phase.end_ns,mnt->io_phase.dirty_ns);
    }
    if(standard_read_wave)pr_info("STANDARD_READ_WINDOW''')
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]}
    assert changed=={v,k,s,r},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
