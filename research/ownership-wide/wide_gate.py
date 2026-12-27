#!/usr/bin/env python3
"""Install compact-capacity WB with the same on-disk selector and DATA order."""
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-sliding'))
import sliding_gate as sl
R=sl.R
def instrument(dst,f):
 sl.instrument(dst,f);p=dst/'guest_swap_kernel.h';s=p.read_text()
 s=R(s,'struct_size(mnt->buffered_work,data,SWAP_BYTES)','struct_size(mnt->buffered_work,data,PS_K*B)')
 s=R(s,'mnt->buffered_work->capacity=RNTFS_ARENA_WB_PAGES;','mnt->buffered_work->capacity=PS_K;')
 s=R(s,'mnt->buffered_work->member_capacity=RNTFS_ARENA_WB_MEMBERS;','mnt->buffered_work->member_capacity=min_t(size_t,PS_K,RNTFS_ARENA_WB_MEMBERS);')
 off=s.index('    for(i=0;i<batch->count;i++){\n        size_t v=folio_pos(batch->folios[i])/B;\n        rc=rntfs_write_disk_raw')
 end=s.index('    pr_info("RANGE_DATA',off)
 s=s[:off]+'''    rc=rntfs_sliding_submit_data(sb,w->next,batch);if(rc)goto out;
'''+s[end:]
 off=s.index('static int typed_publish_locked(');s=s[:off]+(HERE/'wide_io.h').read_text()+'\n'+s[off:]
 p.write_text(s)
