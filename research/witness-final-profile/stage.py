#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Isolated ordinary #69 hot-path timing, with disabled-instrumentation control."""
from pathlib import Path
import argparse,subprocess,sys
h=Path(__file__).resolve().parent
METRICS=('publish','alloc','plan','expected','admit','cursor','home','parser','proof','source',
         'open','data','data_wait','decision','d_wait','drain','close','pwrite','fsync','writepages','commit','open_first','open_active')
def stage(out):
    subprocess.run([sys.executable,h.parent/'witness-census'/'stage.py','--out',out],check=True)
    def sub(name,old,new,n=1):
        p=out/name;s=p.read_text();assert s.count(old)==n,(name,old[:80],s.count(old));p.write_text(s.replace(old,new))
    v='vfs.c';g='guest_swap_kernel.h';wire='session_state.h';pool='pool_map.h'
    # The array dimension in the complete mount struct precedes the enum.
    # All fields start zero and are reset before typed_ready is published.
    sub(v,'u64 census_spans,census_pages,census_hot,census_fallback,census_batches;',
        'u64 census_spans,census_pages,census_hot,census_fallback,census_batches;\n    atomic64_t fp_ns[%d],fp_calls[%d];'%(len(METRICS),len(METRICS)))
    fmt='WS_FINAL_PROFILE '+' '.join(k+'_ns=%llu '+k+'_calls=%llu' for k in METRICS)+'\\n'
    values=',\n        '.join('(unsigned long long)atomic64_read(&mnt->fp_ns[FP_%s]),(unsigned long long)atomic64_read(&mnt->fp_calls[FP_%s])'%(k.upper(),k.upper()) for k in METRICS)
    sub(v,'#include "guest_swap_kernel.h"', '''/* Lab-only observational timing. Disabled control executes same
 * validation and I/O; no saved result feeds the actual write path. */
enum fp_metric {'''+','.join('FP_'+m.upper() for m in METRICS)+''',FP_MAX};
static bool ws_final_profile;
module_param(ws_final_profile,bool,0400);
static inline u64 fp_now(struct rntfs_sb *mnt)
{
    return ws_final_profile&&mnt&&mnt->typed_ready?ktime_get_ns():0;
}
static inline void fp_add(struct rntfs_sb *mnt,enum fp_metric m,u64 t)
{
    if(t){atomic64_add(ktime_get_ns()-t,&mnt->fp_ns[m]);atomic64_inc(&mnt->fp_calls[m]);}
}
static void fp_dump(struct rntfs_sb *mnt)
{
    if(ws_final_profile)pr_info("'''+fmt+'''",
        '''+values+''');
}
#include "guest_swap_kernel.h"''')
    # Wrap functions in-place. Identify matching outer lexical brace,
    # ignoring comments and literals. No module state changes from wrappers.
    import re
    def wrap(name,sig,func,call,mnt,metric):
        p=out/name;s=p.read_text();assert s.count(sig)==1,(name,func)
        a=s.index(sig);i=s.index('{',a+len(sig));depth=0
        # Find function's outer close using token scan (C comments/literals ignored).
        token=re.compile(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[{}]',re.S)
        for t in token.finditer(s,i):
            if t[0]=='{':depth+=1
            elif t[0]=='}':
                depth-=1
                if depth==0:
                    j=t.end();break
        else:raise ValueError(func)
        wrapper=sig+'\n{\n    struct rntfs_sb *fm='+mnt+';\n    u64 t=fp_now(fm);'+('ssize_t' if sig.startswith('static ssize_t') else 'int')+' rc='+func+'_fp_impl('+call+');\n    fp_add(fm,FP_'+metric.upper()+',t);return rc;\n}'
        old=s[a:j];p.write_text(s[:a]+old.replace(func+'(',func+'_fp_impl(',1)+'\n'+wrapper+s[j:])
    wrap(g,'static int ws_expected(struct rntfs_sb *mnt,struct typed_work *w,u64 epoch)','ws_expected','mnt,w,epoch','mnt','expected')
    wrap(g,'static int ws_checkpoint(struct rntfs_sb *mnt,struct typed_work *w)','ws_checkpoint','mnt,w','mnt','cursor')
    wrap(g,'static int native_future_admit(struct inode *inode,struct typed_work *w,void *future,size_t mapsz)','native_future_admit','inode,w,future,mapsz','inode->i_sb->s_fs_info','admit')
    wrap(g,'static int home_check(struct super_block *sb,struct typed_work *w,const u8 *old,const u8 *new,bool mixed)','home_check','sb,w,old,new,mixed','sb->s_fs_info','home')
    wrap(g,'static int prove_future(struct rntfs_sb *mnt,const u8 *mask,const void *future)','prove_future','mnt,mask,future','mnt','proof')
    wrap(wire,'static int ss_open(struct super_block *sb,struct typed_work *w)','ss_open','sb,w','sb->s_fs_info','open')
    sub(wire,'    u64 t=fp_now(fm);int rc=ss_open_fp_impl(sb,w);\n    fp_add(fm,FP_OPEN,t);return rc;',
        '    bool already_open=fm->ss_serial&1;u64 t=fp_now(fm);int rc=ss_open_fp_impl(sb,w);\n    fp_add(fm,FP_OPEN,t);fp_add(fm,already_open?FP_OPEN_ACTIVE:FP_OPEN_FIRST,t);return rc;')
    wrap(wire,'static int ss_close(struct super_block *sb,struct typed_work *w)','ss_close','sb,w','sb->s_fs_info','close')
    wrap(wire,'static int ss_decide(struct super_block *sb,struct typed_work *w,struct ss_rec *d,u64 next,u32 payload)','ss_decide','sb,w,d,next,payload','sb->s_fs_info','decision')
    wrap(pool,'static int wf_data(struct super_block *sb,const u8 *view,const struct rntfs_buffered_batch *batch)','wf_data','sb,view,batch','sb->s_fs_info','data')
    wrap(g,'static int typed_drain_locked(struct rntfs_sb *mnt,const char *who)','typed_drain_locked','mnt,who','mnt','drain')
    wrap(g,'static int typed_publish_locked(struct inode *inode,struct rntfs_buffered_batch *batch)','typed_publish_locked','inode,batch','inode->i_sb->s_fs_info','publish')
    wrap(g,'static int typed_buffered_commit(struct address_space *mapping,struct rntfs_buffered_batch *b)','typed_buffered_commit','mapping,b','mapping->host->i_sb->s_fs_info','commit')
    wrap(g,'static ssize_t typed_buffered_write_iter(struct kiocb *iocb,struct iov_iter *from)','typed_buffered_write_iter','iocb,from','file_inode(iocb->ki_filp)->i_sb->s_fs_info','pwrite')
    wrap(v,'static int rntfs_fsync(struct file *file, loff_t start, loff_t end, int datasync)','rntfs_fsync','file,start,end,datasync','file_inode(file)->i_sb->s_fs_info','fsync')
    wrap(v,'static int rntfs_buffered_writepages(struct address_space *mapping,struct writeback_control *wbc)','rntfs_buffered_writepages','mapping,wbc','mapping->host->i_sb->s_fs_info','writepages')
    sub(g,'    a=kzalloc(sizeof(*a),GFP_NOFS);w=ws_work_get(mnt);future=kvzalloc(mapsz,GFP_NOFS);',
          '    u64 fp_t=fp_now(mnt);\n    a=kzalloc(sizeof(*a),GFP_NOFS);w=ws_work_get(mnt);future=kvzalloc(mapsz,GFP_NOFS);')
    sub(g,'    decision=kvzalloc(sizeof(*decision),GFP_NOFS);if(!decision){rc=-ENOMEM;goto out;}',
          '    decision=kvzalloc(sizeof(*decision),GFP_NOFS);if(!decision){rc=-ENOMEM;goto out;}\n    fp_add(mnt,FP_ALLOC,fp_t);')
    sub(g,'    if(!ps_valid(mnt->profile,w->prior))goto out;',
          '    fp_t=fp_now(mnt);\n    if(!ps_valid(mnt->profile,w->prior))goto out;')
    sub(g,'    w->old_layout=mnt->typed_layout;\n    w->new_layout=w->old_layout+!fixed;',
          '    fp_add(mnt,FP_PLAN,fp_t);\n    w->old_layout=mnt->typed_layout;\n    w->new_layout=w->old_layout+!fixed;')
    sub(g,'    rc=rntfs_cache_file_checked_record(mnt->parser,inode->i_generation,w->decoded,future,mapsz,w->a);',
          '    u64 fp_t=fp_now(mnt);\n    rc=rntfs_cache_file_checked_record(mnt->parser,inode->i_generation,w->decoded,future,mapsz,w->a);\n    fp_add(mnt,FP_PARSER,fp_t);')
    sub(g,'    rc=native_future_admit(inode,w,future,mapsz);if(rc)goto out;',
          '    rc=native_future_admit(inode,w,future,mapsz);if(rc)goto out;\n    fp_t=fp_now(mnt);')
    sub(g,'    rc=ss_open(sb,w);if(rc)goto out;',
          '    fp_add(mnt,FP_SOURCE,fp_t);\n    rc=ss_open(sb,w);if(rc)goto out;')
    sub(pool,' sent=true;\n blk_start_plug(&plug);',
          ' sent=true;\n u64 fp_t=fp_now(mnt);\n blk_start_plug(&plug);')
    sub(pool,' /* Only publish clean uptodate cache buffers',' fp_add(mnt,FP_DATA_WAIT,fp_t);\n /* Only publish clean uptodate cache buffers')
    sub(g,'    blk_start_plug(&plug);for(i=0;i<2;i++)submit_bio(span[i].bio);',
          '    u64 fp_t=fp_now(mnt);\n    blk_start_plug(&plug);for(i=0;i<2;i++)submit_bio(span[i].bio);')
    sub(g,'    }\nout:\n    while(locked)unlock_buffer(bh[--locked]);',
          '    }\n    fp_add(mnt,FP_D_WAIT,fp_t);\nout:\n    while(locked)unlock_buffer(bh[--locked]);')
    sub(g,'    mnt->typed_ready=true;mnt->redo_buffered=true;mnt->redo_buffered_full_page=true;',
          '    for(unsigned fp_i=0;fp_i<FP_MAX;fp_i++){atomic64_set(&mnt->fp_ns[fp_i],0);atomic64_set(&mnt->fp_calls[fp_i],0);}\n    mnt->typed_ready=true;mnt->redo_buffered=true;mnt->redo_buffered_full_page=true;')
    sub(g,'    mnt->typed_ready=false;\n    pr_info("WS_CENSUS_COUNTS',
          '    fp_dump(mnt);\n    mnt->typed_ready=false;\n    pr_info("WS_CENSUS_COUNTS')
    sub(g,'if((ws_census&&!ws_wave)',
          'if((ws_final_profile&&!ws_census)||(ws_census&&!ws_wave)')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    stage(p.parse_args().out.absolute())
