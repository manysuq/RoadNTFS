#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate compiled raw guard and selected INDX stamp; unchanged DATA and transport."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('wave',HERE.parent/'standard-coherent-wave'/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    origin=base.stage(out)
    for dst,src in [('direct_native/lib.rs','guard.rs'),('direct_native/parent.rs','index.rs'),('direct_native/capture.rs','capture.rs'),('direct_local_ffi.rs','ffi.rs')]:
        p=out/dst;p.write_text(p.read_text()+'\n'+(HERE/src).read_text())
    p=out/'direct_writer_kernel.h';s=p.read_text()
    def sub(a,b):
        nonlocal s
        assert s.count(a)==1,(a[:120],s.count(a));s=s.replace(a,b)
    sub('module_param(ordinary_meta_wave,bool,0400);','''module_param(ordinary_meta_wave,bool,0400);
static bool ordinary_compiled_stamp;
module_param(ordinary_compiled_stamp,bool,0400);''')
    sub('    void *raw_stamp;size_t raw_size;bool raw_ready;','''    void *raw_stamp;size_t raw_size;bool raw_ready;
    void *compiled_stamp;size_t compiled_size;bool compiled_ready;
    u64 compiled_init_ns,compiled_calls,compiled_ns,compiled_raw_shadow_calls,compiled_raw_shadow_ns;''')
    sub('extern size_t rntfs_raw_stamp_size(void);','''extern size_t rntfs_raw_stamp_size(void);
extern size_t rntfs_compiled_stamp_size(void);
extern int rntfs_compiled_stamp_init(const u8 *,const u8 *,size_t,const void *,size_t,void *,size_t,const void *,size_t,void *,size_t);
extern int rntfs_compiled_stamp_prepare(const u8 *,const u8 *,size_t,const void *,size_t,const void *,size_t,const void *,size_t,u64,struct direct_meta_delta *);''')
    sub('    kvfree(d->raw_stamp);kvfree(d->bound);kvfree(d->stamp);','    kvfree(d->compiled_stamp);kvfree(d->raw_stamp);kvfree(d->bound);kvfree(d->stamp);')
    sub('||(ordinary_meta_wave&&!ordinary_pair_writeback))return -EOPNOTSUPP;',
        '||(ordinary_meta_wave&&!ordinary_pair_writeback)||(ordinary_compiled_stamp&&!ordinary_raw_stamp))return -EOPNOTSUPP;')
    sub('            d->raw_ready=true;d->raw_init_ns=ktime_get_ns()-t0;','''            d->raw_ready=true;d->raw_init_ns=ktime_get_ns()-t0;
            if(ordinary_compiled_stamp){
                t0=ktime_get_ns();d->compiled_size=rntfs_compiled_stamp_size();
                if(!d->compiled_size||d->compiled_size>4096){rc=-EOPNOTSUPP;goto out;}
                d->compiled_stamp=kvzalloc(d->compiled_size,GFP_NOFS);
                if(!d->compiled_stamp){rc=-ENOMEM;goto out;}
                rc=rntfs_compiled_stamp_init(direct_seed,d->live,d->len,d->bound,d->bound_size,d->stamp,d->stamp_size,
                    d->raw_stamp,d->raw_size,d->compiled_stamp,d->compiled_size);
                if(rc)goto out;
                d->compiled_ready=true;d->compiled_init_ns=ktime_get_ns()-t0;
            }''')
    sub('''                rc=rntfs_raw_stamp_prepare(direct_seed,d->live,d->len,d->bound,d->bound_size,d->stamp,d->stamp_size,
                                           d->raw_stamp,d->raw_size,ticks,d->pair);''','''                if(ordinary_compiled_stamp){
                    if(!d->compiled_ready)return -EUCLEAN;
                    rc=rntfs_compiled_stamp_prepare(direct_seed,d->live,d->len,d->bound,d->bound_size,
                        d->raw_stamp,d->raw_size,d->compiled_stamp,d->compiled_size,ticks,d->pair);
                    d->compiled_ns+=ktime_get_ns()-t0;if(!rc)d->compiled_calls++;
                }else rc=rntfs_raw_stamp_prepare(direct_seed,d->live,d->len,d->bound,d->bound_size,d->stamp,d->stamp_size,
                                           d->raw_stamp,d->raw_size,ticks,d->pair);''')
    sub('        if(ordinary_raw_stamp&&direct_locator_shadow){','''        if(ordinary_compiled_stamp&&direct_locator_shadow){
            t0=ktime_get_ns();
            rc=rntfs_raw_stamp_prepare(direct_seed,d->live,d->len,d->bound,d->bound_size,d->stamp,d->stamp_size,
                d->raw_stamp,d->raw_size,ticks,d->shadow_pair);
            d->compiled_raw_shadow_ns+=ktime_get_ns()-t0;if(rc)return rc;
            if(memcmp(d->pair,d->shadow_pair,2*sizeof(*d->pair)))return -EUCLEAN;
            d->compiled_raw_shadow_calls++;
        }
        if(ordinary_raw_stamp&&direct_locator_shadow){''')
    sub('    pr_info("DIRECT_WAVE_SUMMARY ','''    pr_info("DIRECT_COMPILED_SUMMARY enabled=%u bytes=%zu init_ns=%llu calls=%llu ns=%llu raw_shadow_calls=%llu raw_shadow_ns=%llu\\n",
        ordinary_compiled_stamp,d->compiled_size,d->compiled_init_ns,d->compiled_calls,d->compiled_ns,
        d->compiled_raw_shadow_calls,d->compiled_raw_shadow_ns);
    pr_info("DIRECT_WAVE_SUMMARY ''')
    p.write_text(s)
    return {'baseline':origin,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.rglob('*'))if p.is_file()}}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))
