#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary positive fixture. Keep canonical native Dirty over contiguous F.
The underlying selector and fixed HOME protocol are exactly version 6.
No new disk format or user disk, and no removal of a selector/data fence."""
from pathlib import Path
import sys
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'unified-range'))
import live_positive as l
u=l.u;r=u.r;original=u.instrument
def setup(src,f):
    original(src,f)
    p=src/'vfs.c';v=r.replace1(p.read_text(),'    struct mutex unified_admission;','    struct mutex unified_admission;\n    u64 fx_guard_seq;');p.write_text(v)
    p=src/'guest_swap_kernel.h';s=p.read_text()
    s=r.replace1(s,'static bool unified_fixed;', '''static bool fixed_session=true;
module_param(fixed_session,bool,0400);
static bool unified_fixed;''')
    s=r.replace1(s,'    if(hooks)swap_pause(34);\n    return guard_write(sb,w,false,false);','''    if(hooks)swap_pause(34);
    if(hooks && fixed_session){
        struct rntfs_sb *mnt=sb->s_fs_info;
        lockdep_assert_held(&mnt->write_lock);
        mnt->fx_guard_seq=s->seq; /* pair(FIX_CLEAN) is stable, HOME byte-verified */
        return 0;
    }
    return guard_write(sb,w,false,false);''')
    s=r.replace1(s,'static int swap_mount(struct super_block *sb)',(D/'guard.h').read_text()+'\nstatic int swap_mount(struct super_block *sb)')
    s=r.replace1(s,'    rc=prepare_view(sb,w,&selected,&clean);if(rc||!clean){if(!rc)rc=-EUCLEAN;goto out;}', '''    rc=prepare_view(sb,w,&selected,&clean);if(rc)goto out;
    rc=fg_check(sb,w,&selected,clean);if(rc)goto out;''')
    s=r.replace1(s,'    rc=guard_write(sb,w,true,false);if(rc)goto out;swap_pause(31);','''    if(!mnt->fx_guard_seq){rc=guard_write(sb,w,true,false);if(rc)goto out;}
    else pr_info("FG_REUSE previous_seq=%llu\\n",mnt->fx_guard_seq);
    swap_pause(31);''')
    s=r.replace1(s,'    rc=prepare_view(sb,w,&selected,&clean);if(rc)goto out;\n    if(!clean){rc=-EUCLEAN;goto out;}','''    rc=prepare_view(sb,w,&selected,&clean);if(rc)goto out;
    rc=fg_check(sb,w,&selected,clean);if(rc)goto out;
    if(mnt->fx_guard_seq){rc=fg_close(sb,w,"before-buffered");if(rc)goto out;}''')
    s=r.replace1(s,'    if(!mnt->write_failed)rc=typed_drain_locked(mnt,"unmount");else rc=-EIO;','''    if(!mnt->write_failed)rc=typed_drain_locked(mnt,"unmount");else rc=-EIO;
    if(!rc&&mnt->fx_guard_seq)rc=fg_close_last(sb);''')
    p.write_text(s)
def main():
    u.instrument=setup
    if len(sys.argv)>1 and sys.argv[1]=='bench':
        import fair
        fair.run()
    else:l.run('split')
if __name__=='__main__':main()
