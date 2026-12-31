#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate measurement-only single-read phase profile; no changed I/O/authority."""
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
    sub('vfs.c','module_param(standard_large_single_read,uint,0400);','module_param(standard_large_single_read,uint,0400);\nstatic bool standard_single_read_phase;\nmodule_param(standard_single_read_phase,bool,0400);')
    sub('vfs.c','    atomic64_t slg_alloc_fallback,slg_one_bypass,slg_one_requested,slg_one_direct,slg_one_fallback,slg_one_fail;',
        '''    atomic64_t slg_alloc_fallback,slg_one_bypass,slg_one_requested,slg_one_direct,slg_one_fallback,slg_one_fail;
    struct {u64 calls,preflights,allocs,prepared,submits,lock_ns,preflight_ns,alloc_ns,prepare_ns,
                submit_ns,post_ns,cleanup_ns,total_ns,max_alloc_ns,max_submit_ns;} single_phase;''')
    sub('standard_kernel.h','    if(standard_large_single_read>2||(standard_large_single_read&&!standard_large_grouped_read))return -EINVAL;',
        '''    if(standard_large_single_read>2||(standard_large_single_read&&!standard_large_grouped_read)||
       (standard_single_read_phase&&standard_large_single_read!=2))return -EINVAL;''')
    sub('standard_kernel.h','    if(standard_large_grouped_read)\n        pr_info("STANDARD_LARGE_READ_WAVE ','''    if(standard_single_read_phase)
        pr_info("STANDARD_SINGLE_PHASE calls=%llu preflights=%llu allocs=%llu prepared=%llu submits=%llu lock_ns=%llu preflight_ns=%llu alloc_ns=%llu prepare_ns=%llu submit_ns=%llu post_ns=%llu cleanup_ns=%llu total_ns=%llu max_alloc_ns=%llu max_submit_ns=%llu\\n",
            mnt->single_phase.calls,mnt->single_phase.preflights,mnt->single_phase.allocs,mnt->single_phase.prepared,mnt->single_phase.submits,
            mnt->single_phase.lock_ns,mnt->single_phase.preflight_ns,mnt->single_phase.alloc_ns,mnt->single_phase.prepare_ns,
            mnt->single_phase.submit_ns,mnt->single_phase.post_ns,mnt->single_phase.cleanup_ns,mnt->single_phase.total_ns,
            mnt->single_phase.max_alloc_ns,mnt->single_phase.max_submit_ns);
    if(standard_large_grouped_read)
        pr_info("STANDARD_LARGE_READ_WAVE ''')
    f='one_read.h'
    sub(f,'    atomic64_inc(&mnt->slg_one_requested);\n    mutex_lock(&mnt->write_lock);',
        '''    bool diag=standard_single_read_phase;u64 begin=diag?ktime_get_ns():0,stamp=begin,now;
    atomic64_inc(&mnt->slg_one_requested);
    mutex_lock(&mnt->write_lock);
    if(diag){now=ktime_get_ns();mnt->single_phase.calls++;mnt->single_phase.lock_ns+=now-stamp;stamp=now;}''')
    sub(f,'    bio=bio_kmalloc(1,GFP_NOFS);\n    if(!bio){fallback=true;goto out;}',
        '''    if(diag){now=ktime_get_ns();mnt->single_phase.preflights++;mnt->single_phase.preflight_ns+=now-stamp;stamp=now;}
    bio=bio_kmalloc(1,GFP_NOFS);
    if(diag){now=ktime_get_ns();mnt->single_phase.allocs++;mnt->single_phase.alloc_ns+=now-stamp;
        mnt->single_phase.max_alloc_ns=max(mnt->single_phase.max_alloc_ns,now-stamp);stamp=now;}
    if(!bio){fallback=true;goto out;}''')
    sub(f,'    atomic64_inc(&mnt->slg_one_direct);\n    atomic64_inc(&mnt->buffered_fill_reads);\n    rc=submit_bio_wait(bio);',
        '''    if(diag){now=ktime_get_ns();mnt->single_phase.prepared++;mnt->single_phase.prepare_ns+=now-stamp;stamp=now;}
    atomic64_inc(&mnt->slg_one_direct);
    atomic64_inc(&mnt->buffered_fill_reads);
    rc=submit_bio_wait(bio);
    if(diag){now=ktime_get_ns();mnt->single_phase.submits++;mnt->single_phase.submit_ns+=now-stamp;
        mnt->single_phase.max_submit_ns=max(mnt->single_phase.max_submit_ns,now-stamp);stamp=now;}''')
    sub(f,'out:\n    if(bio){bio_uninit(bio);kfree(bio);}',
        '''out:
    if(diag){now=ktime_get_ns();mnt->single_phase.post_ns+=now-stamp;stamp=now;}
    if(bio){bio_uninit(bio);kfree(bio);}''')
    sub(f,'    mutex_unlock(&mnt->write_lock);\n    if(fallback)',
        '''    if(diag){now=ktime_get_ns();mnt->single_phase.cleanup_ns+=now-stamp;mnt->single_phase.total_ns+=now-begin;}
    mutex_unlock(&mnt->write_lock);
    if(fallback)''')
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]};assert changed=={'vfs.c','standard_kernel.h','one_read.h'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args();print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
