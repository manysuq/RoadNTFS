#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate exact selected-locator candidate of #85 Direct Standard."""
import argparse,hashlib,importlib.util,json,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('writer85',HERE.parent/'standard-direct-writer'/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    origin=base.stage(out)
    def sub(name,old,new,n=1):
        p=out/name;s=p.read_text();assert s.count(old)==n,(name,old[:90],s.count(old),n);p.write_text(s.replace(old,new))
    c='direct_writer_kernel.h'
    sub(c,'enum direct_phase {DIRECT_DIRTY=0,DIRECT_TIMES=1,DIRECT_CLEAN=2};',
        '''enum direct_phase {DIRECT_DIRTY=0,DIRECT_TIMES=1,DIRECT_CLEAN=2};
static bool direct_locator_shadow;
module_param(direct_locator_shadow,bool,0400);''')
    sub(c,'    struct direct_meta_delta *pair;',
        '''    struct direct_meta_delta *pair,*shadow_pair;
    void *locator;size_t ls;bool locator_ready;
    u64 locator_ns,local_ns,local_calls,shadow_ns,shadow_calls;''')
    sub(c,'extern size_t rntfs_direct_candidate_size(void);',
        '''extern size_t rntfs_direct_candidate_size(void);
extern size_t rntfs_direct_locator_size(void);
extern int rntfs_direct_locator_bind(const u8 *,const u8 *,size_t,const u64 *,void *,size_t,void *,size_t,u64 *);
extern int rntfs_direct_prepare_local(const u8 *,const u8 *,size_t,const u64 *,const struct direct_read_span *,size_t,
    const void *,size_t,u64,void *,size_t,struct direct_meta_delta *);''')
    sub(c,'    kvfree(d->pair);kfree(d->scratch);kvfree(d);mnt->direct_state=NULL;',
        '    kvfree(d->pair);kvfree(d->shadow_pair);kvfree(d->locator);kfree(d->scratch);kvfree(d);mnt->direct_state=NULL;')
    sub(c,'    u64 report[12]={},start=ktime_get_ns();u8 digest[SHA256_DIGEST_SIZE];',
        '    u64 report[12]={},loc[8]={},start=ktime_get_ns(),t0;u8 digest[SHA256_DIGEST_SIZE];')
    sub(c,'    d->ws=rntfs_direct_candidate_size();d->fs=rntfs_direct_future_size();',
        '    d->ws=rntfs_direct_candidate_size();d->fs=rntfs_direct_future_size();d->ls=rntfs_direct_locator_size();')
    sub(c,'!d->fs||d->fs>8192)return -EOPNOTSUPP;',
        '!d->fs||d->fs>8192||!d->ls||d->ls>1024)return -EOPNOTSUPP;')
    sub(c,'    initial=kvzalloc(initial_ws,GFP_NOFS);',
        '''    d->locator=kvzalloc(d->ls,GFP_NOFS);
    if(direct_locator_shadow)d->shadow_pair=kvcalloc(2,sizeof(*d->pair),GFP_NOFS);
    initial=kvzalloc(initial_ws,GFP_NOFS);''')
    sub(c,'if(!d->live||!d->plan||!d->candidate||!d->future||!d->pair||!d->scratch||!initial)goto out;',
        '''if(!d->live||!d->plan||!d->candidate||!d->future||!d->pair||!d->scratch||!initial||!d->locator||
       (direct_locator_shadow&&!d->shadow_pair))goto out;''')
    sub(c,'    rc=direct_cross_pin(mnt,d);if(rc)goto out;',
        '''    rc=direct_cross_pin(mnt,d);if(rc)goto out;
    // Once per fully admitted current mount, NOT from arbitrary raw media.
    // The returned opaque immutable locator contains no borrowed refs.
    t0=ktime_get_ns();
    rc=rntfs_direct_locator_bind(direct_seed,d->live,d->len,d->ids,d->candidate,d->ws,d->locator,d->ls,loc);
    d->locator_ns=ktime_get_ns()-t0;if(rc)goto out;
    d->locator_ready=true;
    pr_info("DIRECT_LOCATOR node=%llu lcn=%llu dup=%llu si=%llu fn_dup=%llu keys=%llu index=%llu depth=%llu bytes=%zu ns=%llu\\n",
        loc[0],loc[1],loc[2],loc[3],loc[4],loc[5],loc[6],loc[7],d->ls,d->locator_ns);''')
    sub(c,'''    rc=rntfs_direct_prepare_pair(direct_seed,d->live,d->len,d->ids,d->plan,d->count,phase,ticks,
        d->candidate,d->ws,d->future,d->fs,d->pair);if(rc)return rc;''',
        '''    if(phase==DIRECT_TIMES){
        u64 t0=ktime_get_ns();
        if(!d->locator_ready)return -EUCLEAN;
        rc=rntfs_direct_prepare_local(direct_seed,d->live,d->len,d->ids,d->plan,d->count,d->locator,d->ls,ticks,
            d->candidate,d->ws,d->pair);
        d->local_ns+=ktime_get_ns()-t0;if(rc)return rc;d->local_calls++;
        if(direct_locator_shadow){
            // Exact old full tree + independent future re-admission
            // against the same immutable current expected snapshot.
            // Compare all ABI coordinates and both entire groups BEFORE
            // DATA or metadata publication. A disagreement refuses write.
            t0=ktime_get_ns();static_assert(sizeof(struct direct_meta_delta)==4112);
            rc=rntfs_direct_prepare_pair(direct_seed,d->live,d->len,d->ids,d->plan,d->count,phase,ticks,
                d->candidate,d->ws,d->future,d->fs,d->shadow_pair);
            d->shadow_ns+=ktime_get_ns()-t0;if(rc)return rc;
            if(memcmp(d->pair,d->shadow_pair,2*sizeof(*d->pair)))return -EUCLEAN;
            d->shadow_calls++;
        }
    }else{
        rc=rntfs_direct_prepare_pair(direct_seed,d->live,d->len,d->ids,d->plan,d->count,phase,ticks,
            d->candidate,d->ws,d->future,d->fs,d->pair);if(rc)return rc;
    }''')
    sub(c,'        d->batches,d->prepare_ns,d->metadata_ns,d->metadata_pages,d->metadata_flushes,d->guards);',
        '''        d->batches,d->prepare_ns,d->metadata_ns,d->metadata_pages,d->metadata_flushes,d->guards);
    pr_info("DIRECT_LOCATOR_SUMMARY locator_ns=%llu local_calls=%llu local_ns=%llu shadow_calls=%llu shadow_ns=%llu shadow=%u\\n",
        d->locator_ns,d->local_calls,d->local_ns,d->shadow_calls,d->shadow_ns,direct_locator_shadow);''')
    shutil.copyfile(HERE/'direct_local_ffi.rs',out/'direct_local_ffi.rs')
    p=out/'parser.rs';p.write_text(p.read_text()+'\nmod direct_local_ffi;\n')
    return {'baseline':origin,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.rglob('*'))if p.is_file()}}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))

