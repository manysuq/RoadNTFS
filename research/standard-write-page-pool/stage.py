#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate bounded cold order-0 allocation experiment; no I/O semantics change."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-read-window'
def stage(out):
    sp=importlib.util.spec_from_file_location('std_read_window_alloc',P/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate']
    expected=json.loads((P/'staged-sources.json').read_text())['candidate']
    assert original==expected,'prior read-window source drift'
    def sub(n,a,b):
        p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    sub('vfs.c','#include <linux/errseq.h>', '#include <linux/errseq.h>\n#include <linux/gfp.h>\n#include <linux/nodemask.h>\n#include <linux/cpuset.h>')
    sub('vfs.c','module_param(standard_read_wave,bool,0400);',
        '''module_param(standard_read_wave,bool,0400);
#define SDP_MAX 32u
static unsigned int standard_write_pool_pages,standard_write_pool_probe;
module_param(standard_write_pool_pages,uint,0400);
module_param(standard_write_pool_probe,uint,0400);''')
    sub('vfs.c','struct rntfs_sb {','''struct rntfs_sb {
    /* Only the pinned synchronous writer under inode i_rwsem owns it. */
    struct {
        const struct kiocb *owner;
        struct task_struct *task;
        loff_t start,end;
        struct page *page[SDP_MAX];
        unsigned n;
        u64 requests,active,policy_or_small,grabs,hits,misses,alloc_calls,requested,allocated;
        u64 short_alloc,max_live,inserted,released,fallback,collisions,add_errors;
        u64 probe_empty,probe_collision;
    } sdp;''')
    sub('vfs.c','#include "guest_swap_kernel.h"',
        '#include "write_page_pool.h"\n#include "guest_swap_kernel.h"')
    sub('vfs.c','    folio=filemap_grab_folio(mapping,pos>>PAGE_SHIFT);',
        '    folio=sdp_grab(iocb,mapping,pos,len);')
    sub('guest_swap_kernel.h','    WRITE_ONCE(data->write_verified,true);\n    mutex_unlock(&mnt->write_lock);',
        '    WRITE_ONCE(data->write_verified,true);\n    rc=sdp_start(iocb,count);if(rc)goto refuse;\n    mutex_unlock(&mnt->write_lock);')
    sub('guest_swap_kernel.h','    rc=generic_perform_write(iocb,from);',
        '    rc=generic_perform_write(iocb,from);\n    sdp_finish(iocb);')
    sub('standard_kernel.h','    if((standard_read_window_pages!=32',
        '''    if((standard_write_pool_pages!=0&&standard_write_pool_pages!=8&&standard_write_pool_pages!=32)||
       standard_write_pool_probe>2||(standard_write_pool_probe&&!standard_write_pool_pages)||
       (standard_write_pool_pages&&(!mnt->standard_normal_fast_requested||!standard_normal_contract_fast||!standard_direct_folio)))return -EINVAL;
    if((standard_read_window_pages!=32''')
    sub('standard_kernel.h','    if(standard_read_wave)pr_info("STANDARD_READ_WINDOW',
        '''    if(standard_write_pool_pages)
        pr_info("STANDARD_WRITE_POOL window=%u probe=%u requests=%llu active=%llu policy_or_small=%llu grabs=%llu hits=%llu misses=%llu alloc_calls=%llu requested=%llu allocated=%llu short_alloc=%llu max_live=%llu inserted=%llu released=%llu fallback=%llu collisions=%llu add_errors=%llu probe_empty=%llu probe_collision=%llu pending=%u owner=%u\\n",
            standard_write_pool_pages,standard_write_pool_probe,
            mnt->sdp.requests,mnt->sdp.active,mnt->sdp.policy_or_small,mnt->sdp.grabs,mnt->sdp.hits,mnt->sdp.misses,
            mnt->sdp.alloc_calls,mnt->sdp.requested,mnt->sdp.allocated,mnt->sdp.short_alloc,mnt->sdp.max_live,
            mnt->sdp.inserted,mnt->sdp.released,mnt->sdp.fallback,mnt->sdp.collisions,mnt->sdp.add_errors,
            mnt->sdp.probe_empty,mnt->sdp.probe_collision,mnt->sdp.n,mnt->sdp.owner!=NULL);
    if(standard_read_wave)pr_info("STANDARD_READ_WINDOW''')
    # Keep the exact trailing byte of the compiled evidence header.
    (out/'write_page_pool.h').write_bytes((H/'write_page_pool.h').read_bytes()+b'\n')
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]}
    assert changed=={'vfs.c','guest_swap_kernel.h','standard_kernel.h','write_page_pool.h'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
