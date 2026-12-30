#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate exact word-equality route on unchanged joint-best scalar MFT."""
from pathlib import Path
import argparse,hashlib,importlib.util,json,shutil
H=Path(__file__).resolve().parent
P=H.parent/'standard-data-control-transport'
spec=importlib.util.spec_from_file_location('std_control',P/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    original=base.stage(out)
    expected=json.loads((P/'tested-sources.json').read_text())['candidate']
    assert expected==original['candidate'],'Standard joint source drift'
    def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
    def sub(name,a,b):
        p=out/name;s=p.read_text();assert s.count(a)==1,(name,a,s.count(a));p.write_text(s.replace(a,b))
    v='vfs.c';s='standard_kernel.h'
    sub(v,'    u64 control_ns,control_calls,control_bytes,control_negative_checks;',
        '''    u64 control_ns,control_calls,control_bytes,control_negative_checks;
    u64 mft_eq_blocks,mft_eq_bytes,mft_eq_fast,mft_eq_fallback,mft_eq_independent,mft_eq_negative;''')
    # Preserve the old reference acquisition, limits, and error semantics.
    # Generic block comparison and #74/control fallback still use mode 0.
    sub(v,'int rntfs_compare_native_block(void *ctx,u64 off,const u8 *expected,size_t count)\n{',
        '''#include "exact_equality.h"
static unsigned int standard_mft_eq_flags(struct super_block *sb);
static int standard_mft_eq_finish(struct super_block *sb,const u8 *live,const u8 *expected,
    size_t count,unsigned int flags,bool fast,int equal);
static int rntfs_compare_native_block_mode(void *ctx,u64 off,const u8 *expected,size_t count,unsigned int flags)
{''')
    sub(v,'    equal=!memcmp(bh->b_data,expected,count);\n    brelse(bh);return equal;\n}',
        '''    if(flags){
        bool fast=false;
        equal=rntfs_exact_page_equal(bh->b_data,expected,count,&fast);
        equal=standard_mft_eq_finish(sb,bh->b_data,expected,count,flags,fast,equal);
    }else equal=!memcmp(bh->b_data,expected,count);
    brelse(bh);return equal;
}
int rntfs_compare_native_block(void *ctx,u64 off,const u8 *expected,size_t count)
{
    return rntfs_compare_native_block_mode(ctx,off,expected,count,0);
}''')
    sub(v,'''int rntfs_compare_native_extent(void *ctx,u64 off,const u8 *expected,size_t count,size_t *observed)
{
    struct super_block *sb=ctx;u64 end;int rc;''',
        '''int rntfs_compare_native_extent(void *ctx,u64 off,const u8 *expected,size_t count,size_t *observed)
{
    struct super_block *sb=ctx;u64 end;int rc;unsigned int eq_flags;''')
    sub(v,'''    while(count){
        size_t n=min_t(size_t,count,4096);
        rc=rntfs_compare_native_block(ctx,off,expected,n);''',
        '''    /* Only the current scalar MFT schedule path can opt in. */
    eq_flags=standard_mft_eq_flags(sb);
    while(count){
        size_t n=min_t(size_t,count,4096);
        rc=rntfs_compare_native_block_mode(ctx,off,expected,n,eq_flags);''')
    sub(s,'module_param(standard_data_only,bool,0400);',
        '''module_param(standard_data_only,bool,0400);
static bool standard_mft_equality,standard_mft_equality_shadow;
module_param(standard_mft_equality,bool,0400);
module_param(standard_mft_equality_shadow,bool,0400);
static unsigned int standard_mft_eq_flags(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb?sb->s_fs_info:NULL;
    if(!mnt||!standard_data_only||!standard_mft_equality||!mnt->standard_work||
       !mnt->typed_ready||standard_grouped||census_mode!=2)return 0;
    return 1|(standard_mft_equality_shadow?2:0);
}
/* Shadow only: compare the independent original scalar memcmp against
 * the same currently referenced coherent buffer. The original scalar
 * path, like this one, retains the sb_bread reference, not a BH lock.
 * No newly claimed protection from an external raw writer.
 *
 * The two negative probes change only a fixed private 64-byte expected
 * COPY after original equality. Check first/last bytes independently
 * against current live bytes; never modify a disk byte or witness. */
static noinline int standard_mft_eq_finish(struct super_block *sb,const u8 *live,const u8 *expected,
    size_t count,unsigned int flags,bool fast,int equal)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    if(!mnt||flags!=standard_mft_eq_flags(sb)||(flags!=1&&flags!=3))return -EUCLEAN;
    lockdep_assert_held(&mnt->write_lock);
    if(flags&2){
        if(equal!=!memcmp(live,expected,count))return -EUCLEAN;
        if(equal&&fast&&count>=64&&!mnt->mft_eq_negative){
            u64 changed[8];bool probe_fast;
            size_t i,p;
            for(i=0;i<2;i++){
                p=i?count-64:0;
                memcpy(changed,expected+p,64);
                ((u8 *)changed)[i?63:0]^=1;
                if(rntfs_exact_page_equal(live+p,(const u8 *)changed,64,&probe_fast)||!probe_fast||
                   !memcmp(live+p,changed,64)||memcmp(live+p,expected+p,64))return -EUCLEAN;
                mnt->mft_eq_negative++;
            }
        }
        mnt->mft_eq_independent++;
    }
    mnt->mft_eq_blocks++;mnt->mft_eq_bytes+=count;
    if(fast)mnt->mft_eq_fast++;else mnt->mft_eq_fallback++;
    return equal;
}''')
    sub(s,'if((standard_control_shadow&&!standard_control_grouped)||',
        '''if((standard_mft_equality_shadow&&!standard_mft_equality)||(standard_mft_equality&&standard_grouped)||
       (standard_control_shadow&&!standard_control_grouped)||''')
    sub(s,'       mnt->control_transport.spans,mnt->control_transport.pages,mnt->control_transport.hot,mnt->control_transport.fallback,mnt->control_transport.batches,mnt->control_negative_checks);',
        '''       mnt->control_transport.spans,mnt->control_transport.pages,mnt->control_transport.hot,mnt->control_transport.fallback,mnt->control_transport.batches,mnt->control_negative_checks);
    pr_info("STANDARD_MFT_EQUALITY enabled=%u shadow=%u blocks=%llu bytes=%llu fast=%llu fallback=%llu independent=%llu negative=%llu\\n",
       standard_mft_equality,standard_mft_equality_shadow,mnt->mft_eq_blocks,mnt->mft_eq_bytes,mnt->mft_eq_fast,
       mnt->mft_eq_fallback,mnt->mft_eq_independent,mnt->mft_eq_negative);''')
    shutil.copyfile(H/'exact_equality.h',out/'exact_equality.h')
    candidate={p.name:sha(p)for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in expected or candidate[n]!=expected[n]}
    assert changed=={'vfs.c','standard_kernel.h','exact_equality.h'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    print(json.dumps(stage(p.parse_args().out.absolute()),sort_keys=True,indent=2))
