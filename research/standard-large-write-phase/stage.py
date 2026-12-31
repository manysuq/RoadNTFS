#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate conditional NORMAL large-folio WRITE phase diagnostic only."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-parallel-read'
def stage(out):
    sp=importlib.util.spec_from_file_location('std_parallel',P/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate'];expected=json.loads((P/'staged-sources.json').read_text())['candidate'];assert original==expected
    def sub(n,a,b):
        p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    f='vfs.c'
    sub(f,'module_param(standard_parallel_single_read,bool,0400);','module_param(standard_parallel_single_read,bool,0400);\nstatic bool standard_large_write_phase;\nmodule_param(standard_large_write_phase,bool,0400);')
    sub(f,'    atomic_t parallel_io_active,parallel_io_peak;',
         '''    atomic_t parallel_io_active,parallel_io_peak;
    /* Diagnostic counters: sole synchronous target writer holds i_rwsem
     * across admission/generic write including begin/end; print at drained
     * unmount. Not a sampled timing or authority change. */
    u64 lwp_admit,lwp_admit_fail,lwp_admit_ns,lwp_admit_fail_ns;
    u64 lwp_generic,lwp_generic_ns,lwp_accepted;
    u64 lwp_begin,lwp_begin_ns,lwp_begin_fail,lwp_grab,lwp_grab_ns,lwp_wait,lwp_wait_ns;
    u64 lwp_bfill,lwp_bfill_ns,lwp_marker,lwp_cached;
    u64 lwp_end,lwp_end_ns,lwp_end_fail,lwp_end_accepted;
    u64 lwp_full,lwp_full_ns,lwp_short,lwp_short_ns;
    u64 lwp_dirty,lwp_dirty_pages,lwp_bits_ns,lwp_mark_ns,lwp_release_ns;''')
    f='guest_swap_kernel.h'
    sub(f,'''    size_t count=iov_iter_count(from);
    ssize_t rc=-EOPNOTSUPP;
    if(!mnt->typed_ready''','''    size_t count=iov_iter_count(from);
    ssize_t rc=-EOPNOTSUPP;
    u64 phase;
    if(!mnt->typed_ready''')
    sub(f,'''    inode_lock(inode);rntfs_parallel_writer_enter(mnt,RP_ADMIT);mutex_lock(&mnt->write_lock);''',
         '''    phase=standard_large_write_phase?ktime_get_ns():0;
    inode_lock(inode);rntfs_parallel_writer_enter(mnt,RP_ADMIT);mutex_lock(&mnt->write_lock);''')
    sub(f,'''    mutex_unlock(&mnt->write_lock);rntfs_parallel_writer_exit(mnt);
    /* Generic VFS now owns all dirty accounting and throttling. Never
     * acquire, invalidate or wait for page folios under write_lock. */
    rc=generic_perform_write(iocb,from);''','''    mutex_unlock(&mnt->write_lock);rntfs_parallel_writer_exit(mnt);
    /* Generic VFS now owns all dirty accounting and throttling. Never
     * acquire, invalidate or wait for page folios under write_lock. */
    if(standard_large_write_phase){u64 now=ktime_get_ns();mnt->lwp_admit++;mnt->lwp_admit_ns+=now-phase;phase=now;}
    rc=generic_perform_write(iocb,from);
    if(standard_large_write_phase){mnt->lwp_generic++;mnt->lwp_generic_ns+=ktime_get_ns()-phase;if(rc>0)mnt->lwp_accepted+=rc;}''')
    sub(f,'''out:
    mutex_unlock(&mnt->write_lock);rntfs_parallel_writer_exit(mnt);inode_unlock(inode);return rc;
}

struct future_proof''','''out:
    mutex_unlock(&mnt->write_lock);rntfs_parallel_writer_exit(mnt);
    if(standard_large_write_phase){mnt->lwp_admit_fail++;mnt->lwp_admit_fail_ns+=ktime_get_ns()-phase;}
    inode_unlock(inode);return rc;
}

struct future_proof''')
    f='standard_kernel.h'
    sub(f,'''    if(standard_fixed_data_wide&&(!enp''','''    if(standard_large_write_phase&&(!mnt->standard_normal_fast_requested||!standard_normal_contract_fast||
       !standard_direct_folio||!standard_fixed_data_wide||standard_large_folio_pages!=16))return -EINVAL;
    if(standard_fixed_data_wide&&(!enp''')
    sub(f,'''    if(mnt->parallel_read_enabled)
        pr_info("STANDARD_PARALLEL_READ ''','''    if(standard_large_write_phase)
        pr_info("STANDARD_LARGE_WRITE_PHASE admit=%llu admit_fail=%llu admit_ns=%llu admit_fail_ns=%llu generic=%llu generic_ns=%llu accepted=%llu begin=%llu begin_ns=%llu begin_fail=%llu grab=%llu grab_ns=%llu wait=%llu wait_ns=%llu bfill=%llu bfill_ns=%llu marker=%llu cached=%llu end=%llu end_ns=%llu end_fail=%llu end_accepted=%llu full=%llu full_ns=%llu short=%llu short_ns=%llu dirty=%llu dirty_pages=%llu bits_ns=%llu mark_ns=%llu release_ns=%llu\\n",
            mnt->lwp_admit,mnt->lwp_admit_fail,mnt->lwp_admit_ns,mnt->lwp_admit_fail_ns,mnt->lwp_generic,mnt->lwp_generic_ns,mnt->lwp_accepted,
            mnt->lwp_begin,mnt->lwp_begin_ns,mnt->lwp_begin_fail,mnt->lwp_grab,mnt->lwp_grab_ns,mnt->lwp_wait,mnt->lwp_wait_ns,mnt->lwp_bfill,mnt->lwp_bfill_ns,mnt->lwp_marker,mnt->lwp_cached,
            mnt->lwp_end,mnt->lwp_end_ns,mnt->lwp_end_fail,mnt->lwp_end_accepted,mnt->lwp_full,mnt->lwp_full_ns,mnt->lwp_short,mnt->lwp_short_ns,mnt->lwp_dirty,mnt->lwp_dirty_pages,mnt->lwp_bits_ns,mnt->lwp_mark_ns,mnt->lwp_release_ns);
    if(mnt->parallel_read_enabled)
        pr_info("STANDARD_PARALLEL_READ ''')
    f='large_folio_rw.h'
    sub(f,'''static int slf_write_begin(const struct kiocb''','''static int slf_write_begin_impl(const struct kiocb''')
    sub(f,'''    unsigned nofs;
    int rc=0;
    if(!iocb''','''    unsigned nofs;
    u64 phase;
    int rc=0;
    if(!iocb''')
    sub(f,'''    nofs=memalloc_nofs_save();
    /* Same cache lookup/access flags;''','''    phase=standard_large_write_phase?ktime_get_ns():0;
    nofs=memalloc_nofs_save();
    /* Same cache lookup/access flags;''')
    sub(f,'''    memalloc_nofs_restore(nofs);
    if(IS_ERR(folio))''','''    memalloc_nofs_restore(nofs);
    if(standard_large_write_phase){mnt->lwp_grab++;mnt->lwp_grab_ns+=ktime_get_ns()-phase;}
    if(IS_ERR(folio))''')
    sub(f,'''    folio_wait_writeback(folio);
    if(READ_ONCE(mnt->write_failed)''','''    phase=standard_large_write_phase?ktime_get_ns():0;
    folio_wait_writeback(folio);
    if(standard_large_write_phase){mnt->lwp_wait++;mnt->lwp_wait_ns+=ktime_get_ns()-phase;}
    if(READ_ONCE(mnt->write_failed)''')
    sub(f,'''        if(!off&&n==folio_size(folio))*fsdata=(void *)&slf_full_marker;
        else {rc=slf_fill_locked(folio,0);if(rc)goto fail;}
    }
    mnt->slf_write_begins++;''','''        if(!off&&n==folio_size(folio)){*fsdata=(void *)&slf_full_marker;if(standard_large_write_phase)mnt->lwp_marker++;}
        else {phase=standard_large_write_phase?ktime_get_ns():0;rc=slf_fill_locked(folio,0);
            if(standard_large_write_phase){mnt->lwp_bfill++;mnt->lwp_bfill_ns+=ktime_get_ns()-phase;}if(rc)goto fail;}
    }else if(standard_large_write_phase)mnt->lwp_cached++;
    mnt->slf_write_begins++;''')
    sub(f,'''static int slf_write_end(const struct kiocb''','''static int slf_write_begin(const struct kiocb *iocb,struct address_space *mapping,
                           loff_t pos,unsigned len,struct folio **foliop,void **fsdata)
{
    struct rntfs_sb *mnt=mapping->host->i_sb->s_fs_info;u64 t=standard_large_write_phase?ktime_get_ns():0;
    int rc=slf_write_begin_impl(iocb,mapping,pos,len,foliop,fsdata);
    if(standard_large_write_phase){mnt->lwp_begin++;mnt->lwp_begin_ns+=ktime_get_ns()-t;if(rc)mnt->lwp_begin_fail++;}
    return rc;
}
static int slf_write_end_impl(const struct kiocb''')
    sub(f,'''    size_t offset,first,last,i;
    int rc=copied;''','''    size_t offset,first,last,i;
    u64 phase;
    int rc=copied;''')
    sub(f,'''        if(copied==folio_size(folio)){
            flush_dcache_folio(folio);folio_mark_uptodate(folio);
            atomic64_add(folio_nr_pages(folio),&mnt->buffered_full_new);
        }else if(copied){
            rc=slf_fill_locked(folio,copied);if(rc)goto out;''','''        if(copied==folio_size(folio)){
            phase=standard_large_write_phase?ktime_get_ns():0;
            flush_dcache_folio(folio);folio_mark_uptodate(folio);
            atomic64_add(folio_nr_pages(folio),&mnt->buffered_full_new);
            if(standard_large_write_phase){mnt->lwp_full++;mnt->lwp_full_ns+=ktime_get_ns()-phase;}
        }else if(copied){
            phase=standard_large_write_phase?ktime_get_ns():0;rc=slf_fill_locked(folio,copied);
            if(standard_large_write_phase){mnt->lwp_short++;mnt->lwp_short_ns+=ktime_get_ns()-phase;}if(rc)goto out;''')
    sub(f,'''        for(i=first;i<=last;i++)set_bit(i,mnt->slf_dirty);
        folio_mark_dirty(folio);''','''        phase=standard_large_write_phase?ktime_get_ns():0;
        for(i=first;i<=last;i++)set_bit(i,mnt->slf_dirty);
        if(standard_large_write_phase){u64 now=ktime_get_ns();mnt->lwp_bits_ns+=now-phase;phase=now;mnt->lwp_dirty_pages+=last-first+1;}
        folio_mark_dirty(folio);
        if(standard_large_write_phase){mnt->lwp_dirty++;mnt->lwp_mark_ns+=ktime_get_ns()-phase;}''')
    # End only: the begin error path has the same unlock/put statement.
    p=out/f;s=p.read_text();anchor='    folio_unlock(folio);folio_put(folio);return rc;\n}\n'
    assert s.endswith(anchor)
    p.write_text(s[:-len(anchor)]+'''    phase=standard_large_write_phase?ktime_get_ns():0;
    folio_unlock(folio);folio_put(folio);
    if(standard_large_write_phase)mnt->lwp_release_ns+=ktime_get_ns()-phase;
    return rc;
}
static int slf_write_end(const struct kiocb *iocb,struct address_space *mapping,
                         loff_t pos,unsigned len,unsigned copied,struct folio *folio,void *fsdata)
{
    struct rntfs_sb *mnt=mapping->host->i_sb->s_fs_info;u64 t=standard_large_write_phase?ktime_get_ns():0;
    int rc=slf_write_end_impl(iocb,mapping,pos,len,copied,folio,fsdata);
    if(standard_large_write_phase){mnt->lwp_end++;mnt->lwp_end_ns+=ktime_get_ns()-t;if(rc<0)mnt->lwp_end_fail++;else mnt->lwp_end_accepted+=rc;}
    return rc;
}
''')
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]}
    assert changed=={'vfs.c','guest_swap_kernel.h','standard_kernel.h','large_folio_rw.h'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args();print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
