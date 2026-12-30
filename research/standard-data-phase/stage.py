#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate instrumented grouped DATA-only module; timings are diagnostic."""
from pathlib import Path
import argparse,hashlib,importlib.util,json
H=Path(__file__).resolve().parent
G=H.parent/'standard-data-grouped'
spec=importlib.util.spec_from_file_location('std_grouped',G/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out,baseline=False):
    manifest=json.loads((G/'tested-sources.json').read_text())
    if baseline:
        original=base.base.stage(out)['staged'];expected=manifest['base']
    else:
        original=base.stage(out)['candidate'];expected=manifest['candidate']
    assert expected==original,'Standard source drift'
    p=out/'standard_kernel.h';s=p.read_text()
    def sub(a,b):
        nonlocal s
        assert s.count(a)==1,(a,s.count(a))
        s=s.replace(a,b)
    sub('    u8 control[CTL_BYTES];\n};','''    u8 control[CTL_BYTES];
    u64 m_home,m_derive,m_clean,m_log,m_control,m_census;
    u64 w_home,w_control,w_census,w_map,w_submit,w_fence,w_total,w_batches;
};

/* Diagnostic build only. No timing is used for admission or decisions. */
#define PHASE_CALL(field, expression) do { \\
    u64 phase_begin=ktime_get_ns(); \\
    rc=(expression); \\
    sw->field+=ktime_get_ns()-phase_begin; \\
} while(0)''')
    # Split the two identical home/audit call sites by function boundaries.
    start=s.index('static int standard_mount(')
    end=s.index('static int standard_setup(',start)
    before,mount,after=s[:start],s[start:end],s[end:]
    s=mount
    sub('rc=standard_home(sb,sw);if(rc)return rc;','PHASE_CALL(m_home,standard_home(sb,sw));if(rc)return rc;')
    sub('rc=rntfs_native_origin_derive(mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,\n        swap_group_at,SWAP_GROUPS,swap_initial_groups,w->a,&mnt->fragment);if(rc)return rc;',
        'PHASE_CALL(m_derive,rntfs_native_origin_derive(mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,\n        swap_group_at,SWAP_GROUPS,swap_initial_groups,w->a,&mnt->fragment));if(rc)return rc;')
    for field,call in [('m_clean','rntfs_typed_clean_volume(sb,mnt->parser,w->a)'),('m_log','standard_empty_log(sb,w)'),('m_control','standard_controls(sb,sw,true)'),('m_census','origin_audit(sb,w)')]:
        sub('rc='+call+';if(rc)return rc;','PHASE_CALL('+field+','+call+');if(rc)return rc;')
    sub('    pr_info("STANDARD_MOUNT native_initial=1 log_empty=1 metadata_immutable=1\\n");',
        '''    pr_info("STANDARD_PHASE_MOUNT home=%llu derive=%llu clean=%llu log=%llu control=%llu census=%llu\\n",
        sw->m_home,sw->m_derive,sw->m_clean,sw->m_log,sw->m_control,sw->m_census);
    pr_info("STANDARD_MOUNT native_initial=1 log_empty=1 metadata_immutable=1\\n");''')
    s=before+s+after
    start=s.index('static int standard_publish_locked(')
    end=s.index('static void standard_shutdown(',start)
    before,write,after=s[:start],s[start:end],s[end:]
    s=write
    if baseline:
        sub('struct typed_work *w;size_t i;int rc;',
            'struct typed_work *w;size_t i;int rc;u64 total_begin,map_begin;')
    else:
        sub('struct typed_work *w;size_t i;int rc;u64 previous=0;',
            'struct typed_work *w;size_t i;int rc;u64 previous=0,total_begin,map_begin;')
    sub('    w=&sw->work;','    w=&sw->work;total_begin=ktime_get_ns();')
    for field,call in [('w_home','standard_home(sb,sw)'),('w_control','standard_controls(sb,sw,false)'),('w_census','origin_audit(sb,w)')]:
        sub('rc='+call+';if(rc)return rc;','PHASE_CALL('+field+','+call+');if(rc)return rc;')
    sub('    for(i=0;i<batch->count;i++){','    map_begin=ktime_get_ns();\n    for(i=0;i<batch->count;i++){')
    sub('    /* Every owner is unchanged','    sw->w_map+=ktime_get_ns()-map_begin;\n    /* Every owner is unchanged')
    sub('    rc=wf_data(sb,mnt->range_side,batch);','    PHASE_CALL(w_submit,wf_data(sb,mnt->range_side,batch));')
    sub('    rc=fence(sb);if(rc)return rc;','    PHASE_CALL(w_fence,fence(sb));if(rc)return rc;\n    sw->w_total+=ktime_get_ns()-total_begin;sw->w_batches++;')
    s=before+s+after
    sub('    pr_info("STANDARD_SUMMARY rc=%d batches=%llu pages=%llu members=%llu errors=%llu fill_reads=%lld\\n",',
        '''    if(mnt->standard_work){
        const struct standard_work *sw=mnt->standard_work;
        pr_info("STANDARD_PHASE_WRITE batches=%llu home=%llu control=%llu census=%llu map=%llu submit=%llu fence=%llu total=%llu\\n",
            sw->w_batches,sw->w_home,sw->w_control,sw->w_census,sw->w_map,sw->w_submit,sw->w_fence,sw->w_total);
    }
    pr_info("STANDARD_SUMMARY rc=%d batches=%llu pages=%llu members=%llu errors=%llu fill_reads=%lld\\n",''')
    p.write_text(s)
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if candidate[n]!=expected[n]}
    assert changed=={'standard_kernel.h'}
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);p.add_argument('--baseline',action='store_true')
    a=p.parse_args();print(json.dumps(stage(a.out.absolute(),a.baseline),sort_keys=True,indent=2))
