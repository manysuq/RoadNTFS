#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Resource-bounded extension to the existing native SI S/COW experiment."""
from pathlib import Path
import sys,struct,os,hashlib
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'ownership-fragmented-window'))
import runtime_time as stamped
fw=stamped.fw;rg=fw.rg;nt=fw.nt;B=4096
MAX_RESERVE=2048
def build(dst):
    stamped.build(dst)
    def replace(name,a,b):
        p=dst/name;s=p.read_text()
        assert s.count(a)==1,(name,a,s.count(a))
        p.write_text(s.replace(a,b))
    replace('swap_fixture.h','#define EN_MAX_RESERVE_PAGES 256u','#define EN_MAX_RESERVE_PAGES 2048u')
    replace('window_ownership.rs','reserve > 256','reserve > 2048')
    replace('guest_swap_rust.rs','pages>[8192,256][i]','pages>[8192,2048][i]')
    # Match the three independent geometry gates. Only captured contiguous
    # runs can be published. Never enlarge old run/descriptor limits.
    replace('guest_swap_kernel.h','static unsigned int typed_delay_ms=30000;', '''/* Resource policy, not wire geometry. Both choices retain the same
 * allocation proof, native owner and durable stage ordering. */
static unsigned int s_window_pages=256;
module_param(s_window_pages,uint,0400);
MODULE_PARM_DESC(s_window_pages,"Bound staged contiguous S pages (1..2048)");
static unsigned int typed_delay_ms=30000;''')
    replace('guest_swap_kernel.h','    mnt->buffered_work=kvzalloc(struct_size(mnt->buffered_work,data,PS_K*B),GFP_NOFS);','''    size_t cap;
    if(!s_window_pages||s_window_pages>EN_MAX_RESERVE_PAGES ||
       PS_K>RNTFS_ARENA_WB_PAGES)return -EOPNOTSUPP;
    cap=min_t(size_t,PS_K,s_window_pages);
    mnt->buffered_work=kvzalloc(struct_size(mnt->buffered_work,data,cap*B),GFP_NOFS);''')
    replace('guest_swap_kernel.h','    mnt->buffered_work->capacity=PS_K;','    mnt->buffered_work->capacity=cap;')
def prep(t,split,v,res,shape,*,comparison_arena=False):
    f=rg.typed.generate(t,split,v,res,fragmented=True,fragment_profile=shape,
        registered_pages=(len(v[0])//B,len(res)//B),comparison_arena=comparison_arena,wide_reserve=True)
    # This is the existing independently pinned synthetic profile, with
    # its actual registered file lengths; no caller/device paths accepted.
    p=bytearray(fw.e.profile(f));p[:8]=b'RTSWGEN1'
    struct.pack_into('<Q',p,24,len(v[0]));struct.pack_into('<Q',p,184,len(res))
    struct.pack_into('<I',p,len(p)-4,rg.typed.crc(p[:-4]))
    with f['image'].open('r+b')as fp:
        for kind,n in [(1,0),(0,4),(2,8)]:
            fp.seek(f['ranges'][2]+n*B)
            fp.write(stamped.wire(f['cookie'],kind,0,0)*2)
        fp.seek(f['ranges'][2]+16*B);fp.write(p);fp.flush();os.fsync(fp.fileno())
    f['regpin']=hashlib.sha256(p).digest()
    return f
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    out=p.parse_args().out.absolute()
    if out.exists() or out.is_symlink():raise ValueError("use new source directory")
    build(out)
