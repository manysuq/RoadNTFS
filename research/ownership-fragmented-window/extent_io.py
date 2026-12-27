#!/usr/bin/env python3
"""Same on-volume states, causal fence order, DATA validation and fresh-owner proof."""
from pathlib import Path
import tempfile,os
import runtime_time as stamped
fw=stamped.fw;rg=fw.rg;R=fw.R
wire=stamped.wire;prep=stamped.prep
def build(dst,base=stamped):
 base.build(dst)
 p=dst/'vfs.c';s=R(p.read_text(),'    struct rntfs_dirtystamp {','    struct ew_work *extent_io;\n    struct rntfs_dirtystamp {')
 s=R(s,'    kvfree(mnt->time_folio);mnt->time_folio=NULL;', '''    if(mnt->extent_io){
        struct ew_work *w=mnt->extent_io;
        pr_info("EXTENT_IO_ORDINARY batches=%llu blocks=%llu bios=%llu prepare_ns=%llu copy_ns=%llu device_ns=%llu\\n",w->batches,w->blocks,w->bios,w->prepare_ns,w->copy_ns,w->device_ns);
        kvfree(w);mnt->extent_io=NULL;
    }
    kvfree(mnt->time_folio);mnt->time_folio=NULL;''');p.write_text(s)
 p=dst/'pool_map.h';s=R(p.read_text(),'static int wf_data(', 'static int wf_data_small(');p.write_text(s+'\n'+(fw.D/'extent_io.h').read_text())
 p=dst/'guest_swap_kernel.h';s=p.read_text();s=R(s,'    mnt->time_folio=kvcalloc(', '''    if(extent_submit){mnt->extent_io=kvzalloc(sizeof(*mnt->extent_io),GFP_NOFS);if(!mnt->extent_io)return -ENOMEM;}
    mnt->time_folio=kvcalloc(''');p.write_text(s)
if __name__=='__main__':
 with tempfile.TemporaryDirectory()as tmp:
  p=Path(tmp)/'module';build(p);rg.base.build(p,Path(os.environ['RK_SWAP_MODULES']))
 print('EXTENT_SUBMISSION_KERNEL_BUILT')
