#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compose immutable exact MFT schedule with proven #74 coherent transport."""
from pathlib import Path
import argparse,hashlib,importlib.util,json,shutil
H=Path(__file__).resolve().parent
P=H.parent/'standard-data-plan'
V=H.parent/'standard-exact-validation'
spec=importlib.util.spec_from_file_location('std_plan',P/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    original=base.stage(out)
    expected=json.loads((P/'tested-sources.json').read_text())['candidate']
    assert expected==original['candidate'],'Standard plan source drift'
    # Reuse the previously tested #74 transport exactly. Its source is
    # still in the repository; assert its published staged manifest.
    reference=json.loads((V/'tested-sources.json').read_text())
    def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
    def sub(name,a,b):
        p=out/name;s=p.read_text();assert s.count(a)==1,(name,a,s.count(a));p.write_text(s.replace(a,b))
    c='guest_swap_kernel.h';v='vfs.c';r='guest_swap_rust.rs';s='standard_kernel.h'
    # #74 manifest has nested source dictionaries; find exactly a matching
    # native_validation pair rather than silently accepting changed bytes.
    matches=[]
    def visit(x):
        if isinstance(x,dict):
            if all(n in x and isinstance(x[n],str)for n in ('native_validation.h','native_validation.rs')):
                matches.append(x)
            for y in x.values():visit(y)
        elif isinstance(x,list):
            for y in x:visit(y)
    visit(reference)
    assert matches and any(all(x[n]==sha(V/n)for n in ('native_validation.h','native_validation.rs'))for x in matches)
    sub(v,'#include <linux/pagemap.h>','#include <linux/pagemap.h>\n#include <linux/folio_batch.h>')
    sub(v,'    struct standard_work *standard_work;','''    struct standard_work *standard_work;
    u64 log_ns,log_pages,log_batches;
    u64 census_ns,census_calls,census_hits,census_full,census_bytes,census_native_blocks;
    u64 census_spans,census_pages,census_hot,census_fallback,census_batches;''')
    sub(v,'int rntfs_compare_native_extent(void *,u64,const u8 *,size_t,size_t *);',
        '''int rntfs_compare_native_extent(void *,u64,const u8 *,size_t,size_t *);
int rntfs_grouped_census(void *);
int rntfs_compare_native_span(void *,u64,const u8 *,size_t);
int rntfs_standard_empty_log_span(void *,u64,size_t);''')
    sub(v,'int rntfs_compare_native_extent(void *ctx,u64 off,const u8 *expected,size_t count,size_t *observed)',
        '''#include "native_validation.h"
int rntfs_compare_native_extent(void *ctx,u64 off,const u8 *expected,size_t count,size_t *observed)''')
    sub(v,'    while(count){\n        size_t n=min_t(size_t,count,4096);\n        rc=rntfs_compare_native_block(ctx,off,expected,n);',
        '''    if(standard_grouped){
        struct rntfs_sb *mnt=sb->s_fs_info;
        u64 before;
        if(!mnt)return -EUCLEAN;
        before=mnt->census_pages;
        rc=rntfs_compare_native_span(ctx,off,expected,count);
        *observed=(size_t)(mnt->census_pages-before);
        return rc;
    }
    while(count){
        size_t n=min_t(size_t,count,4096);
        rc=rntfs_compare_native_block(ctx,off,expected,n);''')
    # Only the original exact empty-log function is used; dynamic MFT
    # span derivation from #74 is unnecessary with the admitted schedule.
    old=(V/'native_validation.rs').read_text()
    anchor='fn standard_empty_log_read('
    assert old.count(anchor)==1
    (out/'native_validation_log.rs').write_text('// SPDX-License-Identifier: GPL-2.0-only\n// Exact unchanged #74 native empty-log reader, extracted separately.\n'+old[old.index(anchor):])
    shutil.copyfile(V/'native_validation.h',out/'native_validation.h')
    sub(r,'    fn rntfs_compare_native_extent(ctx:*mut c_void,off:u64,expected:*const u8,len:usize,observed:*mut usize)->i32;',
        '''    fn rntfs_compare_native_extent(ctx:*mut c_void,off:u64,expected:*const u8,len:usize,observed:*mut usize)->i32;
    fn rntfs_standard_empty_log_span(ctx:*mut c_void,off:u64,pages:usize)->i32;''')
    q=out/r;q.write_text(q.read_text()+'\ninclude!("native_validation_log.rs");\n')
    sub(c,'unsigned int mode=census_mode;u64 t0=census_trace?ktime_get_ns():0;int rc;',
        'unsigned int mode=census_mode;u64 t0=ktime_get_ns();int rc;')
    sub(c,'    if(census_trace)pr_info("CENSUS_AUDIT',
        '''    if(mnt->typed_ready){
        mnt->census_ns+=ktime_get_ns()-t0;mnt->census_calls++;
        mnt->census_hits+=stats[4];mnt->census_full+=stats[5];
        mnt->census_bytes+=stats[3];mnt->census_native_blocks+=stats[6];
    }
    if(census_trace)pr_info("CENSUS_AUDIT''')
    sub(s,'static int standard_empty_log(struct super_block *sb,struct typed_work *w)',
        'static int standard_empty_log_scalar(struct super_block *sb,struct typed_work *w)')
    sub(s,'static int standard_mount(struct super_block *sb)',
        '''extern int rntfs_standard_empty_log_read(void *,const void *,u8 *,size_t);
static int standard_empty_log(struct super_block *sb,struct typed_work *w)
{
    struct rntfs_sb *mnt=sb->s_fs_info;u64 t0=ktime_get_ns();int rc;
    if(standard_log_batch){
        rc=rntfs_standard_empty_log_read(sb,mnt->parser,w->a,B);
        if(standard_validation_shadow){
            int scalar=standard_empty_log_scalar(sb,w);
            if(rc!=scalar)return -EUCLEAN;
        }
    }else rc=standard_empty_log_scalar(sb,w);
    mnt->log_ns=ktime_get_ns()-t0;
    return rc;
}
static int standard_mount(struct super_block *sb)''')
    sub(s,'if(!standard_data_only||ownership_cut||','if((standard_validation_shadow&&(!standard_grouped||!standard_log_batch))||!standard_data_only||ownership_cut||')
    sub(s,'    mutex_unlock(&mnt->write_lock);\n    if(pin)iput(pin);',
       '''    pr_info("STANDARD_VALIDATION grouped=%u log_batch=%u shadow=%u log_ns=%llu log_pages=%llu log_batches=%llu census_ns=%llu calls=%llu hits=%llu full=%llu bytes=%llu context_bytes=%llu native_blocks=%llu spans=%llu pages=%llu hot=%llu fallback=%llu batches=%llu\\n",
       standard_grouped,standard_log_batch,standard_validation_shadow,mnt->log_ns,mnt->log_pages,mnt->log_batches,
       mnt->census_ns,mnt->census_calls,mnt->census_hits,mnt->census_full,mnt->census_bytes,mnt->census_hits*CENSUS_KEY_BYTES,
       mnt->census_native_blocks,mnt->census_spans,mnt->census_pages,mnt->census_hot,mnt->census_fallback,mnt->census_batches);
    mutex_unlock(&mnt->write_lock);
    if(pin)iput(pin);''')
    candidate={p.name:sha(p)for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in expected or candidate[n]!=expected[n]}
    assert changed=={'vfs.c','guest_swap_kernel.h','guest_swap_rust.rs','standard_kernel.h','native_validation.h','native_validation_log.rs'}
    return dict(base=expected,candidate=candidate,changed=sorted(changed),reused={n:sha(V/n)for n in ('native_validation.h','native_validation.rs')})
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    print(json.dumps(stage(p.parse_args().out.absolute()),sort_keys=True,indent=2))
