#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate explicitly scoped ordinary Standard synthetic mount."""
import argparse,hashlib,importlib.util,json,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('projection87',HERE.parent/'standard-direct-projection'/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    origin=base.stage(out)
    def sub(name,old,new,n=1):
        p=out/name;s=p.read_text();assert s.count(old)==n,(name,old[:90],s.count(old),n);p.write_text(s.replace(old,new))
    p='direct_native/parent.rs';r='direct_native/capture.rs';f='direct_local_ffi.rs'
    w='direct_writer_kernel.h';s='standard_kernel.h';c='direct_capture_kernel.h';v='vfs.c'
    # Capture actual ancestry from the independent full validated native
    # walk, not a guessed coordinate. Walk equality includes full path.
    sub(p,'struct Walk{found:Found,keys:usize,pages:usize,depth:usize}',
        'struct Walk{found:Found,keys:usize,pages:usize,depth:usize,path:[usize;MAX_DEPTH],path_len:usize}')
    sub(p,'    let mut keys=0usize;let mut found=None;',
        '    let mut keys=0usize;let mut found=None;let mut path=[ROOT;MAX_DEPTH];let mut path_len=0usize;')
    sub(p,'            found=Some(Found{node:frame.node,dup:at+8});',
        '''            found=Some(Found{node:frame.node,dup:at+8});
            path_len=depth;
            for (dst,f) in path[..depth].iter_mut().zip(&stack[..depth]){*dst=f.node;}''')
    sub(p,'Ok(Walk{found:found.ok_or(Error::Identity)?,keys,pages:pages.len(),depth:max_depth})',
        'Ok(Walk{found:found.ok_or(Error::Identity)?,keys,pages:pages.len(),depth:max_depth,path,path_len})')
    sub(p,'    keys:usize,pages:usize,depth:usize,\n}', '    keys:usize,pages:usize,depth:usize,path:[usize;MAX_DEPTH],path_len:usize,\n}')
    sub(p,'    pub fn tree_shape(&self)->(usize,usize,usize){(self.keys,self.pages,self.depth)}',
        '''    pub fn tree_shape(&self)->(usize,usize,usize){(self.keys,self.pages,self.depth)}
    pub fn ordinary_path(&self)->&[usize]{
        if self.path_len>MAX_DEPTH||self.path_len<2||self.path[0]!=ROOT{return &[];}
        &self.path[1..self.path_len]
    }''')
    sub(p,'        keys:c.admission.keys,pages:c.admission.pages,depth:c.admission.depth})',
        '        keys:c.admission.keys,pages:c.admission.pages,depth:c.admission.depth,path:c.walk.path,path_len:c.walk.path_len})')
    for dst,src in [(r,'scope.rs'),(f,'scope_ffi.rs')]:
        path=out/dst;path.write_text(path.read_text()+'\n'+(HERE/src).read_text())
    # New name, option, module parameter and additional explicit trusted
    # contract grant; no old stage can silently enter this mode.
    sub(v,'#define RNTFS_NAME "rntfsdirectstd"','#define RNTFS_NAME "rntfsstdord"')
    sub(v,'strcmp(p->key,"standard_native_direct")','strcmp(p->key,"standard_native_ordinary")')
    sub(s,'module_param(standard_native_direct,bool,0400);',
        '''module_param(standard_native_direct,bool,0400);
static bool standard_native_ordinary,ordinary_scope_shadow;
module_param(standard_native_ordinary,bool,0400);
module_param(ordinary_scope_shadow,bool,0400);''')
    sub(c,'static bool direct_rw_grant __ro_after_init;',
        'static bool direct_rw_grant __ro_after_init;\nstatic bool ordinary_grant __ro_after_init;')
    sub(c,'    direct_rw_grant=true;', '''    direct_rw_grant=true;
    if(!standard_native_ordinary)return -EOPNOTSUPP;
    rc=direct_read_initramfs("/roadntfs-ordinary-contract",grant,sizeof(grant));
    if(rc)return rc;
    if(memcmp(grant,"ORDINARY-NTFS-L1",sizeof(grant)))return -EKEYREJECTED;
    ordinary_grant=true;''')
    sub(c,'return standard_native_direct&&direct_rw_grant&&mnt&&mnt->profile&&mnt->experimental_overwrite&&',
        'return standard_native_direct&&standard_native_ordinary&&direct_rw_grant&&ordinary_grant&&mnt&&mnt->profile&&mnt->experimental_overwrite&&')
    sub(s,'||!standard_native_direct||ownership_cut', '||!standard_native_direct||!standard_native_ordinary||!ordinary_grant||ownership_cut')
    sub(s,'    if((standard_validation_shadow&&', '    if(ordinary_scope_shadow!=direct_projection_shadow||ordinary_scope_shadow!=direct_locator_shadow)return -EOPNOTSUPP;\n    if((standard_validation_shadow&&')
    sub(w,'    bool dirty,prepared;', '''    bool dirty,prepared;
    struct direct_read_span *ordinary_scope;size_t ordinary_count,ordinary_path;
    u64 ordinary_ns,ordinary_calls,ordinary_bytes,ordinary_pages,ordinary_hot,ordinary_fallback,ordinary_batches;
    u64 ordinary_shadow_ns,ordinary_shadow_calls;''')
    sub(w,'extern size_t rntfs_direct_candidate_size(void);',
        '''extern size_t rntfs_direct_candidate_size(void);
extern int rntfs_direct_ordinary_scope(const u8 *,const u8 *,size_t,const u64 *,const struct direct_read_span *,size_t,
    const void *,size_t,struct direct_read_span *,size_t,size_t *,size_t *);''')
    sub(w,'kvfree(d->live);kvfree(d->plan);kvfree(d->candidate);kvfree(d->future);',
        'kvfree(d->live);kvfree(d->plan);kvfree(d->ordinary_scope);kvfree(d->candidate);kvfree(d->future);')
    sub(w,'    d->live=kvmalloc(d->len,GFP_NOFS);d->plan=kvcalloc(d->plan_cap,sizeof(*d->plan),GFP_NOFS);',
        '''    d->live=kvmalloc(d->len,GFP_NOFS);d->plan=kvcalloc(d->plan_cap,sizeof(*d->plan),GFP_NOFS);
    d->ordinary_scope=kvcalloc(d->plan_cap,sizeof(*d->ordinary_scope),GFP_NOFS);
    if(!d->ordinary_scope)goto out;''')
    sub(w,'    d->locator_ready=true;',
        '''    d->locator_ready=true;
    {
        u64 bytes=0,pages=0;size_t i;u8 scope_sha[32];
        rc=rntfs_direct_ordinary_scope(direct_seed,d->live,d->len,d->ids,d->plan,d->count,d->locator,d->ls,
            d->ordinary_scope,d->plan_cap,&d->ordinary_count,&d->ordinary_path);if(rc)goto out;
        if(!d->ordinary_count||d->ordinary_count>d->plan_cap||!d->ordinary_path||d->ordinary_path>7){rc=-EUCLEAN;goto out;}
        for(i=0;i<d->ordinary_count;i++){
            bytes+=d->ordinary_scope[i].bytes;pages+=DIV_ROUND_UP(d->ordinary_scope[i].bytes,B);
        }
        static_assert(sizeof(struct direct_read_span)==24);
        sha256((const u8 *)d->ordinary_scope,d->ordinary_count*sizeof(*d->ordinary_scope),scope_sha);
        pr_info("DIRECT_ORDINARY_SCOPE spans=%zu bytes=%llu pages=%llu path=%zu sha=%*phN\\n",
            d->ordinary_count,bytes,pages,d->ordinary_path,32,scope_sha);
    }''')
    sub(s,'#include "direct_projection_kernel.h"','#include "direct_projection_kernel.h"\n#include "ordinary_kernel.h"')
    sub(s,'rc=direct_admission(sb,sw);if(rc)return rc;','rc=direct_ordinary_admission(sb,sw);if(rc)return rc;')
    sub(s,'rc=direct_admission(sb,mnt->standard_work);','rc=direct_ordinary_admission(sb,mnt->standard_work);')
    sub(s,'    pr_info("DIRECT_STANDARD_MOUNT log_empty=1 native_exact=1 synthetic_only=1\\n");',
        '    pr_info("DIRECT_STANDARD_MOUNT log_empty=1 native_exact=1 synthetic_only=1 ordinary_no_external_writer=1\\n");')
    sub(s,'        struct direct_state *d=mnt->direct_state;\n        pr_info("DIRECT_PROJECTION_SUMMARY',
        '''        struct direct_state *d=mnt->direct_state;
        pr_info("DIRECT_ORDINARY_SUMMARY calls=%llu ns=%llu bytes=%llu pages=%llu hot=%llu fallback=%llu batches=%llu shadow_calls=%llu shadow_ns=%llu shadow=%u\\n",
            d->ordinary_calls,d->ordinary_ns,d->ordinary_bytes,d->ordinary_pages,d->ordinary_hot,d->ordinary_fallback,
            d->ordinary_batches,d->ordinary_shadow_calls,d->ordinary_shadow_ns,ordinary_scope_shadow);
        pr_info("DIRECT_PROJECTION_SUMMARY''')
    shutil.copyfile(HERE/'ordinary_kernel.h',out/'ordinary_kernel.h')
    return {'baseline':origin,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.rglob('*'))if p.is_file()}}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))

