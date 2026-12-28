#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Pure completion-wave binary, removing optional elapsed-time probes."""
from pathlib import Path
import sys
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'s-wide-epoch'))
sys.path.insert(0,str(D.parent/'s-phase-profile'))
import wave_candidate
def build(dst):
    wave_candidate.build(dst)
    def replace(name,a,b):
        p=dst/name;s=p.read_text()
        assert s.count(a)==1,(name,a,s.count(a))
        p.write_text(s.replace(a,b))
    replace('vfs.c','''        struct ew_work *w=mnt->extent_io;
        pr_info("EXTENT_IO_ORDINARY batches=%llu blocks=%llu bios=%llu prepare_ns=%llu copy_ns=%llu device_ns=%llu\\n",w->batches,w->blocks,w->bios,w->prepare_ns,w->copy_ns,w->device_ns);
''','')
    replace('vfs.c','        kvfree(w);mnt->extent_io=NULL;','        kvfree(mnt->extent_io);mnt->extent_io=NULL;')
    replace('pool_map.h',' u64 batches,blocks,bios,prepare_ns,copy_ns,device_ns;\n','')
    replace('pool_map.h','struct blk_plug plug;u64 begin=ktime_get_ns(),ready,copied;','struct blk_plug plug;')
    replace('pool_map.h',' ready=ktime_get_ns();\n','')
    replace('pool_map.h',' copied=ktime_get_ns();sent=true;',' sent=true;')
    replace('pool_map.h',''' w->batches++;w->blocks+=n;w->bios+=nspan;
 w->prepare_ns+=ready-begin;w->copy_ns+=copied-ready;w->device_ns+=ktime_get_ns()-copied;
''','')
    assert 'ktime_get_ns' not in (dst/'pool_map.h').read_text()
    assert 'S_RESIDUAL' not in (dst/'guest_swap_kernel.h').read_text()
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    z=p.parse_args().out.absolute()
    assert not z.exists() and not z.is_symlink();build(z)
