#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from pathlib import Path
import sys
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'compact-joint-fixed'))
import joint as j
def setup(src,f):
    j.setup(src,f);surgery(src)
def surgery(src):
    p=src/'guest_swap_kernel.h';p.write_text(p.read_text()+'\n'+(D/'route.h').read_text());p=src/'vfs.c';s=p.read_text()
    s=j.R(s,'struct rntfs_sb {','struct rntfs_sb {\n    struct mutex jf_admission;');s=j.R(s,'mutex_init(&mount->write_lock);','mutex_init(&mount->jf_admission);mutex_init(&mount->write_lock);')
    s=j.R(s,'    return (iocb->ki_flags & IOCB_DSYNC) ? jf_write(iocb,from) : typed_buffered_write_iter(iocb,from);','    return jf_admit(iocb,from);');p.write_text(s)
