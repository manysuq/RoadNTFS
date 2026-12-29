#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate exact complete RO cohort comparison built on the #83 gate."""
import argparse,hashlib,importlib.util,json,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('capture83',HERE.parent/'standard-direct-capture'/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    origin=base.stage(out)
    def sub(name,old,new,n=1):
        p=out/name;s=p.read_text();assert s.count(old)==n,(name,old[:80],s.count(old),n);p.write_text(s.replace(old,new))
    v='vfs.c';s='standard_kernel.h';c='direct_capture_kernel.h';r='direct_capture_ffi.rs'
    sub(v,'#define RNTFS_NAME "rntfscohort"','#define RNTFS_NAME "rntfscohortcmp"')
    for q in (out/v,out/s):q.write_text(q.read_text().replace('standard_native_audit','standard_native_compare'))
    sub(r,'capture::{self,Workspace,ReadExact}','capture::{self,Workspace,ReadExact,ReadSpan}')
    sub(r,'pub extern "C" fn rntfs_direct_workspace_size()->usize{size_of::<Workspace<\'static>>()}',
        '''pub extern "C" fn rntfs_direct_workspace_size()->usize{size_of::<Workspace<'static>>()}
#[no_mangle]
pub extern "C" fn rntfs_direct_plan_capacity()->usize{capture::MAX_PLAN}''')
    sub(r,'work_len:usize,report:*mut u64)->i32{','work_len:usize,report:*mut u64,plan:*mut ReadSpan,plan_cap:usize,plan_count:*mut usize)->i32{')
    sub(r,'layout.is_null()||work.is_null()||report.is_null()||len==0||len>capture::MAX_BUNDLE||',
        '''layout.is_null()||work.is_null()||report.is_null()||plan.is_null()||plan_count.is_null()||
        plan_cap!=capture::MAX_PLAN||(plan as usize)%align_of::<ReadSpan>()!=0||
        (plan_count as usize)%align_of::<usize>()!=0||len==0||len>capture::MAX_BUNDLE||''')
    sub(r,'let mut reader=Reader(ctx);','''let mut reader=Reader(ctx);
    unsafe{*plan_count=0;core::ptr::write_bytes(plan,0,plan_cap);}
    let spans=unsafe{slice::from_raw_parts_mut(plan,plan_cap)};''')
    sub(r,'match capture::capture(bytes,out,digest,identity,KernelSha{bytes,pos:0},&mut reader,w,false){\n        Ok(x)=>{',
        '''match capture::capture_plan(bytes,out,digest,identity,KernelSha{bytes,pos:0},&mut reader,w,false,spans){
        Ok((x,n))=>{
            unsafe{*plan_count=n;}''')
    sub(c,'extern size_t rntfs_direct_workspace_size(void);',
        '''extern size_t rntfs_direct_workspace_size(void);
struct direct_read_span;''')
    sub(c,'extern int rntfs_direct_capture_verify(void *,const u8 *,const u8 *,size_t,u8 *,const u64 *,void *,size_t,u64 *);',
        'extern int rntfs_direct_capture_verify(void *,const u8 *,const u8 *,size_t,u8 *,const u64 *,void *,size_t,u64 *,struct direct_read_span *,size_t,size_t *);')
    sub(c,'static int direct_mount_capture(struct super_block *sb,struct typed_work *w)',
        '#include "direct_compare_kernel.h"\nstatic int direct_mount_capture(struct super_block *sb,struct typed_work *w)')
    sub(c,'void *work=NULL;u8 *live_bytes=NULL;int rc=-ENOMEM;',
        '''void *work=NULL;u8 *live_bytes=NULL;struct direct_read_span *plan=NULL;
    size_t plan_cap=rntfs_direct_plan_capacity(),count=0;int rc=-ENOMEM;''')
    sub(c,'if(!direct_seed||!direct_seed_len||!ws||ws>65536)return -EOPNOTSUPP;',
        'if(!direct_seed||!direct_seed_len||!ws||ws>65536||!plan_cap||plan_cap>512)return -EOPNOTSUPP;')
    sub(c,'if(!work||!live_bytes)goto out;','plan=kvcalloc(plan_cap,sizeof(*plan),GFP_NOFS);if(!work||!live_bytes||!plan)goto out;')
    sub(c,'rntfs_direct_capture_verify(sb,direct_seed,direct_pin,direct_seed_len,live_bytes,ids,work,ws,report);',
        'rntfs_direct_capture_verify(sb,direct_seed,direct_pin,direct_seed_len,live_bytes,ids,work,ws,report,plan,plan_cap,&count);')
    sub(c,'out:\n    kvfree(live_bytes);kvfree(work);return rc;',
        '''    rc=direct_compare_experiment(sb,plan,count,live_bytes,direct_seed_len);
out:
    kvfree(plan);kvfree(live_bytes);kvfree(work);return rc;''')
    shutil.copyfile(HERE/'direct_compare_kernel.h',out/'direct_compare_kernel.h')
    return {'baseline':origin,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.rglob('*'))if p.is_file()}}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))

