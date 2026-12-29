#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""One typed metadata transaction owner; existing ordinary checked sink untouched."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('cost',HERE.parent/'standard-ordinary-cost'/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)

def stage(out):
    origin=base.stage(out)
    def sub(name,old,new):
        p=out/name;s=p.read_text();assert s.count(old)==1,(name,old[:120],s.count(old));p.write_text(s.replace(old,new))
    def append(name,src):
        p=out/name;p.write_text(p.read_text()+'\n'+(HERE/src).read_text())
    append('direct_native/lib.rs','guard_patch.rs')
    append('direct_native/capture.rs','txn.rs')
    append('direct_local_ffi.rs','txn_ffi.rs')
    sub('direct_native/lib.rs','            let clean=next_guard(&seed,&dirty,&dirty,true).unwrap();', '''            let clean=next_guard(&seed,&dirty,&dirty,true).unwrap();
            let mut out=[0u8;GROUP];
            proof.next_into(&seed,&seed,&seed,false,&mut out).unwrap();assert_eq!(out,dirty);
            proof.next_into(&seed,&dirty,&dirty,true,&mut out).unwrap();assert_eq!(out,clean);
            for tag in [1,2,65533,65534]{
                let mut start=seed;w16(&mut start,3*RECORD+u,tag);
                for at in [3*RECORD+510,3*RECORD+1022]{w16(&mut start,at,tag);}
                let old=next_guard(&seed,&start,&start,false).unwrap();
                proof.next_into(&seed,&start,&start,false,&mut out).unwrap();assert_eq!(old,out);
            }''')
    sub('direct_native/lib.rs','                    assert!(proof.check(&seed,base,&changed,flag).is_err());', '''                    assert!(proof.check(&seed,base,&changed,flag).is_err());
                    let mut out=[0;GROUP];let result=proof.next_into(&seed,&changed,&changed,flag,&mut out);
                    let reference=next_guard(&seed,&changed,&changed,flag);
                    assert_eq!(result.is_ok(),reference.is_ok());
                    if let Ok(expected)=reference{assert_eq!(out,expected,"mutable raw guard transition {i}");}
                    assert!(proof.next_into(&seed,base,&changed,flag,&mut out).is_err());''')
    k='direct_writer_kernel.h';s='standard_kernel.h'
    sub(k,'module_param(ordinary_compiled_stamp,bool,0400);','''module_param(ordinary_compiled_stamp,bool,0400);
static bool ordinary_native_meta_txn;
module_param(ordinary_native_meta_txn,bool,0400);
struct direct_native_meta_view {const struct direct_meta_delta *pair;const u8 *before;};
extern size_t rntfs_native_meta_txn_size(void);
extern int rntfs_native_meta_txn_init(const u8 *,const u8 *,size_t,const u64 *,const struct direct_read_span *,size_t,
    const struct direct_read_span *,size_t,const void *,size_t,void *,size_t,void *,size_t);
extern int rntfs_native_meta_txn_prepare(const u8 *,const u8 *,size_t,void *,size_t,u32,u64,struct direct_native_meta_view *);
extern int rntfs_native_meta_txn_commit(u8 *,size_t,void *,size_t,u32);
extern u32 rntfs_native_meta_txn_poison(void *,size_t);
extern u32 rntfs_native_meta_txn_state(void *,size_t);''')
    sub(k,'    struct direct_meta_delta *pair,*shadow_pair;', '''    /* The only mutable C candidate is the old reference path. Typed mode
     * borrows a const predecessor/successor view from its Rust owner. */
    const struct direct_meta_delta *pair;
    struct direct_meta_delta *legacy_pair,*shadow_pair;
    const u8 *native_before;void *native_txn;size_t native_size;
    bool native_ready;
    u64 native_init_ns,native_prepare_ns,native_prepares,native_commits,native_aborts,native_shadows,native_shadow_ns;''')
    sub(k,'kvfree(d->pair);kvfree(d->shadow_pair);','kvfree(d->legacy_pair);kvfree(d->native_txn);kvfree(d->shadow_pair);')
    sub(k,'    d->candidate=kvzalloc(d->ws,GFP_NOFS);d->future=kvzalloc(d->fs,GFP_NOFS);\n    d->pair=kvcalloc(2,sizeof(*d->pair),GFP_NOFS);d->scratch=kmalloc(B,GFP_NOFS);', '''    d->candidate=kvzalloc(d->ws,GFP_NOFS);
    if(!ordinary_native_meta_txn||direct_locator_shadow)d->future=kvzalloc(d->fs,GFP_NOFS);
    if(!ordinary_native_meta_txn){d->legacy_pair=kvcalloc(2,sizeof(*d->legacy_pair),GFP_NOFS);d->pair=d->legacy_pair;}
    d->scratch=kmalloc(B,GFP_NOFS);''')
    sub(k,'''    if(!d->live||!d->plan||!d->candidate||!d->future||!d->pair||!d->scratch||!initial||!d->locator||
       (direct_locator_shadow&&!d->shadow_pair))goto out;''','''    if(!d->live||!d->plan||!d->candidate||!d->scratch||!initial||!d->locator||
       (!ordinary_native_meta_txn&&!d->legacy_pair)||
       ((!ordinary_native_meta_txn||direct_locator_shadow)&&!d->future)||
       (direct_locator_shadow&&!d->shadow_pair))goto out;''')
    sub(k,'    if(ordinary_bound_prepare){\n        if(!d->ordinary_count||!d->locator_ready)', '''    if(ordinary_native_meta_txn){
        size_t stamp_size=rntfs_stamp_size();void *stamp;
        d->native_size=rntfs_native_meta_txn_size();
        if(!d->native_size||d->native_size>32768||!stamp_size||stamp_size>16384){rc=-EOPNOTSUPP;goto out;}
        d->native_txn=kvzalloc(d->native_size,GFP_NOFS);stamp=kvzalloc(stamp_size,GFP_NOFS);
        if(!d->native_txn||!stamp){kvfree(stamp);rc=-ENOMEM;goto out;}
        t0=ktime_get_ns();
        rc=rntfs_native_meta_txn_init(direct_seed,d->live,d->len,d->ids,d->plan,d->count,d->ordinary_scope,d->ordinary_count,
            d->locator,d->ls,stamp,stamp_size,d->native_txn,d->native_size);
        d->native_init_ns=ktime_get_ns()-t0;kvfree(stamp);if(rc)goto out;
        d->native_ready=true;
        /* Locator copied into bound proof. Only old FULL decoded shadow
         * needs candidate/future work after mount; no stale borrowed refs. */
        kvfree(d->locator);d->locator=NULL;
        if(!direct_locator_shadow){kvfree(d->candidate);d->candidate=NULL;}
    }else if(ordinary_bound_prepare){
        if(!d->ordinary_count||!d->locator_ready)''')
    sub(s,'    if(ordinary_cold_policy>2||(ordinary_cold_policy&&!ordinary_scatter_epochs))return -EOPNOTSUPP;', '''    if(ordinary_native_meta_txn&&(!ordinary_scatter_epochs||!ordinary_compiled_stamp||!ordinary_meta_wave||!ordinary_pair_writeback))return -EOPNOTSUPP;
    if(ordinary_cold_policy>2||(ordinary_cold_policy&&!ordinary_scatter_epochs))return -EOPNOTSUPP;''')
    # Redirect legacy outputs to the explicitly mutable old buffer while
    # preserving all legacy checks. The typed branch never aliases it.
    p=out/k;s0=p.read_text();start=s0.index('static int direct_prepare(');stop=s0.index('static int direct_delta_bounds(',start)
    fn=s0[start:stop]
    for old in [',ticks,d->pair);',',d->ws,d->pair);',',d->fs,d->pair);']:
        fn=fn.replace(old,old.replace('d->pair','d->legacy_pair'))
    # Ensure no mutable output accidentally receives the const view.
    assert 'ticks,d->pair)' not in fn and 'd->ws,d->pair)' not in fn and 'd->fs,d->pair)' not in fn
    assert fn.count('    if(phase==DIRECT_TIMES){')==2
    fn=fn.replace('    if(!d||d->prepared||(phase==DIRECT_DIRTY?d->dirty:!d->dirty))return -EUCLEAN;', '''    if(!d||d->prepared||(phase==DIRECT_DIRTY?d->dirty:!d->dirty)){direct_native_meta_abort(d);return -EUCLEAN;}''')
    fn=fn.replace('    if(phase==DIRECT_TIMES){', '''    if(ordinary_native_meta_txn){
        rc=direct_native_meta_prepare(d,phase,ticks);if(rc)goto fail;
    }else if(phase==DIRECT_TIMES){''',1)
    prefix,tail=fn.rsplit('    if(phase==DIRECT_TIMES){',1)
    tail=tail.replace('return -EUCLEAN;', '{rc=-EUCLEAN;goto fail;}').replace('rc=direct_projection_preserves(d);if(rc)return rc;','rc=direct_projection_preserves(d);if(rc)goto fail;')
    assert tail.endswith('}return 0;\n}\n')
    tail=tail[:-2]+'''fail:
    direct_native_meta_abort(d);return rc;
}
'''
    fn=prefix+'    if(phase==DIRECT_TIMES){'+tail
    helpers='''/* No change to device transport or I/O order: one immutable Rust-owned
 * two-page predecessor/successor view drives the same exact checks. */
static void direct_native_meta_abort(struct direct_state *d)
{
    if(!d||!d->native_ready)return;
    if(rntfs_native_meta_txn_poison(d->native_txn,d->native_size)==2)d->native_aborts++;
    d->pair=NULL;d->native_before=NULL;d->prepared=false;
}
static int direct_native_meta_prepare(struct direct_state *d,enum direct_phase phase,u64 ticks)
{
    struct direct_native_meta_view v={};u64 t0=ktime_get_ns();int rc;
    if(!d->native_ready||d->pair||d->native_before)return -EUCLEAN;
    rc=rntfs_native_meta_txn_prepare(direct_seed,d->live,d->len,d->native_txn,d->native_size,phase,ticks,&v);
    d->native_prepare_ns+=ktime_get_ns()-t0;if(rc)return rc;
    d->native_prepares++;
    if(!v.pair||!v.before)return -EUCLEAN;
    d->pair=v.pair;d->native_before=v.before;
    if(phase==DIRECT_TIMES){d->local_calls++;d->local_ns+=ktime_get_ns()-t0;}
    if(direct_locator_shadow){
        t0=ktime_get_ns();
        rc=rntfs_direct_prepare_pair(direct_seed,d->live,d->len,d->ids,d->plan,d->count,phase,ticks,
            d->candidate,d->ws,d->future,d->fs,d->shadow_pair);
        d->native_shadow_ns+=ktime_get_ns()-t0;if(rc)return rc;
        if(memcmp(d->pair,d->shadow_pair,2*sizeof(*d->pair)))return -EUCLEAN;
        d->native_shadows++;
        if(phase==DIRECT_TIMES){d->shadow_calls++;d->shadow_ns+=ktime_get_ns()-t0;}
    }
    return 0;
}
static const u8 *direct_predecessor(const struct direct_state *d,const struct direct_meta_delta *p)
{
    if(!d->native_ready)return d->live+p->offset;
    if(!d->native_before||!d->pair)return NULL;
    if(p==d->pair)return d->native_before;
    if(p==d->pair+1)return d->native_before+B;
    return NULL;
}
static bool direct_predecessor_matches(const struct direct_state *d,const struct direct_meta_delta *p,const u8 *actual)
{
    const u8 *expected=direct_predecessor(d,p);
    return expected&&!memcmp(actual,expected,B);
}
'''
    p.write_text(s0[:start]+helpers+fn+s0[stop:])
    # Keep every existing actual pre/post comparison, but their old image
    # comes from the explicit transaction's exact immutable predecessor.
    sub(k,'census_bh_ok(sb,f,bh,index)&&!memcmp(bh->b_data,d->live+p->offset,B)',
        'census_bh_ok(sb,f,bh,index)&&direct_predecessor_matches(d,p,bh->b_data)')
    sub(k,'       !memcmp(bh->b_data,successor?p->after:d->live+p->offset,B)){',
        '       (successor?!memcmp(bh->b_data,p->after,B):direct_predecessor_matches(d,p,bh->b_data))){')
    sub(k,'memcmp(q->bh->b_data,d->live+q->p->offset,B)){rc=-EUCLEAN;goto release;}',
        '!direct_predecessor_matches(d,q->p,q->bh->b_data)){rc=-EUCLEAN;goto release;}')
    sub(k,'    if(!d||!d->prepared||d->phase!=phase)return -EUCLEAN;','    if(!d||!d->prepared||d->phase!=phase){direct_native_meta_abort(d);return -EUCLEAN;}')
    sub(k,'        rc=direct_scalar_equal(sb,p->physical,d->live+p->offset,B,d->scratch,&st);', '''        const u8 *old=direct_predecessor(d,p);
        if(!old||(d->native_ready&&memcmp(d->live+p->offset,old,B))){rc=-EUCLEAN;goto out;}
        rc=direct_scalar_equal(sb,p->physical,old,B,d->scratch,&st);''')
    sub(k,'    for(i=0;i<2;i++)memcpy(d->live+d->pair[i].offset,d->pair[i].after,B);', '''    if(d->native_ready){
        /* This is the only typed path expected-cohort publication. It
         * validates both captured predecessors before advancing either. */
        rc=rntfs_native_meta_txn_commit(d->live,d->len,d->native_txn,d->native_size,phase);if(rc)goto out;
        d->native_commits++;d->pair=NULL;d->native_before=NULL;
    }else for(i=0;i<2;i++)memcpy(d->live+d->pair[i].offset,d->pair[i].after,B);''')
    sub(k,'out:\n    d->prepared=false;{','out:\n    if(rc)direct_native_meta_abort(d);\n    d->prepared=false;{')
    sub(s,'    mnt->standard_admitted=NULL;\n    if(rc)return rc;','    mnt->standard_admitted=NULL;\n    if(rc){direct_native_meta_abort(d);return rc;}')
    sub(s,'    if(rc){rntfs_latch_write_failed_locked(mnt);pr_err("DIRECT_UNCLEAN_SHUTDOWN=%d\\n",rc);}',
        '    if(rc){direct_native_meta_abort(mnt->direct_state);rntfs_latch_write_failed_locked(mnt);pr_err("DIRECT_UNCLEAN_SHUTDOWN=%d\\n",rc);}')
    sub(k,'    if(!d)return;\n    pr_info("DIRECT_COMPILED_SUMMARY ','''    if(!d)return;
    {
        size_t resident=(d->candidate?d->ws:0)+(d->future?d->fs:0)+(d->locator?d->ls:0)+
            (d->legacy_pair?2*sizeof(*d->legacy_pair):0)+(d->shadow_pair?2*sizeof(*d->shadow_pair):0)+
            (d->native_txn?d->native_size:0)+(d->bound?d->bound_size:0)+(d->stamp?d->stamp_size:0)+
            (d->raw_stamp?d->raw_size:0)+(d->compiled_stamp?d->compiled_size:0);
        size_t legacy=d->ws+d->fs+d->ls+2*sizeof(*d->legacy_pair)+rntfs_bound_size()+rntfs_stamp_size()+
            rntfs_raw_stamp_size()+rntfs_compiled_stamp_size()+(direct_locator_shadow?2*sizeof(*d->shadow_pair):0);
        pr_info("DIRECT_NATIVE_META_SUMMARY enabled=%u state=%u prepares=%llu commits=%llu aborts=%llu shadows=%llu init_ns=%llu prepare_ns=%llu shadow_ns=%llu resident=%zu legacy=%zu engine=%zu candidate=%u future=%u locator=%u legacy_pair=%u old_proofs=%u\\n",
            ordinary_native_meta_txn,d->native_ready?rntfs_native_meta_txn_state(d->native_txn,d->native_size):0,
            d->native_prepares,d->native_commits,d->native_aborts,d->native_shadows,d->native_init_ns,d->native_prepare_ns,
            d->native_shadow_ns,resident,legacy,d->native_size,!!d->candidate,!!d->future,!!d->locator,!!d->legacy_pair,
            !!d->bound||!!d->stamp||!!d->raw_stamp||!!d->compiled_stamp);
    }
    pr_info("DIRECT_COMPILED_SUMMARY ''')
    return {'baseline':origin,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.rglob('*')) if p.is_file()}}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))
