#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate exact control-region transport on admitted Standard plan."""
from pathlib import Path
import argparse,hashlib,importlib.util,json,shutil
H=Path(__file__).resolve().parent
T=H.parent/'standard-data-plan-transport'
spec=importlib.util.spec_from_file_location('std_transport',T/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    original=base.stage(out)
    expected=json.loads((T/'tested-sources.json').read_text())['candidate']
    assert expected==original['candidate'],'Standard transport source drift'
    def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
    def sub(name,a,b):
        p=out/name;s=p.read_text();assert s.count(a)==1,(name,a,s.count(a));p.write_text(s.replace(a,b))
    v='vfs.c';h='native_validation.h';s='standard_kernel.h'
    # Share a single coherent exact comparator; retain distinct metrics
    # for the MFT census and the independently admitted immutable controls.
    sub(v,'struct rntfs_sb {','''struct rntfs_exact_stats {u64 spans,pages,hot,fallback,batches;};
struct rntfs_sb {''')
    sub(v,'    u64 census_spans,census_pages,census_hot,census_fallback,census_batches;',
        '''    struct rntfs_exact_stats census_transport,control_transport;
    u64 control_ns,control_calls,control_bytes,control_negative_checks;''')
    sub(v,'before=mnt->census_pages;','before=mnt->census_transport.pages;')
    sub(v,'*observed=(size_t)(mnt->census_pages-before);','*observed=(size_t)(mnt->census_transport.pages-before);')
    sub(h,'static bool standard_grouped,standard_log_batch,standard_validation_shadow;',
        '''static bool standard_grouped,standard_log_batch,standard_validation_shadow;
static bool standard_control_grouped,standard_control_shadow;
module_param(standard_control_grouped,bool,0400);
module_param(standard_control_shadow,bool,0400);''')
    sub(h,'static int census_span_impl(struct super_block *sb,u64 off,const u8 *expected,size_t count)\n{\n    struct rntfs_sb *mnt=sb->s_fs_info;struct address_space *mapping=sb->s_bdev->bd_mapping;',
        '''static int validation_span_impl(struct super_block *sb,u64 off,const u8 *expected,size_t count,struct rntfs_exact_stats *metrics)
{
    struct address_space *mapping=sb->s_bdev->bd_mapping;''')
    for old,new in [('mnt->census_batches++','metrics->batches++'),('mnt->census_hot++','metrics->hot++'),('mnt->census_fallback++','metrics->fallback++')]:
        sub(h,old,new)
    # census_pages appears in both hot and scalar paths.
    p=out/h;x=p.read_text();assert x.count('mnt->census_pages++')==2;p.write_text(x.replace('mnt->census_pages++','metrics->pages++'))
    sub(h,'mnt->census_spans++;rc=census_span_impl(sb,off,expected,count);',
        'mnt->census_transport.spans++;rc=validation_span_impl(sb,off,expected,count,&mnt->census_transport);')
    sub(s,'static bool standard_data_only;','#include "control_decision.h"\nstatic bool standard_data_only;')
    sub(s,'/* Initial control bytes are only ever read. The trusted external pin and',
        '''/* Original exact scalar comparison, retained as an independent
 * shadow of the current immutable control-region transport. */
static int standard_controls_scalar(struct super_block *sb,struct standard_work *sw)
{
    struct rntfs_sb *mnt=sb->s_fs_info;const struct en_state *enp=mnt->profile;
    size_t p;int rc;
    for(p=0;p<CTL_BYTES;p+=B){
        rc=rntfs_read_disk(sb,SWAP_CTL+p,sw->work.a,B);if(rc)return rc;
        if(memcmp(sw->work.a,sw->control+p,B))return -EUCLEAN;
    }
    return 0;
}
static int standard_control_transport(struct super_block *sb,struct standard_work *sw)
{
    struct rntfs_sb *mnt=sb->s_fs_info;const struct en_state *enp=mnt->profile;u64 end;
    if(!mnt->typed_ready||!standard_control_grouped||!enp||sb->s_blocksize!=B||PAGE_SIZE!=B||
       !IS_ALIGNED(SWAP_CTL,B)||CTL_BYTES>64*B||check_add_overflow((u64)SWAP_CTL,(u64)CTL_BYTES,&end)||
       end>bdev_nr_bytes(sb->s_bdev))return -EUCLEAN;
    lockdep_assert_held(&mnt->write_lock);
    mnt->control_transport.spans++;
    return validation_span_impl(sb,SWAP_CTL,sw->control,CTL_BYTES,&mnt->control_transport);
}
/* Shadow only: a negative expected-copy probe of the same exact live
 * kernel comparator. Never mutate the trusted snapshot or any disk byte.
 * Verify the independent scalar read still equals the trusted page and
 * disagrees with the separate one-byte changed expected copy. */
static int standard_control_negative_probe(struct super_block *sb,struct standard_work *sw)
{
    struct rntfs_sb *mnt=sb->s_fs_info;const struct en_state *enp=mnt->profile;
    struct rntfs_exact_stats probe={};size_t p,off;int rc;
    lockdep_assert_held(&mnt->write_lock);
    for(p=0;p<2;p++){
        off=p?CTL_BYTES-B:0;
        memcpy(sw->work.a,sw->control+off,B);
        sw->work.a[p?B-1:0]^=0x80;
        rc=validation_span_impl(sb,SWAP_CTL+off,sw->work.a,B,&probe);
        if(rc!=0)return rc<0?rc:-EUCLEAN;
        rc=rntfs_read_disk(sb,SWAP_CTL+off,sw->work.b,B);
        if(rc)return rc;
        if(!memcmp(sw->work.a,sw->work.b,B)||memcmp(sw->work.b,sw->control+off,B))return -EUCLEAN;
        mnt->control_negative_checks++;
    }
    return 0;
}
/* Initial control bytes are only ever read. The trusted external pin and''')
    sub(s,'''    }else{
        /* Reobserve all control pages, including enrollment and unused WAL. */
        for(p=0;p<CTL_BYTES;p+=B){
            rc=rntfs_read_disk(sb,SWAP_CTL+p,w->a,B);if(rc)return rc;
            if(memcmp(w->a,sw->control+p,B))return -EUCLEAN;
        }
    }
    return 0;''',
        '''    }else{
        u64 t0=ktime_get_ns();
        /* Reobserve all control pages, including enrollment and unused
         * WAL. Only the exact checked transport changes. */
        mnt->control_calls++;
        if(standard_control_grouped){
            int primary=standard_control_transport(sb,sw);
            int scalar=standard_control_shadow?standard_controls_scalar(sb,sw):0;
            rc=rntfs_control_compare_result(primary,scalar,standard_control_shadow);
            if(!rc&&standard_control_shadow&&mnt->control_calls==1)
                rc=standard_control_negative_probe(sb,sw);
        }else rc=standard_controls_scalar(sb,sw);
        if(!rc)mnt->control_bytes+=CTL_BYTES;
        mnt->control_ns+=ktime_get_ns()-t0;
        return rc;
    }
    return 0;''')
    sub(s,'if((standard_validation_shadow&&(!standard_grouped||!standard_log_batch))||!standard_data_only||ownership_cut||',
        'if((standard_control_shadow&&!standard_control_grouped)||(standard_validation_shadow&&(!standard_grouped||!standard_log_batch))||!standard_data_only||ownership_cut||')
    sub(s,'mnt->census_native_blocks,mnt->census_spans,mnt->census_pages,mnt->census_hot,mnt->census_fallback,mnt->census_batches);',
        '''mnt->census_native_blocks,mnt->census_transport.spans,mnt->census_transport.pages,mnt->census_transport.hot,mnt->census_transport.fallback,mnt->census_transport.batches);
    pr_info("STANDARD_CONTROL grouped=%u shadow=%u ns=%llu calls=%llu bytes=%llu spans=%llu pages=%llu hot=%llu fallback=%llu batches=%llu negative=%llu\\n",
       standard_control_grouped,standard_control_shadow,mnt->control_ns,mnt->control_calls,mnt->control_bytes,
       mnt->control_transport.spans,mnt->control_transport.pages,mnt->control_transport.hot,mnt->control_transport.fallback,mnt->control_transport.batches,mnt->control_negative_checks);''')
    shutil.copyfile(H/'control_decision.h',out/'control_decision.h')
    candidate={p.name:sha(p)for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in expected or candidate[n]!=expected[n]}
    assert changed=={'vfs.c','native_validation.h','standard_kernel.h','control_decision.h'}
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    print(json.dumps(stage(p.parse_args().out.absolute()),sort_keys=True,indent=2))
