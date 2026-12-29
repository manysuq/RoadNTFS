#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate opt-in native FILE compiled stamp proof on the bound ordinary profile."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('bound',HERE.parent/'standard-bound-selected'/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    origin=base.stage(out)
    for dst,src in [('direct_native/parent.rs','raw_file.rs'),('direct_native/capture.rs','raw_capture.rs'),('direct_local_ffi.rs','raw_ffi.rs')]:
        p=out/dst;p.write_text(p.read_text()+'\n'+(HERE/src).read_text())
    p=out/'direct_writer_kernel.h';s=p.read_text()
    def sub(a,b):
        nonlocal s
        assert s.count(a)==1,(a[:100],s.count(a));s=s.replace(a,b)
    sub('module_param(ordinary_bound_prepare,bool,0400);','''module_param(ordinary_bound_prepare,bool,0400);
static bool ordinary_raw_stamp;
module_param(ordinary_raw_stamp,bool,0400);''')
    sub('    u64 bound_init_ns,bound_calls,bound_ns,bound_local_shadow_calls,bound_local_shadow_ns;',
        '''    u64 bound_init_ns,bound_calls,bound_ns,bound_local_shadow_calls,bound_local_shadow_ns;
    void *raw_stamp;size_t raw_size;bool raw_ready;
    u64 raw_init_ns,raw_calls,raw_ns,raw_bound_shadow_calls,raw_bound_shadow_ns;''')
    sub('extern size_t rntfs_bound_size(void);','''extern size_t rntfs_bound_size(void);
extern size_t rntfs_raw_stamp_size(void);
extern int rntfs_raw_stamp_init(const u8 *,const u8 *,size_t,const void *,size_t,void *,size_t,void *,size_t);
extern int rntfs_raw_stamp_prepare(const u8 *,const u8 *,size_t,const void *,size_t,void *,size_t,const void *,size_t,u64,struct direct_meta_delta *);''')
    sub('    kvfree(d->bound);kvfree(d->stamp);','    kvfree(d->raw_stamp);kvfree(d->bound);kvfree(d->stamp);')
    sub('    d=kvzalloc(sizeof(*d),GFP_NOFS);if(!d)return -ENOMEM;','    if(ordinary_raw_stamp&&!ordinary_bound_prepare)return -EOPNOTSUPP;\n    d=kvzalloc(sizeof(*d),GFP_NOFS);if(!d)return -ENOMEM;')
    sub('        d->bound_ready=true;d->bound_init_ns=ktime_get_ns()-t0;','''        d->bound_ready=true;d->bound_init_ns=ktime_get_ns()-t0;
        if(ordinary_raw_stamp){
            t0=ktime_get_ns();d->raw_size=rntfs_raw_stamp_size();
            if(!d->raw_size||d->raw_size>4096){rc=-EOPNOTSUPP;goto out;}
            d->raw_stamp=kvzalloc(d->raw_size,GFP_NOFS);if(!d->raw_stamp){rc=-ENOMEM;goto out;}
            rc=rntfs_raw_stamp_init(direct_seed,d->live,d->len,d->bound,d->bound_size,d->stamp,d->stamp_size,d->raw_stamp,d->raw_size);
            if(rc)goto out;
            d->raw_ready=true;d->raw_init_ns=ktime_get_ns()-t0;
        }''')
    sub('''            rc=rntfs_bound_prepare(direct_seed,d->live,d->len,d->bound,d->bound_size,d->stamp,d->stamp_size,ticks,d->pair);
            d->bound_ns+=ktime_get_ns()-t0;if(!rc)d->bound_calls++;''','''            if(ordinary_raw_stamp){
                if(!d->raw_ready)return -EUCLEAN;
                rc=rntfs_raw_stamp_prepare(direct_seed,d->live,d->len,d->bound,d->bound_size,d->stamp,d->stamp_size,
                                           d->raw_stamp,d->raw_size,ticks,d->pair);
                d->raw_ns+=ktime_get_ns()-t0;if(!rc)d->raw_calls++;
            }else rc=rntfs_bound_prepare(direct_seed,d->live,d->len,d->bound,d->bound_size,d->stamp,d->stamp_size,ticks,d->pair);
            d->bound_ns+=ktime_get_ns()-t0;if(!rc)d->bound_calls++;''')
    sub('        if(ordinary_bound_prepare&&direct_locator_shadow){','''        if(ordinary_raw_stamp&&direct_locator_shadow){
            t0=ktime_get_ns();
            rc=rntfs_bound_prepare(direct_seed,d->live,d->len,d->bound,d->bound_size,d->stamp,d->stamp_size,ticks,d->shadow_pair);
            d->raw_bound_shadow_ns+=ktime_get_ns()-t0;if(rc)return rc;
            if(memcmp(d->pair,d->shadow_pair,2*sizeof(*d->pair)))return -EUCLEAN;
            d->raw_bound_shadow_calls++;
        }
        if(ordinary_bound_prepare&&direct_locator_shadow){''')
    sub('    pr_info("DIRECT_BOUND_SUMMARY ','''    pr_info("DIRECT_RAW_SUMMARY enabled=%u bytes=%zu init_ns=%llu calls=%llu ns=%llu bound_shadow_calls=%llu bound_shadow_ns=%llu\\n",
        ordinary_raw_stamp,d->raw_size,d->raw_init_ns,d->raw_calls,d->raw_ns,d->raw_bound_shadow_calls,d->raw_bound_shadow_ns);
    pr_info("DIRECT_BOUND_SUMMARY ''')
    p.write_text(s)
    return {'baseline':origin,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.rglob('*'))if p.is_file()}}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))
