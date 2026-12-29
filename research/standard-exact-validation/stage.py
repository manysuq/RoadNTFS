#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exact same-contract Standard validation candidate; drift-checked staging."""
import argparse,hashlib,importlib.util,json,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('standard_base_stage',HERE.parent/'standard-data-only'/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    original=base.stage(out)
    def sub(name,old,new,n=1):
        p=out/name;s=p.read_text();assert s.count(old)==n,(name,old[:70],s.count(old),n);p.write_text(s.replace(old,new))
    v='vfs.c';g='guest_swap_kernel.h';r='guest_swap_rust.rs';s='standard_kernel.h'
    sub(v,'#include <linux/pagemap.h>','#include <linux/pagemap.h>\n#include <linux/folio_batch.h>')
    sub(v,'    struct standard_work *standard_work;','''    struct standard_work *standard_work;
    u64 log_ns,log_pages,log_batches;
    u64 census_ns,census_calls,census_hits,census_full,census_bytes,census_native_blocks;
    u64 census_spans,census_pages,census_hot,census_fallback,census_batches;''')
    sub(v,'/*\n * Synchronous exact old-DATA capture','#include "native_validation.h"\n/*\n * Synchronous exact old-DATA capture')
    sub(r,'fn rntfs_compare_native_block(ctx:*mut c_void,off:u64,expected:*const u8,len:usize)->i32;',
        '''fn rntfs_compare_native_block(ctx:*mut c_void,off:u64,expected:*const u8,len:usize)->i32;
    fn rntfs_grouped_census(ctx:*mut c_void)->i32;
    fn rntfs_compare_native_span(ctx:*mut c_void,off:u64,expected:*const u8,len:usize)->i32;
    fn rntfs_standard_empty_log_span(ctx:*mut c_void,off:u64,pages:usize)->i32;''')
    sub(r,'fn compare_mft(v:&Volume,ctx:*mut c_void,plan:&[u64],homes:&[u8],primary:u64,guard:&[u8],\n    raw:&[u8],stats:&mut[u64;8])->Res<bool>{',
        '''fn compare_mft(v:&Volume,ctx:*mut c_void,plan:&[u64],homes:&[u8],primary:u64,guard:&[u8],
    raw:&[u8],stats:&mut[u64;8])->Res<bool>{
    if unsafe{rntfs_grouped_census(ctx)}!=0{return compare_mft_grouped(v,ctx,plan,homes,primary,guard,raw,stats);}''')
    q=out/r;q.write_text(q.read_text()+'\ninclude!("native_validation.rs");\n')
    sub(g,'unsigned int mode=census_mode;u64 t0=census_trace?ktime_get_ns():0;int rc;',
        'unsigned int mode=census_mode;u64 t0=ktime_get_ns();int rc;')
    sub(g,'    if(census_trace)pr_info("CENSUS_AUDIT','''    if(mnt->typed_ready){
        mnt->census_ns+=ktime_get_ns()-t0;mnt->census_calls++;
        mnt->census_hits+=stats[4];mnt->census_full+=stats[5];
        mnt->census_bytes+=stats[3];mnt->census_native_blocks+=stats[6];
    }
    if(census_trace)pr_info("CENSUS_AUDIT''')
    sub(s,'static int standard_empty_log(struct super_block *sb,struct typed_work *w)',
        'static int standard_empty_log_scalar(struct super_block *sb,struct typed_work *w)')
    sub(s,'static int standard_mount(struct super_block *sb)','''extern int rntfs_standard_empty_log_read(void *,const void *,u8 *,size_t);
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
       '''    pr_info("STANDARD_VALIDATION grouped=%u log_batch=%u shadow=%u log_ns=%llu log_pages=%llu log_batches=%llu census_ns=%llu calls=%llu hits=%llu full=%llu bytes=%llu native_blocks=%llu spans=%llu pages=%llu hot=%llu fallback=%llu batches=%llu\\n",
       standard_grouped,standard_log_batch,standard_validation_shadow,mnt->log_ns,mnt->log_pages,mnt->log_batches,
       mnt->census_ns,mnt->census_calls,mnt->census_hits,mnt->census_full,mnt->census_bytes,mnt->census_native_blocks,
       mnt->census_spans,mnt->census_pages,mnt->census_hot,mnt->census_fallback,mnt->census_batches);
    mutex_unlock(&mnt->write_lock);
    if(pin)iput(pin);''')
    for n in ('native_validation.h','native_validation.rs'):shutil.copyfile(HERE/n,out/n)
    return {'baseline':original,'staged':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))
