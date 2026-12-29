#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Opt-in mount-bound selected producer, independent of pair writeback choice."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('pair',HERE.parent/'standard-pair-writeback'/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    origin=base.stage(out)
    for dst,src in [('direct_native/parent.rs','selected_parent.rs'),('direct_native/capture.rs','bound_capture.rs'),('direct_local_ffi.rs','bound_ffi.rs')]:
        p=out/dst;p.write_text(p.read_text()+'\n'+(HERE/src).read_text())
    p=out/'direct_writer_kernel.h';s=p.read_text()
    def sub(a,b):
        nonlocal s
        assert s.count(a)==1,(a[:100],s.count(a));s=s.replace(a,b)
    sub('module_param(direct_locator_shadow,bool,0400);','''module_param(direct_locator_shadow,bool,0400);
static bool ordinary_bound_prepare;
module_param(ordinary_bound_prepare,bool,0400);''')
    sub('    void *locator;size_t ls;bool locator_ready;', '''    void *locator;size_t ls;bool locator_ready;
    void *bound,*stamp;size_t bound_size,stamp_size;bool bound_ready;
    u64 bound_init_ns,bound_calls,bound_ns,bound_local_shadow_calls,bound_local_shadow_ns;''')
    sub('extern size_t rntfs_direct_locator_size(void);','''extern size_t rntfs_direct_locator_size(void);
extern size_t rntfs_bound_size(void);
extern size_t rntfs_stamp_size(void);
extern int rntfs_bound_init(const u8 *,const u8 *,size_t,const u64 *,
    const struct direct_read_span *,size_t,const struct direct_read_span *,size_t,
    const void *,size_t,void *,size_t,void *,size_t);
extern int rntfs_bound_prepare(const u8 *,const u8 *,size_t,const void *,size_t,void *,size_t,u64,struct direct_meta_delta *);''')
    sub('    kvfree(d->pair);kvfree(d->shadow_pair);kvfree(d->locator);','    kvfree(d->bound);kvfree(d->stamp);\n    kvfree(d->pair);kvfree(d->shadow_pair);kvfree(d->locator);')
    sub('    pr_info("DIRECT_LOCATOR node=', '''    if(ordinary_bound_prepare){
        if(!d->ordinary_count||!d->locator_ready){rc=-EUCLEAN;goto out;}
        t0=ktime_get_ns();
        d->bound_size=rntfs_bound_size();d->stamp_size=rntfs_stamp_size();
        if(!d->bound_size||d->bound_size>4096||!d->stamp_size||d->stamp_size>16384){rc=-EOPNOTSUPP;goto out;}
        d->bound=kvzalloc(d->bound_size,GFP_NOFS);d->stamp=kvzalloc(d->stamp_size,GFP_NOFS);
        if(!d->bound||!d->stamp){rc=-ENOMEM;goto out;}
        rc=rntfs_bound_init(direct_seed,d->live,d->len,d->ids,d->plan,d->count,d->ordinary_scope,d->ordinary_count,
                            d->locator,d->ls,d->bound,d->bound_size,d->stamp,d->stamp_size);
        if(rc)goto out;
        d->bound_ready=true;d->bound_init_ns=ktime_get_ns()-t0;
    }
    pr_info("DIRECT_LOCATOR node=''')
    sub('''        rc=rntfs_direct_prepare_local(direct_seed,d->live,d->len,d->ids,d->plan,d->count,d->locator,d->ls,ticks,
            d->candidate,d->ws,d->pair);
        d->local_ns+=ktime_get_ns()-t0;if(rc)return rc;d->local_calls++;''','''        if(ordinary_bound_prepare){
            if(!d->bound_ready)return -EUCLEAN;
            rc=rntfs_bound_prepare(direct_seed,d->live,d->len,d->bound,d->bound_size,d->stamp,d->stamp_size,ticks,d->pair);
            d->bound_ns+=ktime_get_ns()-t0;if(!rc)d->bound_calls++;
        }else rc=rntfs_direct_prepare_local(direct_seed,d->live,d->len,d->ids,d->plan,d->count,d->locator,d->ls,ticks,
            d->candidate,d->ws,d->pair);
        d->local_ns+=ktime_get_ns()-t0;if(rc)return rc;d->local_calls++;
        if(ordinary_bound_prepare&&direct_locator_shadow){
            t0=ktime_get_ns();
            rc=rntfs_direct_prepare_local(direct_seed,d->live,d->len,d->ids,d->plan,d->count,d->locator,d->ls,ticks,
                d->candidate,d->ws,d->shadow_pair);
            d->bound_local_shadow_ns+=ktime_get_ns()-t0;if(rc)return rc;
            if(memcmp(d->pair,d->shadow_pair,2*sizeof(*d->pair)))return -EUCLEAN;
            d->bound_local_shadow_calls++;
        }''')
    sub('    pr_info("DIRECT_PAIR_SUMMARY ','''    pr_info("DIRECT_BOUND_SUMMARY enabled=%u bytes=%zu work=%zu init_ns=%llu calls=%llu ns=%llu local_shadow_calls=%llu local_shadow_ns=%llu\\n",
        ordinary_bound_prepare,d->bound_size,d->stamp_size,d->bound_init_ns,d->bound_calls,d->bound_ns,
        d->bound_local_shadow_calls,d->bound_local_shadow_ns);
    pr_info("DIRECT_PAIR_SUMMARY ''')
    p.write_text(s)
    return {'baseline':origin,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.rglob('*'))if p.is_file()}}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))
