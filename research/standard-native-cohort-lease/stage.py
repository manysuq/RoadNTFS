#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Transfer expected cohort ownership, replace copied predecessor with a const lease."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('txn',HERE.parent/'standard-native-meta-txn'/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)

def stage(out):
    origin=base.stage(out)
    def sub(name,old,new):
        p=out/name;s=p.read_text();assert s.count(old)==1,(name,old[:120],s.count(old));p.write_text(s.replace(old,new))
    def append(name,src):
        p=out/name;p.write_text(p.read_text()+'\n'+(HERE/src).read_text())
    append('direct_native/capture.rs','owner.rs');append('direct_local_ffi.rs','owner_ffi.rs')
    k='direct_writer_kernel.h';s='standard_kernel.h'
    sub(k,'module_param(ordinary_native_meta_txn,bool,0400);','''module_param(ordinary_native_meta_txn,bool,0400);
static bool ordinary_owned_cohort;
module_param(ordinary_owned_cohort,bool,0400);
struct direct_owned_cohort_view {const struct direct_meta_delta *pair;const u8 *before[2];u64 token;};
extern size_t rntfs_owned_cohort_size(void);
extern int rntfs_owned_cohort_init(const u8 *,u8 *,size_t,const u64 *,const struct direct_read_span *,size_t,
    const struct direct_read_span *,size_t,const void *,size_t,void *,size_t,void *,size_t);
extern int rntfs_owned_cohort_prepare(const u8 *,size_t,void *,size_t,u32,u64,struct direct_owned_cohort_view *);
extern int rntfs_owned_cohort_commit(void *,size_t,u32,u64);
extern u32 rntfs_owned_cohort_poison(void *,size_t);
extern u32 rntfs_owned_cohort_state(void *,size_t);
extern u8 *rntfs_owned_cohort_release(void *,size_t);''')
    sub(k,'    u8 *live,*scratch;', '''    /* All expected-current readers have a const view. Only the legacy
     * modes keep an editable C alias after mount. Owned mode transfers the
     * unique mutation/lifetime right and consumes release on teardown. */
    const u8 *live;u8 *edit_live,*scratch;''')
    sub(k,'    bool native_ready;', '''    bool native_ready,owned_ready;
    const u8 *owned_before[2];u64 owned_token;
    /* Explicit FULL diagnostic shadow: separate cohort and old exact
     * before-copy engine, never an editable alias of the owned cohort. */
    u8 *owned_shadow_live;void *owned_shadow_txn;size_t owned_shadow_size;
    bool owned_shadow_ready;
    const struct direct_meta_delta *owned_shadow_pair;const u8 *owned_shadow_before;
    u64 owned_shadow_prepares,owned_shadow_commits,owned_shadow_checks;''')
    sub(k,'    kvfree(d->live);kvfree(d->plan);', '''    if(d->owned_ready){
        u8 *released=rntfs_owned_cohort_release(d->native_txn,d->native_size);
        if(!WARN_ON_ONCE(!released||released!=d->live))kvfree(released);
        d->live=NULL;d->owned_ready=false;
    }else kvfree(d->live);
    d->edit_live=NULL;
    kvfree(d->owned_shadow_txn);kvfree(d->owned_shadow_live);
    kvfree(d->plan);''')
    sub(k,'    size_t initial_ws=rntfs_direct_workspace_size();void *initial=NULL;int rc=-ENOMEM;',
        '    size_t initial_ws=rntfs_direct_workspace_size();void *initial=NULL;u8 *capture_live=NULL;int rc=-ENOMEM;')
    sub(k,'    d->live=kvmalloc(d->len,GFP_NOFS);d->plan=kvcalloc(d->plan_cap,sizeof(*d->plan),GFP_NOFS);',
        '''    capture_live=kvmalloc(d->len,GFP_NOFS);d->live=capture_live;
    if(!ordinary_owned_cohort)d->edit_live=capture_live;
    d->plan=kvcalloc(d->plan_cap,sizeof(*d->plan),GFP_NOFS);''')
    sub(k,'rntfs_direct_capture_verify(sb,direct_seed,direct_pin,d->len,d->live,d->ids,','rntfs_direct_capture_verify(sb,direct_seed,direct_pin,d->len,capture_live,d->ids,')
    sub(k,'        d->native_size=rntfs_native_meta_txn_size();','        d->native_size=ordinary_owned_cohort?rntfs_owned_cohort_size():rntfs_native_meta_txn_size();')
    sub(k,'''        rc=rntfs_native_meta_txn_init(direct_seed,d->live,d->len,d->ids,d->plan,d->count,d->ordinary_scope,d->ordinary_count,
            d->locator,d->ls,stamp,stamp_size,d->native_txn,d->native_size);
        d->native_init_ns=ktime_get_ns()-t0;kvfree(stamp);if(rc)goto out;
        d->native_ready=true;''','''        if(ordinary_owned_cohort){
            rc=rntfs_owned_cohort_init(direct_seed,capture_live,d->len,d->ids,d->plan,d->count,d->ordinary_scope,d->ordinary_count,
                d->locator,d->ls,stamp,stamp_size,d->native_txn,d->native_size);
            if(!rc){
                d->owned_ready=true;capture_live=NULL; /* ownership transferred */
                if(direct_locator_shadow){
                    d->owned_shadow_size=rntfs_native_meta_txn_size();
                    if(!d->owned_shadow_size||d->owned_shadow_size>32768){rc=-EOPNOTSUPP;}
                    else{
                        d->owned_shadow_live=kvmalloc(d->len,GFP_NOFS);
                        d->owned_shadow_txn=kvzalloc(d->owned_shadow_size,GFP_NOFS);
                        if(!d->owned_shadow_live||!d->owned_shadow_txn)rc=-ENOMEM;
                        else{
                            memcpy(d->owned_shadow_live,d->live,d->len);
                            rc=rntfs_native_meta_txn_init(direct_seed,d->owned_shadow_live,d->len,d->ids,d->plan,d->count,
                                d->ordinary_scope,d->ordinary_count,d->locator,d->ls,stamp,stamp_size,
                                d->owned_shadow_txn,d->owned_shadow_size);
                            if(!rc)d->owned_shadow_ready=true;
                        }
                    }
                }
            }
        }else rc=rntfs_native_meta_txn_init(direct_seed,d->live,d->len,d->ids,d->plan,d->count,d->ordinary_scope,d->ordinary_count,
            d->locator,d->ls,stamp,stamp_size,d->native_txn,d->native_size);
        d->native_init_ns=ktime_get_ns()-t0;kvfree(stamp);if(rc)goto out;
        d->native_ready=true;''')
    sub(s,'    if(ordinary_native_meta_txn&&(!ordinary_scatter_epochs||!ordinary_compiled_stamp||!ordinary_meta_wave||!ordinary_pair_writeback))return -EOPNOTSUPP;',
        '''    if(ordinary_owned_cohort&&!ordinary_native_meta_txn)return -EOPNOTSUPP;
    if(ordinary_native_meta_txn&&(!ordinary_scatter_epochs||!ordinary_compiled_stamp||!ordinary_meta_wave||!ordinary_pair_writeback))return -EOPNOTSUPP;''')
    # Replace the native metadata adapter while keeping the legacy producer
    # and every validated physical I/O / completion / fence implementation.
    p=out/k;txt=p.read_text();start=txt.index('static void direct_native_meta_abort(');stop=txt.index('static bool direct_predecessor_matches(',start)
    txt=txt[:start]+'''static u32 direct_native_meta_state(const struct direct_state *d)
{
    if(!d->native_ready)return 0;
    return d->owned_ready?rntfs_owned_cohort_state(d->native_txn,d->native_size):rntfs_native_meta_txn_state(d->native_txn,d->native_size);
}
static void direct_owned_clear_view(struct direct_state *d)
{
    d->pair=NULL;d->native_before=NULL;
    d->owned_before[0]=NULL;d->owned_before[1]=NULL;d->owned_token=0;
    d->owned_shadow_pair=NULL;d->owned_shadow_before=NULL;
}
static void direct_native_meta_abort(struct direct_state *d)
{
    if(!d||!d->native_ready)return;
    if(d->owned_ready){
        if(rntfs_owned_cohort_poison(d->native_txn,d->native_size)==2)d->native_aborts++;
        if(d->owned_shadow_ready)rntfs_native_meta_txn_poison(d->owned_shadow_txn,d->owned_shadow_size);
    }else if(rntfs_native_meta_txn_poison(d->native_txn,d->native_size)==2)d->native_aborts++;
    direct_owned_clear_view(d);d->prepared=false;
}
/* The explicit diagnostic shadow checks an independent full expected
 * cohort plus the actual old before-copy snapshot and successor. */
static int direct_owned_shadow_equal(struct direct_state *d,bool pending)
{
    if(!direct_locator_shadow||!d->owned_ready)return 0;
    if(!d->owned_shadow_ready||!d->owned_shadow_live||memcmp(d->live,d->owned_shadow_live,d->len))return -EUCLEAN;
    if(pending&&(!d->pair||!d->owned_shadow_pair||!d->owned_before[0]||!d->owned_before[1]||!d->owned_shadow_before||
       memcmp(d->pair,d->owned_shadow_pair,2*sizeof(*d->pair))||
       memcmp(d->owned_before[0],d->owned_shadow_before,B)||memcmp(d->owned_before[1],d->owned_shadow_before+B,B)))return -EUCLEAN;
    d->owned_shadow_checks++;return 0;
}
static int direct_native_meta_prepare(struct direct_state *d,enum direct_phase phase,u64 ticks)
{
    struct direct_native_meta_view v={};u64 t0=ktime_get_ns();int rc;
    if(!d->native_ready||d->pair||d->native_before||d->owned_token||d->owned_before[0]||d->owned_before[1])return -EUCLEAN;
    if(d->owned_ready){
        struct direct_owned_cohort_view own={};
        if(d->edit_live)return -EUCLEAN;
        rc=rntfs_owned_cohort_prepare(direct_seed,d->len,d->native_txn,d->native_size,phase,ticks,&own);
        d->native_prepare_ns+=ktime_get_ns()-t0;if(rc)return rc;
        d->native_prepares++;
        if(!own.pair||!own.before[0]||!own.before[1]||!own.token)return -EUCLEAN;
        d->pair=own.pair;d->owned_before[0]=own.before[0];d->owned_before[1]=own.before[1];d->owned_token=own.token;
    }else{
        rc=rntfs_native_meta_txn_prepare(direct_seed,d->live,d->len,d->native_txn,d->native_size,phase,ticks,&v);
        d->native_prepare_ns+=ktime_get_ns()-t0;if(rc)return rc;
        d->native_prepares++;
        if(!v.pair||!v.before)return -EUCLEAN;
        d->pair=v.pair;d->native_before=v.before;
    }
    if(phase==DIRECT_TIMES){d->local_calls++;d->local_ns+=ktime_get_ns()-t0;}
    if(direct_locator_shadow){
        const u8 *reference_live=d->live;
        t0=ktime_get_ns();
        if(d->owned_ready){
            rc=direct_owned_shadow_equal(d,false);if(rc)return rc;
            rc=rntfs_native_meta_txn_prepare(direct_seed,d->owned_shadow_live,d->len,d->owned_shadow_txn,d->owned_shadow_size,phase,ticks,&v);
            if(rc)return rc;
            d->owned_shadow_prepares++;
            d->owned_shadow_pair=v.pair;d->owned_shadow_before=v.before;
            rc=direct_owned_shadow_equal(d,true);if(rc)return rc;
            reference_live=d->owned_shadow_live;
        }
        rc=rntfs_direct_prepare_pair(direct_seed,reference_live,d->len,d->ids,d->plan,d->count,phase,ticks,
            d->candidate,d->ws,d->future,d->fs,d->shadow_pair);
        d->native_shadow_ns+=ktime_get_ns()-t0;if(rc)return rc;
        if(memcmp(d->pair,d->shadow_pair,2*sizeof(*d->pair)))return -EUCLEAN;
        d->native_shadows++;
        if(phase==DIRECT_TIMES){d->shadow_calls++;d->shadow_ns+=ktime_get_ns()-t0;}
    }
    return 0;
}
static int direct_native_meta_publish(struct direct_state *d,enum direct_phase phase)
{
    int rc;
    if(d->owned_ready){
        u64 token=d->owned_token;
        if(!token||d->edit_live)return -EUCLEAN;
        rc=direct_owned_shadow_equal(d,true);if(rc)return rc;
        /* Retire all const before/after views before Rust's only mutable
         * access to its stable expected allocation. No queued IO retains
         * these pointers; the same completion/postimage/errseq checks ran. */
        direct_owned_clear_view(d);
        rc=rntfs_owned_cohort_commit(d->native_txn,d->native_size,phase,token);if(rc)return rc;
        if(direct_locator_shadow){
            rc=rntfs_native_meta_txn_commit(d->owned_shadow_live,d->len,d->owned_shadow_txn,d->owned_shadow_size,phase);
            if(rc)return rc;
            d->owned_shadow_commits++;
            rc=direct_owned_shadow_equal(d,false);if(rc)return rc;
        }
    }else{
        if(!d->edit_live||d->edit_live!=d->live)return -EUCLEAN;
        rc=rntfs_native_meta_txn_commit(d->edit_live,d->len,d->native_txn,d->native_size,phase);if(rc)return rc;
        direct_owned_clear_view(d);
    }
    d->native_commits++;return 0;
}
static const u8 *direct_predecessor(const struct direct_state *d,const struct direct_meta_delta *p)
{
    if(!d->native_ready)return d->live+p->offset;
    if(!d->pair)return NULL;
    if(d->owned_ready){
        if(!d->owned_token)return NULL;
        if(p==d->pair)return d->owned_before[0];
        if(p==d->pair+1)return d->owned_before[1];
        return NULL;
    }
    if(!d->native_before)return NULL;
    if(p==d->pair)return d->native_before;
    if(p==d->pair+1)return d->native_before+B;
    return NULL;
}
'''+txt[stop:];p.write_text(txt)
    sub(k,'    rc=direct_projection_preserves(d);if(rc)goto out;\n    // Compare every full predecessor before touching either page;',
        '''    rc=direct_projection_preserves(d);if(rc)goto out;
    rc=direct_owned_shadow_equal(d,true);if(rc)goto out;
    // Compare every full predecessor before touching either page;''')
    sub(k,'        if(!old||(d->native_ready&&memcmp(d->live+p->offset,old,B))){rc=-EUCLEAN;goto out;}',
        '''        if(!old||(d->owned_ready?(old!=d->live+p->offset):
           (d->native_ready&&memcmp(d->live+p->offset,old,B)))){rc=-EUCLEAN;goto out;}''')
    sub(k,'''    if(d->native_ready){
        /* This is the only typed path expected-cohort publication. It
         * validates both captured predecessors before advancing either. */
        rc=rntfs_native_meta_txn_commit(d->live,d->len,d->native_txn,d->native_size,phase);if(rc)goto out;
        d->native_commits++;d->pair=NULL;d->native_before=NULL;
    }else for(i=0;i<2;i++)memcpy(d->live+d->pair[i].offset,d->pair[i].after,B);''','''    if(d->native_ready){
        rc=direct_native_meta_publish(d,phase);if(rc)goto out;
    }else{
        if(!d->edit_live||d->edit_live!=d->live){rc=-EUCLEAN;goto out;}
        for(i=0;i<2;i++)memcpy(d->edit_live+d->pair[i].offset,d->pair[i].after,B);
    }''')
    sub(k,'(d->native_txn?d->native_size:0)+(d->bound?d->bound_size:0)',
        '(d->native_txn?d->native_size:0)+(d->owned_shadow_txn?d->owned_shadow_size:0)+(d->bound?d->bound_size:0)')
    sub(k,'ordinary_native_meta_txn,d->native_ready?rntfs_native_meta_txn_state(d->native_txn,d->native_size):0,',
        'ordinary_native_meta_txn,direct_native_meta_state(d),')
    sub(k,'            !!d->bound||!!d->stamp||!!d->raw_stamp||!!d->compiled_stamp);', '''            !!d->bound||!!d->stamp||!!d->raw_stamp||!!d->compiled_stamp);
        pr_info("DIRECT_OWNED_COHORT_SUMMARY enabled=%u state=%u token=%llu mutable_alias=%u owner_bytes=%zu copy_engine_bytes=%zu shadow_engine=%zu shadow_cohort=%zu copy_prepares=%llu copy_commits=%llu shadow_checks=%llu shadow_state=%u\\n",
            ordinary_owned_cohort,direct_native_meta_state(d),d->owned_token,!!d->edit_live,
            d->owned_ready?d->native_size:0,rntfs_native_meta_txn_size(),d->owned_shadow_txn?d->owned_shadow_size:0,
            d->owned_shadow_live?d->len:0,d->owned_shadow_prepares,d->owned_shadow_commits,d->owned_shadow_checks,
            d->owned_shadow_ready?rntfs_native_meta_txn_state(d->owned_shadow_txn,d->owned_shadow_size):0);''')
    return {'baseline':origin,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.rglob('*')) if p.is_file()}}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))
