#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate warm sink diagnostics and optional quiet WB trace; no authority changes."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-cold-capture'
def stage(out):
    sp=importlib.util.spec_from_file_location('std_cold_warm',P/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate']
    expected=json.loads((P/'staged-sources.json').read_text())['candidate']
    assert original==expected,'prior cold capture source drift'
    def sub(n,a,b):
        p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    def edit(n,first,last,a,b,count=1):
        p=out/n;s=p.read_text();i=s.index(first);j=s.index(last,i+len(first));x=s[i:j]
        assert x.count(a)==count,(n,first,a[:80],x.count(a),count)
        p.write_text(s[:i]+x.replace(a,b)+s[j:])
    v='vfs.c';k='guest_swap_kernel.h';s='standard_kernel.h';q='pool_map.h'
    sub(v,'struct rntfs_sb {','''struct rn_warm_metrics {
    /* Sink/publication fields: write_lock. Frontend fields: atomic. */
    u64 guard,map,refs,bio,lock,copy,submit,wait,cache,cleanup,total,calls,pages,bios;
    u64 publication,pub_calls,pub_first,fence,fence_calls,fence_ok,trace,trace_calls;
    atomic64_t pw_calls,pw_lock,pw_admit,pw_generic,pw_sync,pw_total;
    atomic64_t fs_calls,fs_lock,fs_write,fs_latch,fs_total;
};
struct rntfs_sb {
    struct rn_warm_metrics warm;''')
    atomic=('pw_calls','pw_lock','pw_admit','pw_generic','pw_sync','pw_total',
            'fs_calls','fs_lock','fs_write','fs_latch','fs_total')
    marker='    atomic_set(&mount->standard_fast_observed_error,0);'
    sub(v,marker,marker+'\n'+''.join('    atomic64_set(&mount->warm.'+f+',0);\n'for f in atomic).rstrip('\n'))
    sub(q,'module_param(extent_submit,bool,0400);','''module_param(extent_submit,bool,0400);
static bool standard_quiet_wb;
module_param(standard_quiet_wb,bool,0400);
/* No timing value or trace choice is an admission or I/O input. */
static inline void warm_step(u64 *sum,u64 *mark)
{
    u64 now=ktime_get_ns();*sum+=now-*mark;*mark=now;
}''')
    # Exact sink path: all writes and checks remain in their original order.
    sub(q,' int rc=-EUCLEAN;bool sent=false;struct blk_plug plug;',
        ' int rc=-EUCLEAN;bool sent=false;struct blk_plug plug;\n u64 wt=ktime_get_ns(),wm=wt;')
    sub(q,' /* Collect distinct, fully checked offsets and a shared sorted lock order. */',
        ' warm_step(&mnt->warm.guard,&wm);\n /* Collect distinct, fully checked offsets and a shared sorted lock order. */')
    sub(q,' for(i=1;i<n;i++)if(w->order[i-1].physical==w->order[i].physical)goto out;',
        ' for(i=1;i<n;i++)if(w->order[i-1].physical==w->order[i].physical)goto out;\n warm_step(&mnt->warm.map,&wm);')
    sub(q,' /* All BIOs use exactly those pinned coherent cache pages. Construct before',
        ' warm_step(&mnt->warm.refs,&wm);\n /* All BIOs use exactly those pinned coherent cache pages. Construct before')
    sub(q,' for(i=0;i<n;i++){struct buffer_head *bh=w->bh[w->order[i].slot];lock_buffer(bh);locked++;',
        ' warm_step(&mnt->warm.bio,&wm);\n for(i=0;i<n;i++){struct buffer_head *bh=w->bh[w->order[i].slot];lock_buffer(bh);locked++;')
    sub(q,' if(standard_fast_error(mnt)){rc=-EIO;goto out;} /* before first cache byte change */',
        ' if(standard_fast_error(mnt)){rc=-EIO;goto out;} /* before first cache byte change */\n warm_step(&mnt->warm.lock,&wm);')
    sub(q,' sent=true;\n blk_start_plug(&plug);',
        ' warm_step(&mnt->warm.copy,&wm);\n sent=true;\n blk_start_plug(&plug);')
    sub(q,'submit_bio(w->span[i].bio);blk_finish_plug(&plug);\n rc=0;',
        'submit_bio(w->span[i].bio);blk_finish_plug(&plug);\n warm_step(&mnt->warm.submit,&wm);\n rc=0;')
    sub(q,' /* Only publish clean uptodate cache buffers for individually completed',
        ' warm_step(&mnt->warm.wait,&wm);\n /* Only publish clean uptodate cache buffers for individually completed')
    sub(q,'out:\n while(locked)unlock_buffer',
        ' warm_step(&mnt->warm.cache,&wm);\nout:\n wm=ktime_get_ns();\n while(locked)unlock_buffer')
    sub(q,' if(rc&&sent)pr_err_ratelimited("registered extent DATA completion returned %d\\n",rc);',
        ' warm_step(&mnt->warm.cleanup,&wm);\n if(!rc){mnt->warm.total+=wm-wt;mnt->warm.calls++;mnt->warm.pages+=n;mnt->warm.bios+=nspan;}\n if(rc&&sent)pr_err_ratelimited("registered extent DATA completion returned %d\\n",rc);')
    # Publication actual checked fence: never suppress a flush or error.
    start='static int standard_publish_locked(';end='static void standard_shutdown('
    e=lambda a,b:edit(s,start,end,a,b)
    e('u64 previous=0;','u64 previous=0,wt=ktime_get_ns(),wm;')
    e('    rc=fence(sb);',
      '    wm=ktime_get_ns();rc=fence(sb);mnt->warm.fence+=ktime_get_ns()-wm;mnt->warm.fence_calls++;if(!rc)mnt->warm.fence_ok++;')
    e('    return 0;\n}', '    wm=ktime_get_ns()-wt;if(!mnt->warm.pub_calls)mnt->warm.pub_first=wm;\n    mnt->warm.publication+=wm;mnt->warm.pub_calls++;return 0;\n}')
    # Only ordinary successful frontend calls are counted. The original
    # generic_perform_write/generic_write_sync and lock order are unchanged.
    start='static ssize_t typed_buffered_write_iter(';end='struct future_proof'
    e=lambda a,b:edit(k,start,end,a,b)
    e('    ssize_t rc=-EOPNOTSUPP;', '    ssize_t rc=-EOPNOTSUPP;u64 wt,wl,wa,wg,done;')
    e('    inode_lock(inode);mutex_lock(&mnt->write_lock);',
      '    wt=ktime_get_ns();inode_lock(inode);mutex_lock(&mnt->write_lock);wl=ktime_get_ns();')
    e('    mutex_unlock(&mnt->write_lock);\n    /* Generic VFS now owns',
      '    mutex_unlock(&mnt->write_lock);wa=ktime_get_ns();\n    /* Generic VFS now owns')
    e('    rc=generic_perform_write(iocb,from);','    rc=generic_perform_write(iocb,from);wg=ktime_get_ns();')
    e('    return rc>0?generic_write_sync(iocb,rc):rc;',
      '''    if(rc>0){
        rc=generic_write_sync(iocb,rc);done=ktime_get_ns();
        atomic64_inc(&mnt->warm.pw_calls);
        atomic64_add(wl-wt,&mnt->warm.pw_lock);atomic64_add(wa-wl,&mnt->warm.pw_admit);
        atomic64_add(wg-wa,&mnt->warm.pw_generic);atomic64_add(done-wg,&mnt->warm.pw_sync);
        atomic64_add(done-wt,&mnt->warm.pw_total);
    }
    return rc;''')
    # The per-batch info trace is diagnostic output only. Default keeps it;
    # explicitly quiet mode still emits aggregate completion/error summaries.
    sub(k,'        pr_info("STANDARD_WB batch=%llu pages=%zu members=%zu\\n",mnt->buffered_epochs,b->count,b->nr);',
        '''        {u64 stamp=ktime_get_ns();
         if(!standard_quiet_wb){
            pr_info("STANDARD_WB batch=%llu pages=%zu members=%zu\\n",mnt->buffered_epochs,b->count,b->nr);
            mnt->warm.trace_calls++;
         }
         mnt->warm.trace+=ktime_get_ns()-stamp;}''')
    start='static int rntfs_fsync(';end='/* Explicit timestamp transactions'
    e=lambda a,b:edit(v,start,end,a,b)
    e('        struct inode *inode=file_inode(file);',
      '        struct inode *inode=file_inode(file);u64 wt=ktime_get_ns(),wl,ww,done;')
    e('        inode_lock(inode);','        inode_lock(inode);wl=ktime_get_ns();')
    e('            rc=file_write_and_wait_range(file,start,end);',
      '            rc=file_write_and_wait_range(file,start,end);\n        ww=ktime_get_ns();')
    e('        inode_unlock(inode);\n        return rc;',
      '''        inode_unlock(inode);done=ktime_get_ns();
        if(!rc){
            atomic64_inc(&mnt->warm.fs_calls);atomic64_add(wl-wt,&mnt->warm.fs_lock);
            atomic64_add(ww-wl,&mnt->warm.fs_write);atomic64_add(done-ww,&mnt->warm.fs_latch);
            atomic64_add(done-wt,&mnt->warm.fs_total);
        }
        return rc;''')
    sub(s,'    pr_info("STANDARD_SUMMARY rc=%d batches=%llu pages=%llu members=%llu errors=%llu fill_reads=%lld\\n",',
        '''    pr_info("WARM_SINK_PHASE quiet=%u calls=%llu pages=%llu bios=%llu guard=%llu map=%llu refs=%llu bio=%llu lock=%llu copy=%llu submit=%llu wait=%llu cache=%llu cleanup=%llu total=%llu fence=%llu fence_calls=%llu fence_ok=%llu pub=%llu pub_calls=%llu pub_first=%llu trace=%llu trace_calls=%llu\\n",
        standard_quiet_wb,mnt->warm.calls,mnt->warm.pages,mnt->warm.bios,mnt->warm.guard,mnt->warm.map,mnt->warm.refs,mnt->warm.bio,mnt->warm.lock,mnt->warm.copy,
        mnt->warm.submit,mnt->warm.wait,mnt->warm.cache,mnt->warm.cleanup,mnt->warm.total,mnt->warm.fence,mnt->warm.fence_calls,mnt->warm.fence_ok,
        mnt->warm.publication,mnt->warm.pub_calls,mnt->warm.pub_first,mnt->warm.trace,mnt->warm.trace_calls);
    pr_info("WARM_FRONT_PHASE pw_calls=%lld pw_lock=%lld pw_admit=%lld pw_generic=%lld pw_sync=%lld pw_total=%lld fs_calls=%lld fs_lock=%lld fs_write=%lld fs_latch=%lld fs_total=%lld\\n",
        atomic64_read(&mnt->warm.pw_calls),atomic64_read(&mnt->warm.pw_lock),atomic64_read(&mnt->warm.pw_admit),
        atomic64_read(&mnt->warm.pw_generic),atomic64_read(&mnt->warm.pw_sync),atomic64_read(&mnt->warm.pw_total),
        atomic64_read(&mnt->warm.fs_calls),atomic64_read(&mnt->warm.fs_lock),atomic64_read(&mnt->warm.fs_write),
        atomic64_read(&mnt->warm.fs_latch),atomic64_read(&mnt->warm.fs_total));
    pr_info("STANDARD_SUMMARY rc=%d batches=%llu pages=%llu members=%llu errors=%llu fill_reads=%lld\\n",''')
    cand={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in cand if cand[n]!=original[n]}
    assert changed=={v,k,s,q},changed
    return dict(base=expected,candidate=cand,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
