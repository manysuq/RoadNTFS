#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary stage attribution; counters are elapsed ns, not CPU cycles."""
from pathlib import Path
import sys
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'s-wide-epoch'))
import wide
import commit_profile
import wave_candidate
def build(dst,wave=False):
    commit_profile.build(dst,base=wave_candidate if wave else wide)
    p=dst/'vfs.c';s=p.read_text()
    def one(a,b):
        nonlocal s
        assert s.count(a)==1,(a,s.count(a));s=s.replace(a,b)
    one('    struct rntfs_dirtystamp {','''    bool sp_data_phase;
    u64 sp_bh_prepare,sp_bh_copy,sp_bh_wait,sp_bh_calls,sp_capture,sp_wb,sp_vfs,sp_restore,sp_close_home,sp_close_session;
    struct rntfs_dirtystamp {''')
    i=s.index('static int rntfs_write_disk_batch(');j=s.index('int rntfs_write_disk_run(',i)
    a=s[i:j].replace('const struct rntfs_sb *mnt =','struct rntfs_sb *mnt =')
    a=a.replace('    u64 end;','    u64 end,t0=0,t1=0,t2=0,t3=0;\n    if(mnt && mnt->sp_data_phase)t0=ktime_get_ns();')
    a=a.replace('    for (i = 0; i < n; i++) {\n        const u8 *bytes','    if(t0)t1=ktime_get_ns();\n    for (i = 0; i < n; i++) {\n        const u8 *bytes')
    a=a.replace('    blk_start_plug(&plug);','    if(t1)t2=ktime_get_ns();\n    blk_start_plug(&plug);')
    a=a.replace('out:\n','    if(t2)t3=ktime_get_ns();\nout:\n')
    a=a.replace('    return rc;','''    if(!rc && t3){
        mnt->sp_bh_calls++;
        mnt->sp_bh_prepare+=t1-t0;
        mnt->sp_bh_copy+=t2-t1;
        mnt->sp_bh_wait+=t3-t2;
    }
    return rc;''')
    s=s[:i]+a+s[j:]
    i=s.index('static int rntfs_buffered_writepages(');j=s.index('static const struct address_space_operations rntfs_buffered_aops',i)
    a=s[i:j].replace('    unsigned int nofs=memalloc_nofs_save();','    unsigned int nofs=memalloc_nofs_save();\n    u64 begin=ktime_get_ns();')
    a=a.replace('        addr=kmap_local_folio(folio,0);memcpy(b->data+b->count*RNTFS_SCRATCH,addr,RNTFS_SCRATCH);kunmap_local(addr);','''        {u64 t=ktime_get_ns();
         addr=kmap_local_folio(folio,0);memcpy(b->data+b->count*RNTFS_SCRATCH,addr,RNTFS_SCRATCH);kunmap_local(addr);
         mnt->sp_capture+=ktime_get_ns()-t;}''').replace('    mutex_unlock(&mnt->buffered_wb_lock);','    mnt->sp_wb+=ktime_get_ns()-begin;\n    mutex_unlock(&mnt->buffered_wb_lock);')
    s=s[:i]+a+s[j:];p.write_text(s)
    p=dst/'guest_swap_kernel.h';s=p.read_text()
    one('    rc=wf_data(sb,w->next,batch);if(rc)goto out;','    mnt->sp_data_phase=true;\n    rc=wf_data(sb,w->next,batch);mnt->sp_data_phase=false;if(rc)goto out;')
    one('    rc=generic_perform_write(iocb,from);','    {u64 t=ktime_get_ns(); rc=generic_perform_write(iocb,from);mnt->sp_vfs+=ktime_get_ns()-t;}')
    one('    if(!mnt->write_failed)rc=typed_drain_locked(mnt,"unmount");else rc=-EIO;','    {u64 t=ktime_get_ns();if(!mnt->write_failed)rc=typed_drain_locked(mnt,"unmount");else rc=-EIO;mnt->sp_close_home+=ktime_get_ns()-t;}')
    one('    if(!rc)rc=ss_shutdown_after_home(sb);','    {u64 t=ktime_get_ns();if(!rc)rc=ss_shutdown_after_home(sb);mnt->sp_close_session+=ktime_get_ns()-t;}')
    one('    mnt->typed_ready=false;','''    pr_info("S_RESIDUAL bh_calls=%llu bh_prepare=%llu bh_copy=%llu bh_wait=%llu capture=%llu wb=%llu vfs=%llu restore=%llu close_home=%llu close_session=%llu\\n",
       mnt->sp_bh_calls,mnt->sp_bh_prepare,mnt->sp_bh_copy,mnt->sp_bh_wait,mnt->sp_capture,mnt->sp_wb,mnt->sp_vfs,mnt->sp_restore,mnt->sp_close_home,mnt->sp_close_session);
    mnt->typed_ready=false;''')
    p.write_text(s)
    p=dst/'session_state.h';s=p.read_text()
    one('    rc=super_restore_vector(sb,w,d);if(rc)goto done;','    {u64 t=ktime_get_ns();rc=super_restore_vector(sb,w,d);mnt->sp_restore+=ktime_get_ns()-t;}if(rc)goto done;');p.write_text(s)
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);p.add_argument('--wave',action='store_true');a=p.parse_args();z=a.out.absolute()
    assert not z.exists() and not z.is_symlink();build(z,a.wave)
