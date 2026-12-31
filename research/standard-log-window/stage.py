#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Explicit 128-page coherent native empty-log mount window; exact full byte validation."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-wide-data-window'
def stage(out):
    sp=importlib.util.spec_from_file_location('std_wide',P/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate'];expected=json.loads((P/'staged-sources.json').read_text())['candidate'];assert original==expected
    def sub(n,a,b):
        p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    sub('vfs.c','    u64 log_ns,log_pages,log_batches;', '''    u64 log_ns,log_pages,log_batches;
    struct buffer_head **log_window_bhs;size_t log_window_limit;bool log_window_busy;
    u64 log_window_waves,log_window_drained,log_window_attempt_pages,log_window_refs,log_window_released,log_window_max_refs;''')
    sub('vfs.c','    kvfree(mnt->standard_work);mnt->standard_work=NULL;', '''    WARN_ON_ONCE(mnt->log_window_busy||mnt->log_window_refs!=mnt->log_window_released||
                 mnt->log_window_waves!=mnt->log_window_drained);
    kfree(mnt->log_window_bhs);mnt->log_window_bhs=NULL;
    kvfree(mnt->standard_work);mnt->standard_work=NULL;''')
    f='native_validation.h'
    sub(f,'module_param(standard_log_batch,bool,0400);','module_param(standard_log_batch,bool,0400);\nstatic unsigned int standard_log_window_pages=32;\nmodule_param(standard_log_window_pages,uint,0400);')
    sub(f,'#define LV_PAGES 32u','#define LV_PAGES 32u\n#define LV_WIDE_PAGES 128u')
    sub(f,'''    struct buffer_head *bhs[LV_PAGES];size_t i,refs=0;u64 end;int rc=-EUCLEAN;
    if(!standard_log_batch||!mnt->standard_work||mnt->typed_ready||
       !pages||pages>LV_PAGES||off%4096||sb->s_blocksize!=4096||PAGE_SIZE!=4096||
       check_add_overflow(off,(u64)pages*4096,&end)||end>bdev_nr_bytes(sb->s_bdev))return -EUCLEAN;
    for(i=0;i<pages;i++){''','''    struct buffer_head *local[LV_PAGES],**bhs=local;size_t i,refs=0;u64 end;int rc=-EUCLEAN;
    if(!standard_log_batch||!mnt->standard_work||mnt->typed_ready||mnt->log_window_busy||
       mnt->log_window_limit!=standard_log_window_pages||
       (mnt->log_window_limit!=LV_PAGES&&mnt->log_window_limit!=LV_WIDE_PAGES)||
       !pages||pages>mnt->log_window_limit||off%4096||sb->s_blocksize!=4096||PAGE_SIZE!=4096||
       check_add_overflow(off,(u64)pages*4096,&end)||end>bdev_nr_bytes(sb->s_bdev))return -EUCLEAN;
    if(mnt->log_window_limit==LV_WIDE_PAGES){
        if(!mnt->log_window_bhs||memchr_inv(mnt->log_window_bhs,0,LV_WIDE_PAGES*sizeof(*bhs)))return -EUCLEAN;
        bhs=mnt->log_window_bhs;
    }else if(mnt->log_window_bhs)return -EUCLEAN;
    /* Still pre-exposure mount only; no ref survives one call. */
    mnt->log_window_busy=true;
    for(i=0;i<pages;i++){''')
    sub(f,'        bhs[refs++]=bh;\n        if(bh->b_bdev!=sb->s_bdev','        bhs[refs++]=bh;mnt->log_window_refs++;\n        mnt->log_window_max_refs=max_t(u64,mnt->log_window_max_refs,refs);\n        if(bh->b_bdev!=sb->s_bdev')
    sub(f,'    bh_read_batch(pages,bhs);\n    rc=0;', '''    mnt->log_window_waves++;mnt->log_window_attempt_pages+=pages;
    bh_read_batch(pages,bhs);
    rc=0;''')
    sub(f,'''        if(!buffer_uptodate(bhs[i])||buffer_dirty(bhs[i])||buffer_write_io_error(bhs[i]))rc=-EIO;
    }
    if(rc)goto out;''','''        if(!buffer_uptodate(bhs[i])||buffer_dirty(bhs[i])||buffer_write_io_error(bhs[i]))rc=-EIO;
    }
    mnt->log_window_drained++;
    if(rc)goto out;''')
    sub(f,'    while(refs)brelse(bhs[--refs]);\n    return rc;','''    while(refs){--refs;brelse(bhs[refs]);bhs[refs]=NULL;mnt->log_window_released++;}
    mnt->log_window_busy=false;
    return rc;''')
    f='native_validation_log.rs'
    sub(f,'// Exact unchanged #74 native empty-log reader, extracted separately.','// Exact bounded native empty-log reader; original 32-page path retained.')
    sub(f,'fn standard_empty_log_read(v:&Volume,ctx:*mut c_void,scratch:&mut[u8])->Res<()>{','''fn standard_empty_log_read(v:&Volume,ctx:*mut c_void,scratch:&mut[u8],window:usize)->Res<()>{
    if window!=32&&window!=128{return Err(EINVAL); }''')
    sub(f,'.map_err(|_|OVERFLOW)?.min(32);','.map_err(|_|OVERFLOW)?.min(window);')
    sub(f,'''pub unsafe extern "C" fn rntfs_standard_empty_log_read(ctx:*mut c_void,state:*const c_void,scratch:*mut u8,len:usize)->i32{
    if ctx.is_null()||state.is_null()||scratch.is_null()||len!=MAX_RECORD{return EINVAL;}''','''pub unsafe extern "C" fn rntfs_standard_empty_log_read_window(ctx:*mut c_void,state:*const c_void,scratch:*mut u8,len:usize,window:usize)->i32{
    if ctx.is_null()||state.is_null()||scratch.is_null()||len!=MAX_RECORD||(window!=32&&window!=128){return EINVAL;}''')
    sub(f,'''    match standard_empty_log_read(v,ctx,temp){Ok(())=>0,Err(e)=>e}
}''','''    match standard_empty_log_read(v,ctx,temp,window){Ok(())=>0,Err(e)=>e}
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_standard_empty_log_read(ctx:*mut c_void,state:*const c_void,scratch:*mut u8,len:usize)->i32{
    unsafe{rntfs_standard_empty_log_read_window(ctx,state,scratch,len,32)}
}''')
    f='standard_kernel.h'
    sub(f,'extern int rntfs_standard_empty_log_read(void *,const void *,u8 *,size_t);','extern int rntfs_standard_empty_log_read(void *,const void *,u8 *,size_t);\nextern int rntfs_standard_empty_log_read_window(void *,const void *,u8 *,size_t,size_t);')
    sub(f,'''        rc=rntfs_standard_empty_log_read(sb,mnt->parser,w->a,B);
        if(standard_validation_shadow){
            int scalar=standard_empty_log_scalar(sb,w);
            if(rc!=scalar)return -EUCLEAN;
        }
    }else rc=standard_empty_log_scalar(sb,w);
    mnt->log_ns=ktime_get_ns()-t0;
    return rc;''','''        rc=mnt->log_window_limit==LV_PAGES?rntfs_standard_empty_log_read(sb,mnt->parser,w->a,B):
            rntfs_standard_empty_log_read_window(sb,mnt->parser,w->a,B,mnt->log_window_limit);
        if(standard_validation_shadow){
            int scalar=standard_empty_log_scalar(sb,w);
            if(rc!=scalar)rc=-EUCLEAN;
        }
    }else rc=standard_empty_log_scalar(sb,w);
    mnt->log_ns=ktime_get_ns()-t0;
    if(standard_log_batch){
        if(mnt->log_window_busy||mnt->log_window_refs!=mnt->log_window_released||
           mnt->log_window_waves!=mnt->log_window_drained)rc=-EUCLEAN;
        pr_info("STANDARD_LOG_WINDOW cap=%zu waves=%llu drained=%llu attempt_pages=%llu checked=%llu batches=%llu refs=%llu released=%llu max_refs=%llu shadow=%u result=%d\\n",
            mnt->log_window_limit,mnt->log_window_waves,mnt->log_window_drained,mnt->log_window_attempt_pages,mnt->log_pages,mnt->log_batches,
            mnt->log_window_refs,mnt->log_window_released,mnt->log_window_max_refs,standard_validation_shadow,rc);
    }
    return rc;''')
    sub(f,'    struct standard_work *sw;struct typed_work *w;int rc;\n    if(standard_fixed_data_wide', '''    struct standard_work *sw;struct typed_work *w;int rc;
    if((standard_log_window_pages!=LV_PAGES&&standard_log_window_pages!=LV_WIDE_PAGES)||
       (standard_log_window_pages==LV_WIDE_PAGES&&(!standard_log_batch||!mnt->standard_normal_fast_requested||!standard_normal_contract_fast)))return -EINVAL;
    if(standard_fixed_data_wide''')
    sub(f,'    sw=kvzalloc(sizeof(*sw),GFP_NOFS);if(!sw)return -ENOMEM;', '''    mnt->log_window_limit=standard_log_window_pages;
    if(mnt->log_window_limit==LV_WIDE_PAGES){
        mnt->log_window_bhs=kcalloc(LV_WIDE_PAGES,sizeof(*mnt->log_window_bhs),GFP_NOFS);
        if(!mnt->log_window_bhs)return -ENOMEM;
    }
    sw=kvzalloc(sizeof(*sw),GFP_NOFS);if(!sw)return -ENOMEM;''')
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]};assert changed=={'vfs.c','native_validation.h','native_validation_log.rs','standard_kernel.h'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args();print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
