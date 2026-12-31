#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate conditional NORMAL mount-only native-log/read-only census overlap."""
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
    sub(f,'#if defined(RNTFS_TEST_SNAPSHOT_DELAY) || defined(RNTFS_TEST_EPOCH_QUEUE_DELAY) || defined(RNTFS_TEST_PACKED_BUFFERED) || defined(RNTFS_TEST_PARALLEL_READ_DELAY)',
         '#if defined(RNTFS_TEST_SNAPSHOT_DELAY) || defined(RNTFS_TEST_EPOCH_QUEUE_DELAY) || defined(RNTFS_TEST_PACKED_BUFFERED) || defined(RNTFS_TEST_PARALLEL_READ_DELAY) || defined(RNTFS_TEST_MOUNT_PARALLEL_DELAY)')
    f='native_validation_log.rs'
    sub(f,'// Exact unchanged #74 native empty-log reader, extracted separately.','''// Exact unchanged #74 native empty-log reader, extracted separately.
// Mount-only parallel experiment shares only an immutable Volume with
// another thread; fail the build if its type stops implementing Sync.
const _: fn() = || { fn shared<T: Sync>() {} shared::<Volume>(); };''')
    f='standard_kernel.h'
    sub(f,'module_param(standard_data_only,bool,0400);','module_param(standard_data_only,bool,0400);\nstatic bool standard_mount_parallel;\nmodule_param(standard_mount_parallel,bool,0400);')
    a='''static int standard_empty_log_scalar(struct super_block *sb,struct typed_work *w)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct rntfs_info info={};u64 at;int rc;
    rc=rntfs_info(sb,mnt->parser,2,w->a,B,&info);if(rc)return rc;
    if(info.directory||info.reserved[0]||info.size<B||info.size>(16ULL<<20)||info.size%B)return -EOPNOTSUPP;
    for(at=0;at<info.size;at+=B){
        rc=rntfs_file_read(sb,mnt->parser,2,info.sequence,at,w->b,B,w->a,B);
        if(rc!=B)return rc<0?rc:-EIO;
        if(memchr_inv(w->b,0xff,B))return -EOPNOTSUPP;
    }
    return 0;
}'''
    b=a.replace('struct typed_work *w','u8 *a,u8 *b').replace('w->a','a').replace('w->b','b')
    sub(f,a,b)
    a='''static int standard_empty_log(struct super_block *sb,struct typed_work *w)
{
    struct rntfs_sb *mnt=sb->s_fs_info;u64 t0=ktime_get_ns();int rc;
    if(standard_log_batch){
        rc=rntfs_standard_empty_log_read(sb,mnt->parser,w->a,B);
        if(standard_validation_shadow){
            int scalar=standard_empty_log_scalar(sb,w);
            if(rc!=scalar)return -EUCLEAN;
        }
    }else rc=standard_empty_log_scalar(sb,w);
    mnt->log_ns=ktime_get_ns()-t0;
    return rc;
}
static int standard_mount(struct super_block *sb)'''
    b='''static int standard_empty_log_scratch(struct super_block *sb,u8 *a,u8 *b)
{
    struct rntfs_sb *mnt=sb->s_fs_info;u64 t0=ktime_get_ns();int rc;
    if(standard_log_batch){
        rc=rntfs_standard_empty_log_read(sb,mnt->parser,a,B);
        if(standard_validation_shadow){
            int scalar=standard_empty_log_scalar(sb,a,b);
            if(rc!=scalar)return -EUCLEAN;
        }
    }else rc=standard_empty_log_scalar(sb,a,b);
    mnt->log_ns=ktime_get_ns()-t0;
    return rc;
}
static int standard_mount_tail_serial(struct super_block *sb,struct standard_work *sw)
{
    int rc=standard_empty_log_scratch(sb,sw->work.a,sw->work.b);if(rc)return rc;
    rc=standard_controls(sb,sw,true);if(rc)return rc;
    return origin_audit(sb,&sw->work);
}
/* Only before s_root, typed_ready, any writable session or inode is
 * published. Log worker owns both scratch buffers, its result and timing;
 * caller owns the control/census workspace. Volume is immutable (&Volume
 * in both Rust entries); log counters are worker-only; read-error latch
 * atomic. Completion and workqueue destruction precede freeing ANY
 * resource or returning to fill_super. No asynchronous authority. */
struct standard_mount_log_task {
    struct work_struct work;
    struct super_block *sb;
    int rc;
    u64 start,end;
    u8 a[B],b[B];
};
static void standard_mount_log_worker(struct work_struct *work)
{
    struct standard_mount_log_task *t=container_of(work,struct standard_mount_log_task,work);
    unsigned int nofs=memalloc_nofs_save();
    t->start=ktime_get_ns();
#ifdef RNTFS_TEST_MOUNT_PARALLEL_DELAY
    pr_info("MOUNT_PARALLEL_TEST_DELAY\\n");msleep(150);
#endif
    t->rc=standard_empty_log_scratch(t->sb,t->a,t->b);
    t->end=ktime_get_ns();
    memalloc_nofs_restore(nofs);
}
static int standard_mount_tail_parallel(struct super_block *sb,struct standard_work *sw)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct standard_mount_log_task *t;
    struct workqueue_struct *q=NULL;
    unsigned int nofs;
    u64 start=ktime_get_ns(),main_start,main_end,joined_at,lo,hi,overlap,worker_ns;
    int main_rc,rc;
    if(!mnt->standard_work||mnt->standard_work!=sw||mnt->typed_ready||sb->s_root||
       mnt->census_valid||mnt->standard_session_shadow)return -EUCLEAN;
    nofs=memalloc_nofs_save();
    t=kvzalloc(sizeof(*t),GFP_NOFS);
#ifndef RNTFS_TEST_MOUNT_PARALLEL_FALLBACK
    if(t)q=alloc_workqueue("rntfs_mount_log",WQ_UNBOUND|WQ_MEM_RECLAIM,1);
#else
    pr_info("MOUNT_PARALLEL_TEST_FALLBACK\\n");
#endif
    memalloc_nofs_restore(nofs);
    /* Only resource allocation failure BEFORE queueing permits exact
     * serial fallback. Never retry a failed submitted read. */
    if(!t||!q){
        kvfree(t);rc=standard_mount_tail_serial(sb,sw);
        pr_info("STANDARD_MOUNT_PARALLEL queued=0 joined=0 fallback=1 rc=%d total_ns=%llu\\n",rc,ktime_get_ns()-start);
        return rc;
    }
    t->sb=sb;t->rc=-EUCLEAN;INIT_WORK(&t->work,standard_mount_log_worker);
    if(!queue_work(q,&t->work)){
        destroy_workqueue(q);kvfree(t);return -EUCLEAN;
    }
    main_start=ktime_get_ns();
    main_rc=standard_controls(sb,sw,true);
    if(!main_rc)main_rc=origin_audit(sb,&sw->work);
    main_end=ktime_get_ns();
    /* Join even if either side has failed; worker can never outlive
     * sb/parser/mount or continue I/O after this function returns. */
    flush_work(&t->work);
    joined_at=ktime_get_ns();destroy_workqueue(q);
    worker_ns=t->end>=t->start?t->end-t->start:0;
    lo=max(main_start,t->start);hi=min(main_end,t->end);overlap=hi>lo?hi-lo:0;
    /* Same log-first rejection precedence as serial. A failed side
     * can never publish the census or create the NORMAL session. */
    rc=t->rc?t->rc:main_rc;
    if(!rc&&(!t->start||t->end<t->start||standard_fast_error(mnt)))rc=-EIO;
    if(rc)mnt->census_valid=0;
    pr_info("STANDARD_MOUNT_PARALLEL queued=1 joined=1 fallback=0 rc=%d log_rc=%d primary_rc=%d overlap_ns=%llu worker_ns=%llu primary_ns=%llu join_wait_ns=%llu total_ns=%llu log_pages=%llu log_batches=%llu census_valid=%u observed_error=%d\\n",
        rc,t->rc,main_rc,overlap,worker_ns,main_end-main_start,joined_at-main_end,ktime_get_ns()-start,
        mnt->log_pages,mnt->log_batches,mnt->census_valid,atomic_read(&mnt->standard_fast_observed_error));
    kvfree(t);return rc;
}
static int standard_mount(struct super_block *sb)'''
    sub(f,a,b)
    sub(f,'''    if(standard_fixed_data_wide&&(!enp''','''    if(standard_mount_parallel&&(!mnt->standard_normal_fast_requested||!standard_normal_contract_fast||
       !standard_log_batch||!standard_cold_wave))return -EINVAL;
    if(standard_fixed_data_wide&&(!enp''')
    sub(f,'''    rc=standard_empty_log(sb,w);if(rc)return rc;
    rc=standard_controls(sb,sw,true);if(rc)return rc;
    rc=origin_audit(sb,w);if(rc)return rc;''','''    rc=standard_mount_parallel?standard_mount_tail_parallel(sb,sw):standard_mount_tail_serial(sb,sw);
    if(rc)return rc;''')
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]}
    assert changed=={'standard_kernel.h','native_validation_log.rs','vfs.c'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args();print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
