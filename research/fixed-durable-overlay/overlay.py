#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from pathlib import Path
import sys
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'fixed-session-open'))
import fixed_session as fg
u=fg.u;r=fg.r;l=fg.l
def setup(src,f):
    fg.setup(src,f)
    p=src/'vfs.c';v=r.replace1(p.read_text(),'    u64 fx_guard_seq;', '    u64 fx_guard_seq;\n    struct fp_pending *fx_pending;')
    v=r.replace1(v,'            rc=rntfs_cached_read(sb,mnt->parser,data->parser,data->resident,pos,mnt->redo_scratch,n);','''            rc=fp_read_locked(inode,pos,n,mnt->redo_scratch);
            if(!rc)rc=rntfs_cached_read(sb,mnt->parser,data->parser,data->resident,pos,mnt->redo_scratch,n);''');p.write_text(v)
    p=src/'guest_swap_kernel.h';s=p.read_text()
    s=r.replace1(s,'static bool fixed_session=true;','static bool fp_async=true;\nmodule_param(fp_async,bool,0400);\nstatic bool fixed_session=true;')
    s=r.replace1(s,'static int fg_check(', (D/'pending.h').read_text()+'\nstatic int fg_check(')
    s=r.replace1(s,'    bool consumed=false,mutating=false,invalidating=false,locked=false,clean=false;','''    struct fp_pending *stage=NULL;
    bool consumed=false,mutating=false,invalidating=false,locked=false,clean=false;''')
    s=r.replace1(s,'    if(!w||!input){rc=-ENOMEM;goto free;}','''    if(fp_async)stage=kzalloc(sizeof(*stage),GFP_NOFS);
    if(stage)stage->fresh=kvzalloc(sizeof(*w),GFP_NOFS);
    if(!w||!input||(fp_async&&(!stage||!stage->fresh))){rc=-ENOMEM;goto free;}''')
    s=r.replace1(s,'    rc=typed_drain_locked(mnt,"before-fixed");if(rc)goto out;','''    rc=typed_drain_locked(mnt,"before-fixed");if(rc)goto out;
    if(fp_async&&!mnt->typed_pin){mnt->typed_pin=igrab(inode);if(!mnt->typed_pin){rc=-ESTALE;goto out;}}
    if((mnt->typed_pin&&mnt->typed_pin!=inode)||mnt->typed_pending||mnt->fx_pending){rc=-EUCLEAN;goto out;}''')
    s=r.replace1(s,'    rc=fx_finish(sb,w,&s,true);if(rc)goto out;','''    if(!fp_async){rc=fx_finish(sb,w,&s,true);if(rc)goto out;}else{
    /* No further allocations after FIX_ACTIVE. All previous cached pages
     * were invalidated before taking the mount lock. Expose data while
     * the invalidate lock is still held and before returning the ACK. */
    stage->s=s;stage->r=r;stage->published=w;w=NULL;mnt->fx_pending=stage;stage=NULL;
    mnt->fx_guard_seq=0;
    mod_delayed_work(system_dfl_wq,&mnt->typed_drain_work,msecs_to_jiffies(typed_delay_ms));
    pr_info("FP_ACK seq=%llu first=%llu pages=%u\\n",s.seq,r.off/B,r.n);}''')
    s=r.replace1(s,'    kvfree(w);kvfree(input);return rc;','    fp_drop(stage);kvfree(w);kvfree(input);return rc;')
    s=r.replace1(s,'    if(!a)return 0;\n    if(mnt->write_failed)return -EIO;','''    if(mnt->fx_pending)return a?-EUCLEAN:fp_drain(mnt,who);
    if(!a)return 0;
    if(mnt->write_failed)return -EIO;''')
    s=r.replace1(s,'if(!mnt->redo_closing&&mnt->typed_pending&&!mnt->write_failed){','if(!mnt->redo_closing&&(mnt->typed_pending||mnt->fx_pending)&&!mnt->write_failed){')
    s=r.replace1(s,'    a=mnt->typed_pending;mnt->typed_pending=NULL;pin=mnt->typed_pin;','''    /* Only a failed mount can still have pending F here; release volatile
     * memory without changing its durable selected record. */
    fp_drop(mnt->fx_pending);mnt->fx_pending=NULL;
    a=mnt->typed_pending;mnt->typed_pending=NULL;pin=mnt->typed_pin;''')
    p.write_text(s)
def run():
    u.instrument=setup
    old=u.g.runvm;observed=[]
    def record(*a,**kw):
        log=old(*a,**kw);observed.append(log);return log
    u.g.runvm=record;l.run('split')
    log=next(x for x in observed if 'UNIFIED_LIVE_FULL_PASS' in x)
    import re
    events=[(m[1],int(m[2])) for m in re.finditer(r'FP_(ACK|OVERLAY|DRAIN)(?: actor=[\w-]+)? seq=(\d+)',log)]
    for seq in (5,8,11,17):assert [x for x,s in events if s==seq]==['ACK','OVERLAY','DRAIN'],events
    assert 'FP_DRAIN actor=unmount seq=17' in log
    print('FP_ORDER_CONFIRMED',events,flush=True)
if __name__=='__main__':run()
