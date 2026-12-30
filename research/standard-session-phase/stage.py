#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate diagnostic-only projection of the exact 8cb2386 baseline/fast stages."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
def load_stage(folder):
    spec=importlib.util.spec_from_file_location('pd_base_'+folder.replace('-','_'),H.parent/folder/'stage.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
def stage(out,fast):
    folder='standard-session-fast' if fast else 'standard-data-control-transport'
    expected=json.loads((H.parent/folder/('staged-sources.json' if fast else 'tested-sources.json')).read_text())['candidate']
    original=load_stage(folder).stage(out)['candidate'];assert original==expected,'prior stage source drift'
    def sub(n,a,b):
        p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    def edit(n,first,last,a,b,count=1):
        p=out/n;s=p.read_text();i=s.index(first);j=s.index(last,i+len(first));x=s[i:j]
        assert x.count(a)==count,(n,first,a[:90],x.count(a),count);p.write_text(s[:i]+x.replace(a,b)+s[j:])
    v='vfs.c';s='standard_kernel.h';k='guest_swap_kernel.h';q='session_kernel.h'
    # Counters never feed validation, locking, submit, completion, or acknowledgement.
    sub(v,'struct rntfs_sb {','''struct std_pd_stats {
    u64 m_pre,m_open,m_info,m_upcase,m_bind,m_journal,m_standard,m_setup,m_root,m_fill;
    u64 m_standard_alloc,m_home,m_derive,m_clean,m_log,m_control,m_census,m_session;
    u64 w_home,w_control,w_census,w_plan,w_gate,w_submit,w_fence,w_total,w_first,w_batches;
    u64 map_total,map_alloc,map_loop,map_native,map_native_calls,map_ffi,map_ffi_calls,map_validate,map_cert;
    u64 batch_ffi,batch_ffi_calls,typed_ffi,typed_ffi_calls,typed_total,typed_calls;
    u64 identity,identity_calls,bound,bound_calls,admit,admit_calls;
};
/* Timing-only stage, no timing result used as an admission input. */
#define STD_PD(m, field, target, expression) do { \\
    u64 pd_start=ktime_get_ns(); \\
    target=(expression); \\
    (m)->pd.field+=ktime_get_ns()-pd_start; \\
} while(0)
static u64 pd_probe_sum,pd_probe_min,pd_probe_wall;
static void pd_calibrate(void)
{
    size_t i;u64 whole=ktime_get_ns();
    pd_probe_min=U64_MAX;
    for(i=0;i<4096;i++){
        u64 t=ktime_get_ns(),d=ktime_get_ns()-t;
        pd_probe_sum+=d;if(d<pd_probe_min)pd_probe_min=d;
    }
    pd_probe_wall=ktime_get_ns()-whole;
}
struct rntfs_sb {
    struct std_pd_stats pd;''')
    sub(v,'static int __init rntfs_init(void) { int err=en_load();return err?err:register_filesystem(&rntfs_type); }',
          'static int __init rntfs_init(void) { int err=en_load();if(!err)pd_calibrate();return err?err:register_filesystem(&rntfs_type); }')
    fill='static int rntfs_fill_super(';end='static int rntfs_get_tree('
    ef=lambda a,b:edit(v,fill,end,a,b)
    ef('    opt->filled_super = true;','    u64 pd_fill_start=ktime_get_ns(),pd_mark;\n    opt->filled_super = true;')
    ef('rc = rntfs_open(sb, state, bdev_nr_bytes(sb->s_bdev), scratch, RNTFS_SCRATCH);',
       'mount->pd.m_pre=ktime_get_ns()-pd_fill_start;\n\tSTD_PD(mount,m_open,rc,rntfs_open(sb, state, bdev_nr_bytes(sb->s_bdev), scratch, RNTFS_SCRATCH));')
    ef('rc = rntfs_info(sb, state, 5, scratch, RNTFS_SCRATCH, &root_info);',
       'pd_mark=ktime_get_ns();\n\trc = rntfs_info(sb, state, 5, scratch, RNTFS_SCRATCH, &root_info);')
    ef('for (off = 0; off < UPCASE_BYTES; off += RNTFS_SCRATCH) {',
       'mount->pd.m_info=ktime_get_ns()-pd_mark;pd_mark=ktime_get_ns();\n\tfor (off = 0; off < UPCASE_BYTES; off += RNTFS_SCRATCH) {')
    ef('mount->parser = state;','mount->pd.m_upcase=ktime_get_ns()-pd_mark;\n\tmount->parser = state;')
    ef('rc=en_native_bind(sb,&root_info);if(rc)goto fail;','STD_PD(mount,m_bind,rc,en_native_bind(sb,&root_info));if(rc)goto fail;')
    ef('rc = rntfs_setup_journal(sb, mount, fc->fs_private);','STD_PD(mount,m_journal,rc,rntfs_setup_journal(sb, mount, fc->fs_private));')
    ef('rc=standard_mount(sb);if(rc)goto fail;','STD_PD(mount,m_standard,rc,standard_mount(sb));if(rc)goto fail;')
    ef('rc=standard_setup(sb);if(rc)goto fail;','STD_PD(mount,m_setup,rc,standard_setup(sb));if(rc)goto fail;')
    ef('set_default_d_op(sb, &rntfs_dops);','pd_mark=ktime_get_ns();\n\tset_default_d_op(sb, &rntfs_dops);')
    ef('kfree(scratch);\n\tpr_info("rustntfs: mounted','''mount->pd.m_root=ktime_get_ns()-pd_mark;
    kfree(scratch);
    mount->pd.m_fill=ktime_get_ns()-pd_fill_start;
    pr_info("STD_DETAIL_MOUNT pre=%llu open=%llu info=%llu upcase=%llu bind=%llu journal=%llu standard=%llu setup=%llu root=%llu fill=%llu std_alloc=%llu home=%llu derive=%llu clean=%llu log=%llu control=%llu census=%llu session=%llu probe_sum=%llu probe_min=%llu probe_wall=%llu probe_count=4096\\n",
       mount->pd.m_pre,mount->pd.m_open,mount->pd.m_info,mount->pd.m_upcase,mount->pd.m_bind,mount->pd.m_journal,mount->pd.m_standard,mount->pd.m_setup,mount->pd.m_root,mount->pd.m_fill,
       mount->pd.m_standard_alloc,mount->pd.m_home,mount->pd.m_derive,mount->pd.m_clean,mount->pd.m_log,mount->pd.m_control,mount->pd.m_census,mount->pd.m_session,pd_probe_sum,pd_probe_min,pd_probe_wall);
    pr_info("rustntfs: mounted''')
    mount='static int standard_mount(';setup='static int standard_setup('
    em=lambda a,b:edit(s,mount,setup,a,b)
    em('struct standard_work *sw;struct typed_work *w;int rc;',
       'struct standard_work *sw;struct typed_work *w;int rc;u64 pd_mark;')
    em('sw=kvzalloc(sizeof(*sw),GFP_NOFS);if(!sw)return -ENOMEM;',
       'pd_mark=ktime_get_ns();sw=kvzalloc(sizeof(*sw),GFP_NOFS);mnt->pd.m_standard_alloc=ktime_get_ns()-pd_mark;if(!sw)return -ENOMEM;')
    for field,call in [('m_home','standard_home(sb,sw)'),
       ('m_derive','rntfs_native_origin_derive(mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,\n        swap_group_at,SWAP_GROUPS,swap_initial_groups,w->a,&mnt->fragment)'),
       ('m_clean','rntfs_typed_clean_volume(sb,mnt->parser,w->a)'),('m_log','standard_empty_log(sb,w)'),
       ('m_control','standard_controls(sb,sw,true)'),('m_census','origin_audit(sb,w)')]:
        em('rc='+call+';if(rc)return rc;','STD_PD(mnt,'+field+',rc,'+call+');if(rc)return rc;')
    if fast:em('rc=standard_session_allocate(sb);if(rc)return rc;','STD_PD(mnt,m_session,rc,standard_session_allocate(sb));if(rc)return rc;')
    pub='static int standard_publish_locked(';shut='static void standard_shutdown('
    ep=lambda a,b,count=1:edit(s,pub,shut,a,b,count)
    ep('u64 previous=0;','u64 previous=0,pd_total,pd_mark;')
    # Start before prediction so the nested first-map/lease stage is counted.
    ep('memchr_inv(mnt->range_side,0,RMASK)||mnt->census_valid!=1)return -EUCLEAN;',
       'memchr_inv(mnt->range_side,0,RMASK)||mnt->census_valid!=1)return -EUCLEAN;\n    pd_total=ktime_get_ns();')
    for field,call in [('w_home','standard_home(sb,sw)'),('w_control','standard_controls(sb,sw,false)')]:
        ep('rc='+call+';','STD_PD(mnt,'+field+',rc,'+call+');')
    ep('rc=origin_audit(sb,w);','STD_PD(mnt,w_census,rc,origin_audit(sb,w));',2 if fast else 1)
    if fast:
        ep('prediction=standard_session_predict(inode,batch);','STD_PD(mnt,w_gate,prediction,standard_session_predict(inode,batch));')
        ep('rc=standard_fast_census_decision(inode,prediction);','STD_PD(mnt,w_gate,rc,standard_fast_census_decision(inode,prediction));')
        ep('rc=standard_session_after_oracle(inode,batch,prediction);','STD_PD(mnt,w_gate,rc,standard_session_after_oracle(inode,batch,prediction));')
        for call in ('standard_session_io_done(mnt,rc)','standard_session_fence_start(mnt)','standard_session_fence_done(mnt,rc)','standard_session_publish(mnt)'):
            ep('rc='+call+';','STD_PD(mnt,w_gate,rc,'+call+');')
    ep('for(i=0;i<batch->count;i++){','pd_mark=ktime_get_ns();\n    for(i=0;i<batch->count;i++){')
    call='standard_session_cached_piece(mnt,data,off,&live,&left)' if fast else 'rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,off,mnt->profile->logical[0],&live,&left)'
    ep('rc='+call+';','STD_PD(mnt,batch_ffi,rc,'+call+');mnt->pd.batch_ffi_calls++;')
    ep('    /* Every owner is unchanged','    mnt->pd.w_plan+=ktime_get_ns()-pd_mark;\n    /* Every owner is unchanged')
    ep('rc=wf_data(sb,mnt->range_side,batch);','STD_PD(mnt,w_submit,rc,wf_data(sb,mnt->range_side,batch));')
    ep('rc=fence(sb);','STD_PD(mnt,w_fence,rc,fence(sb));')
    ep('    return 0;\n}','    pd_mark=ktime_get_ns()-pd_total;\n    if(!mnt->pd.w_batches)mnt->pd.w_first=pd_mark;\n    mnt->pd.w_total+=pd_mark;mnt->pd.w_batches++;\n    return 0;\n}')
    tm='static int typed_map(';te='/* Verify the complete preceding immutable WAL,'
    edit(k,tm,te,'static int typed_map(','static int pd_typed_map_body(')
    # Rename body then add boundary timer and independent FFI count.
    tm='static int pd_typed_map_body('
    if fast:
        edit(k,tm,te,'if(mnt->standard_normal_fast_requested)\n        rc=rntfs_lab_fast_cached_piece(mnt->parser,mnt->standard_fast_volume_state_bytes,data->parser,data->parser_bytes,0,mnt->profile->logical[0],&phys,&span);\n    else rc=rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,0,mnt->profile->logical[0],&phys,&span);',
          'if(mnt->standard_normal_fast_requested)\n        STD_PD(mnt,typed_ffi,rc,rntfs_lab_fast_cached_piece(mnt->parser,mnt->standard_fast_volume_state_bytes,data->parser,data->parser_bytes,0,mnt->profile->logical[0],&phys,&span));\n    else STD_PD(mnt,typed_ffi,rc,rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,0,mnt->profile->logical[0],&phys,&span));\n    mnt->pd.typed_ffi_calls++;')
    else:
        edit(k,tm,te,'rc=rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,0,mnt->profile->logical[0],&phys,&span);',
            'STD_PD(mnt,typed_ffi,rc,rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,0,mnt->profile->logical[0],&phys,&span));mnt->pd.typed_ffi_calls++;')
    sub(k,te,'''static int typed_map(struct inode *inode,u64 epoch)
{
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;int rc;
    STD_PD(mnt,typed_total,rc,pd_typed_map_body(inode,epoch));mnt->pd.typed_calls++;return rc;
}
'''+te)
    if fast:
        # Keep each original body/check including all early returns exactly.
        def wrap(name,next_name,params,args,field):
            start='static int '+name+'(';end='static int '+next_name+'('
            edit(q,start,end,start,'static int pd_'+name+'_body(')
            sub(q,end,'''static int %s(%s)
{
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;int rc;
    STD_PD(mnt,%s,rc,pd_%s_body(%s));mnt->pd.%s_calls++;return rc;
}
'''%(name,params,field,name,args,field)+end)
        wrap('standard_fast_identity','standard_fast_bound_now','struct inode *inode,struct rnsg_fast_identity *id','inode,id','identity')
        wrap('standard_fast_bound_now','standard_fast_write_admission','struct inode *inode,struct standard_session_shadow *s','inode,s','bound')
        # Next marker is comment: place wrapper before it so the original
        # comment continues to describe census decision rather than timing.
        start='static int standard_fast_write_admission(';end='/* 0: first full warm census'
        edit(q,start,end,start,'static int pd_standard_fast_write_admission_body(')
        sub(q,end,'''static int standard_fast_write_admission(struct inode *inode)
{
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;int rc;
    STD_PD(mnt,admit,rc,pd_standard_fast_write_admission_body(inode));mnt->pd.admit_calls++;return rc;
}
'''+end)
        b='static int standard_session_build_map(';e='static int standard_session_predict('
        eq=lambda a,c:edit(q,b,e,a,c)
        eq('struct rnsg_fast_identity id;','struct rnsg_fast_identity id;u64 pd_total=ktime_get_ns(),pd_mark;')
        eq('seen=kvzalloc(bytes,GFP_NOFS);if(!seen)return -ENOMEM;',
           'pd_mark=ktime_get_ns();seen=kvzalloc(bytes,GFP_NOFS);mnt->pd.map_alloc+=ktime_get_ns()-pd_mark;if(!seen)return -ENOMEM;')
        eq('for(i=0;i<s->pages;i++){','pd_mark=ktime_get_ns();\n    for(i=0;i<s->pages;i++){')
        eq('u64 p=rphys(mnt,mnt->range_side,i),live=0,left=0;',
           'u64 p,live=0,left=0;\n        STD_PD(mnt,map_native,p,rphys(mnt,mnt->range_side,i));mnt->pd.map_native_calls++;')
        eq('rc=standard_session_cached_piece(mnt,data,(u64)i*B,&live,&left);',
           'STD_PD(mnt,map_ffi,rc,standard_session_cached_piece(mnt,data,(u64)i*B,&live,&left));mnt->pd.map_ffi_calls++;')
        eq('rc=rnsg_map_validate(s->map,s->pages,SWAP_VOLUME,seen,bytes);if(rc)goto out;',
           'mnt->pd.map_loop+=ktime_get_ns()-pd_mark;\n    STD_PD(mnt,map_validate,rc,rnsg_map_validate(s->map,s->pages,SWAP_VOLUME,seen,bytes));if(rc)goto out;')
        eq('rc=rnsg_qualify(&s->gate);','pd_mark=ktime_get_ns();rc=rnsg_qualify(&s->gate);')
        eq('if(!rc){s->initial_maps++;s->map_pages=s->pages;}',
           'mnt->pd.map_cert+=ktime_get_ns()-pd_mark;\n    if(!rc){s->initial_maps++;s->map_pages=s->pages;}')
        eq('kvfree(seen);return rc;','kvfree(seen);mnt->pd.map_total+=ktime_get_ns()-pd_total;return rc;')
    # Same reports once after synchronous drain, no hot-path printk.
    sub(s,'    pr_info("STANDARD_SUMMARY rc=%d batches=%llu pages=%llu members=%llu errors=%llu fill_reads=%lld\\n",',
        '''    pr_info("STD_DETAIL_WRITE batches=%llu home=%llu control=%llu census=%llu plan=%llu gate=%llu submit=%llu fence=%llu total=%llu first=%llu\\n",
        mnt->pd.w_batches,mnt->pd.w_home,mnt->pd.w_control,mnt->pd.w_census,mnt->pd.w_plan,mnt->pd.w_gate,mnt->pd.w_submit,mnt->pd.w_fence,mnt->pd.w_total,mnt->pd.w_first);
    pr_info("STD_DETAIL_MAP total=%llu alloc=%llu loop=%llu native_ns=%llu native_calls=%llu ffi_ns=%llu ffi_calls=%llu validate=%llu cert=%llu\\n",
        mnt->pd.map_total,mnt->pd.map_alloc,mnt->pd.map_loop,mnt->pd.map_native,mnt->pd.map_native_calls,mnt->pd.map_ffi,mnt->pd.map_ffi_calls,mnt->pd.map_validate,mnt->pd.map_cert);
    pr_info("STD_DETAIL_AUX batch_ffi_ns=%llu batch_ffi_calls=%llu typed_ffi_ns=%llu typed_ffi_calls=%llu typed_ns=%llu typed_calls=%llu identity_ns=%llu identity_calls=%llu bound_ns=%llu bound_calls=%llu admit_ns=%llu admit_calls=%llu\\n",
        mnt->pd.batch_ffi,mnt->pd.batch_ffi_calls,mnt->pd.typed_ffi,mnt->pd.typed_ffi_calls,mnt->pd.typed_total,mnt->pd.typed_calls,
        mnt->pd.identity,mnt->pd.identity_calls,mnt->pd.bound,mnt->pd.bound_calls,mnt->pd.admit,mnt->pd.admit_calls);
    pr_info("STANDARD_SUMMARY rc=%d batches=%llu pages=%llu members=%llu errors=%llu fill_reads=%lld\\n",''')
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if candidate[n]!=expected[n]}
    assert changed==({v,s,k,q}if fast else {v,s,k}),changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);p.add_argument('--fast',action='store_true');a=p.parse_args()
    print(json.dumps(stage(a.out.absolute(),a.fast),indent=2,sort_keys=True))
