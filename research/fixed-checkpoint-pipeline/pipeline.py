#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from pathlib import Path
import sys,struct
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'unified-range'))
import positive as pos
u=pos.u;r=u.r;t=u.t;g=u.g;N=u.N;B=u.B
def genesis(f):
    b=bytearray(B);b[:8]=b'RNP2FX01';b[8:40]=f['cookie']
    struct.pack_into('<I',b,40,1);struct.pack_into('<I',b,B-4,t.crc(b[:-4]));return bytes(b)
def setup(src,f):
    u.instrument(src,f)
    p=src/'guest_swap_kernel.h';s=p.read_text();h=(D/'protocol.h').read_text();decl='struct p2_mark {u64 seq,tx;u32 state,digest;};'
    assert h.count(decl)==1;h=h.replace(decl,'')
    s=r.replace1(s,'static void typed_shutdown(struct super_block *sb)','static int p2_close(struct super_block *sb);\nstatic void p2_drop(struct p2_hold *p);\nstatic void typed_shutdown(struct super_block *sb)')
    s=r.replace1(s,'    if(!mnt->write_failed)rc=typed_drain_locked(mnt,"unmount");else rc=-EIO;','    if(!mnt->write_failed)rc=p2_close(sb);else rc=-EIO;\n    p2_drop(mnt->p2_pending);mnt->p2_pending=NULL;')
    p.write_text(s+'\n'+h+'\n'+(D/'write.h').read_text())
    p=src/'vfs.c';v=p.read_text()
    v=r.replace1(v,'struct rntfs_sb {',decl+'\nstruct p2_hold;\nstruct rntfs_sb {\n    struct p2_hold *p2_pending;struct p2_mark p2_mark;')
    a='return unified_auto?unified_admit(iocb,from):((unified_fixed || (unified_live && (iocb->ki_flags & IOCB_DSYNC)))?fx_write(iocb,from):typed_buffered_write_iter(iocb,from));'
    v=r.replace1(v,a,'return p2_write(iocb,from);')
    v=r.replace1(v,'rc=swap_mount(sb);if(rc)goto fail;','rc=p2_mount(sb);if(rc)goto fail;')
    v=r.replace1(v,'            rc=rntfs_cached_read(sb,mnt->parser,data->parser,data->resident,pos,mnt->redo_scratch,n);','''            rc=p2_read_locked(inode,pos,n,mnt->redo_scratch);
            if(!rc)rc=rntfs_cached_read(sb,mnt->parser,data->parser,data->resident,pos,mnt->redo_scratch,n);''')
    p.write_text(v)
