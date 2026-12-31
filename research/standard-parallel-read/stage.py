#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Explicit conditional NORMAL reader lease with checked writer exclusion."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-wide-data-window'
def stage(out):
    sp=importlib.util.spec_from_file_location('std_wide',P/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate'];expected=json.loads((P/'staged-sources.json').read_text())['candidate'];assert original==expected
    def sub(n,a,b):
        p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    f='vfs.c'
    sub(f,'#include <linux/errseq.h>','#include <linux/errseq.h>\n#include <linux/rwsem.h>')
    sub(f,'#if defined(RNTFS_TEST_SNAPSHOT_DELAY) || defined(RNTFS_TEST_EPOCH_QUEUE_DELAY) || defined(RNTFS_TEST_PACKED_BUFFERED)','#if defined(RNTFS_TEST_SNAPSHOT_DELAY) || defined(RNTFS_TEST_EPOCH_QUEUE_DELAY) || defined(RNTFS_TEST_PACKED_BUFFERED) || defined(RNTFS_TEST_PARALLEL_READ_DELAY)')
    sub(f,'module_param(standard_large_single_read,uint,0400);','module_param(standard_large_single_read,uint,0400);\nstatic bool standard_parallel_single_read;\nmodule_param(standard_parallel_single_read,bool,0400);')
    sub(f,'    atomic64_t slg_alloc_fallback,slg_one_bypass,slg_one_requested,slg_one_direct,slg_one_fallback,slg_one_fail;',
        '''    atomic64_t slg_alloc_fallback,slg_one_bypass,slg_one_requested,slg_one_direct,slg_one_fallback,slg_one_fail;
    struct rw_semaphore parallel_read_gate;
    bool parallel_read_enabled;
    u64 parallel_leases,parallel_released,parallel_submits,parallel_completed,parallel_inflight;
    u64 parallel_writer_checks,parallel_writer_wait_ns;
    u64 parallel_writer_wait_kind[4],parallel_writer_entries[4];
    atomic_t parallel_io_active,parallel_io_peak;''')
    sub(f,'static bool standard_fast_error(const struct rntfs_sb *mnt)\n{', '''/* The shared lease spans read completion + exact postvalidation. The
 * exclusive writer must enter BEFORE mount write_lock, and never hold
 * it across arbitrary file folio acquisition or file_write_and_wait. */
enum rntfs_parallel_writer_kind { RP_ADMIT=0, RP_PUBLISH=1, RP_FSYNC=2, RP_CLOSE=3 };
static void rntfs_parallel_writer_enter(struct rntfs_sb *mnt,enum rntfs_parallel_writer_kind kind)
{
    u64 t,waited;
    if(!mnt->parallel_read_enabled)return;
    lockdep_assert_not_held(&mnt->write_lock);
    t=ktime_get_ns();down_write(&mnt->parallel_read_gate);
    waited=ktime_get_ns()-t;mnt->parallel_writer_wait_ns+=waited;
    if(!WARN_ON_ONCE(kind>RP_CLOSE)){mnt->parallel_writer_wait_kind[kind]+=waited;mnt->parallel_writer_entries[kind]++;}
}
static bool rntfs_parallel_writer_valid_locked(struct rntfs_sb *mnt)
{
    if(!mnt->parallel_read_enabled)return true;
    lockdep_assert_held(&mnt->write_lock);
    lockdep_assert_held_write(&mnt->parallel_read_gate);
    mnt->parallel_writer_checks++;
    return !mnt->parallel_inflight&&!atomic_read(&mnt->parallel_io_active)&&
        mnt->parallel_leases==mnt->parallel_released&&mnt->parallel_submits==mnt->parallel_completed;
}
static void rntfs_parallel_writer_exit(struct rntfs_sb *mnt)
{
    if(mnt->parallel_read_enabled)up_write(&mnt->parallel_read_gate);
}
static bool standard_fast_error(const struct rntfs_sb *mnt)
{''')
    sub(f,'\tmutex_init(&mount->write_lock);','''\tmutex_init(&mount->write_lock);
    init_rwsem(&mount->parallel_read_gate);
    atomic_set(&mount->parallel_io_active,0);atomic_set(&mount->parallel_io_peak,0);''')
    sub(f,'''        else
            rc=file_write_and_wait_range(file,start,end);
        mutex_lock(&mnt->write_lock);
        if(standard_fast_error(mnt))rntfs_latch_write_failed_locked(mnt);''','''        else
            rc=file_write_and_wait_range(file,start,end);
        /* Commit itself takes the exclusive gate: never hold it over WB. */
        rntfs_parallel_writer_enter(mnt,RP_FSYNC);
        mutex_lock(&mnt->write_lock);
        if(!rntfs_parallel_writer_valid_locked(mnt)){
            rntfs_buffered_error_locked(mnt,inode->i_mapping,-EUCLEAN);if(!rc)rc=-EUCLEAN;
        }
        if(standard_fast_error(mnt))rntfs_latch_write_failed_locked(mnt);''')
    sub(f,'''        mutex_unlock(&mnt->write_lock);
        inode_unlock(inode);
        return rc;
    }
\tmutex_lock(&mnt->write_lock);
\tif (mnt->write_failed)''','''        mutex_unlock(&mnt->write_lock);
        rntfs_parallel_writer_exit(mnt);
        inode_unlock(inode);
        return rc;
    }
\tmutex_lock(&mnt->write_lock);
\tif (mnt->write_failed)''')
    sub(f,'    if(mnt->standard_session_shadow)standard_session_free(mnt);','''    WARN_ON_ONCE(mnt->parallel_inflight||atomic_read(&mnt->parallel_io_active)||
        mnt->parallel_leases!=mnt->parallel_released||mnt->parallel_submits!=mnt->parallel_completed);
    if(mnt->standard_session_shadow)standard_session_free(mnt);''')
    f='guest_swap_kernel.h'
    sub(f,'''    inode_lock(inode);mutex_lock(&mnt->write_lock);
    if(standard_fast_error(mnt)){rc=-EIO;goto refuse;}''','''    inode_lock(inode);rntfs_parallel_writer_enter(mnt,RP_ADMIT);mutex_lock(&mnt->write_lock);
    if(!rntfs_parallel_writer_valid_locked(mnt)){rc=-EUCLEAN;goto refuse;}
    if(standard_fast_error(mnt)){rc=-EIO;goto refuse;}''')
    sub(f,'''    WRITE_ONCE(data->write_verified,true);
    mutex_unlock(&mnt->write_lock);
    /* Generic VFS now owns all dirty accounting and throttling.''','''    WRITE_ONCE(data->write_verified,true);
    mutex_unlock(&mnt->write_lock);rntfs_parallel_writer_exit(mnt);
    /* Generic VFS now owns all dirty accounting and throttling.''')
    sub(f,'    mutex_unlock(&mnt->write_lock);inode_unlock(inode);return rc;\n}\n\nstruct future_proof', '''    mutex_unlock(&mnt->write_lock);rntfs_parallel_writer_exit(mnt);inode_unlock(inode);return rc;
}

struct future_proof''')
    sub(f,'''    lockdep_assert_held(&mnt->buffered_wb_lock);
    mutex_lock(&mnt->write_lock);
    if(mnt->write_failed||mnt->redo_closing||standard_fast_error(mnt)){rc=-EIO;goto out;}''','''    lockdep_assert_held(&mnt->buffered_wb_lock);
    rntfs_parallel_writer_enter(mnt,RP_PUBLISH);mutex_lock(&mnt->write_lock);
    if(!rntfs_parallel_writer_valid_locked(mnt))goto out;
    if(mnt->write_failed||mnt->redo_closing||standard_fast_error(mnt)){rc=-EIO;goto out;}''')
    sub(f,'    mutex_unlock(&mnt->write_lock);rntfs_buffered_release_batch(b);return rc;', '''    mutex_unlock(&mnt->write_lock);rntfs_buffered_release_batch(b);rntfs_parallel_writer_exit(mnt);return rc;''')
    f='standard_kernel.h'
    sub(f,'    if(standard_large_single_read>2||(standard_large_single_read&&!standard_large_grouped_read))return -EINVAL;', '''    if(standard_large_single_read>2||(standard_large_single_read&&!standard_large_grouped_read))return -EINVAL;
    if(standard_parallel_single_read&&(!mnt->standard_normal_fast_requested||!standard_normal_contract_fast||
       !standard_direct_folio||standard_large_folio_pages!=16||!standard_large_grouped_read||standard_large_single_read!=2))return -EINVAL;''')
    sub(f,'    mnt->typed_ready=true;mnt->redo_buffered=true;mnt->redo_buffered_full_page=true;', '''    mnt->parallel_read_enabled=standard_parallel_single_read;
    mnt->typed_ready=true;mnt->redo_buffered=true;mnt->redo_buffered_full_page=true;''')
    sub(f,'    lockdep_assert_held(&mnt->write_lock);\n    if(!sw||!batch->borrowed', '''    lockdep_assert_held(&mnt->write_lock);
    if(mnt->parallel_read_enabled)lockdep_assert_held_write(&mnt->parallel_read_gate);
    if(!sw||!batch->borrowed''')
    sub(f,'''    if(sb->s_root)rc=sync_filesystem(sb);
    mutex_lock(&mnt->write_lock);
    if(!rc&&standard_large_folio_pages''','''    if(sb->s_root)rc=sync_filesystem(sb);
    rntfs_parallel_writer_enter(mnt,RP_CLOSE);mutex_lock(&mnt->write_lock);
    if(!rntfs_parallel_writer_valid_locked(mnt)&&!rc)rc=-EUCLEAN;
    if(!rc&&standard_large_folio_pages''')
    sub(f,'    if(standard_large_single_read)\n        pr_info("STANDARD_LARGE_SINGLE_READ ', '''    if(mnt->parallel_read_enabled)
        pr_info("STANDARD_PARALLEL_READ leases=%llu released=%llu submits=%llu completed=%llu inflight=%llu active=%d peak=%d writer_checks=%llu writer_wait_ns=%llu admit_entries=%llu publish_entries=%llu fsync_entries=%llu close_entries=%llu admit_wait_ns=%llu publish_wait_ns=%llu fsync_wait_ns=%llu close_wait_ns=%llu\\n",
            mnt->parallel_leases,mnt->parallel_released,mnt->parallel_submits,mnt->parallel_completed,mnt->parallel_inflight,
            atomic_read(&mnt->parallel_io_active),atomic_read(&mnt->parallel_io_peak),mnt->parallel_writer_checks,mnt->parallel_writer_wait_ns,
            mnt->parallel_writer_entries[RP_ADMIT],mnt->parallel_writer_entries[RP_PUBLISH],mnt->parallel_writer_entries[RP_FSYNC],mnt->parallel_writer_entries[RP_CLOSE],
            mnt->parallel_writer_wait_kind[RP_ADMIT],mnt->parallel_writer_wait_kind[RP_PUBLISH],mnt->parallel_writer_wait_kind[RP_FSYNC],mnt->parallel_writer_wait_kind[RP_CLOSE]);
    if(standard_large_single_read)
        pr_info("STANDARD_LARGE_SINGLE_READ ''')
    sub(f,'    mutex_unlock(&mnt->write_lock);\n    if(pin)iput(pin);','    mutex_unlock(&mnt->write_lock);rntfs_parallel_writer_exit(mnt);\n    if(pin)iput(pin);')
    f='one_read.h'
    sub(f,'    struct bio *bio=NULL;u64 p=0;int rc=0;bool fallback=false;\n    atomic64_inc(&mnt->slg_one_requested);\n    mutex_lock(&mnt->write_lock);', '''    struct bio *bio=NULL;u64 p=0,post_p=0;int rc=0;bool fallback=false,parallel=mnt->parallel_read_enabled;
    atomic64_inc(&mnt->slg_one_requested);
    if(parallel){lockdep_assert_not_held(&mnt->write_lock);down_read(&mnt->parallel_read_gate);}
    mutex_lock(&mnt->write_lock);
    if(parallel)mnt->parallel_leases++;''')
    sub(f,'''    atomic64_inc(&mnt->slg_one_direct);
    atomic64_inc(&mnt->buffered_fill_reads);
    rc=submit_bio_wait(bio);
    if(rc)standard_fast_note_io_error(sb,rc);''','''    if(parallel&&mnt->parallel_inflight>=PS_N){rc=-EUCLEAN;goto out;}
    atomic64_inc(&mnt->slg_one_direct);
    atomic64_inc(&mnt->buffered_fill_reads);
    if(parallel){
        int active,old,prior;
        /* Only the mount serializer is released. Shared lease and locked
         * VFS folio survive the actual synchronous completion. All writers
         * wait for this read and its exact postcheck/terminal error. */
        mnt->parallel_inflight++;mnt->parallel_submits++;
        mutex_unlock(&mnt->write_lock);
#ifdef RNTFS_TEST_PARALLEL_READ_DELAY
        pr_info("PARALLEL_READ_TEST_LEASE pos=%lld\\n",(long long)folio_pos(f));
        msleep(150);
#endif
        active=atomic_inc_return(&mnt->parallel_io_active);old=atomic_read(&mnt->parallel_io_peak);
        while(active>old){prior=atomic_cmpxchg(&mnt->parallel_io_peak,old,active);if(prior==old)break;old=prior;}
        rc=submit_bio_wait(bio);
        if(rc)standard_fast_note_io_error(sb,rc);
        atomic_dec(&mnt->parallel_io_active);
        mutex_lock(&mnt->write_lock);
        mnt->parallel_inflight--;mnt->parallel_completed++;
    }else{
        rc=submit_bio_wait(bio);
        if(rc)standard_fast_note_io_error(sb,rc);
    }''')
    sub(f,'''    if(!rc&&(!slf_bound(inode,f)||folio_test_dirty(f)||folio_test_writeback(f)||folio_test_uptodate(f)))rc=-EUCLEAN;
    if(!rc){flush_dcache_folio(f);folio_mark_uptodate(f);}''','''    if(!rc&&(!slf_bound(inode,f)||folio_test_dirty(f)||folio_test_writeback(f)||folio_test_uptodate(f)))rc=-EUCLEAN;
    /* Rebind exact native identity and physical view after dropping the
     * mount lock. Never mark data uptodate solely from a stale plan. */
    if(!rc&&parallel){
        if(!rdf_topology(sb)||slg_identity_locked(inode)||slf_block_phys(inode,folio_pos(f),&post_p)||
           post_p!=p||post_p>bdev_nr_bytes(sb->s_bdev)-B)rc=-EUCLEAN;
    }
    if(!rc){flush_dcache_folio(f);folio_mark_uptodate(f);}''')
    sub(f,'    mutex_unlock(&mnt->write_lock);\n    if(fallback)', '''    if(parallel)mnt->parallel_released++;
    mutex_unlock(&mnt->write_lock);
    if(parallel)up_read(&mnt->parallel_read_gate);
    if(fallback)''')
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]};assert changed=={'vfs.c','guest_swap_kernel.h','standard_kernel.h','one_read.h'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args();print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
