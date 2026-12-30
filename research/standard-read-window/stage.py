#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate bounded 32/64/128 read-window experiment, same exact read/write semantics."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-read-wave'
def stage(out):
    sp=importlib.util.spec_from_file_location('std_read_wave_window',P/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate']
    expected=json.loads((P/'staged-sources.json').read_text())['candidate']
    assert original==expected,'prior read-wave source drift'
    def sub(n,a,b):
        p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    sub('read_plan.h','#define SRW_MAX 32u','#define SRW_MAX 128u')
    sub('vfs.c','module_param(standard_read_wave,bool,0400);',
        'module_param(standard_read_wave,bool,0400);\nstatic unsigned int standard_read_window_pages=32;\nmodule_param(standard_read_window_pages,uint,0400);')
    sub('read_wave.h','!w->count||w->count>SRW_MAX||typed_map',
        '!w->count||w->count>SRW_MAX||w->count>standard_read_window_pages||typed_map')
    # Workspace is only CPU-owned descriptors/ref arrays, never a DMA
    # data buffer. kvzalloc can fall back to virtual instead of needing
    # a large physically-contiguous allocation.
    sub('read_wave.h','w=kzalloc(sizeof(*w),GFP_NOFS);','w=kvzalloc(sizeof(*w),GFP_NOFS);')
    sub('read_wave.h','if(w->count==SRW_MAX)srw_execute(rac,w);',
        'if(w->count==standard_read_window_pages)srw_execute(rac,w);')
    sub('read_wave.h','    kfree(w);','    kvfree(w);')
    sub('standard_kernel.h','    if(standard_read_wave&&(!mnt->standard_normal_fast_requested',
        '''    if((standard_read_window_pages!=32&&standard_read_window_pages!=64&&standard_read_window_pages!=128)||
       (!standard_read_wave&&standard_read_window_pages!=32))return -EINVAL;
    if(standard_read_wave&&(!mnt->standard_normal_fast_requested''')
    sub('standard_kernel.h','    if(standard_read_wave)\n        pr_info("STANDARD_READ_WAVE',
        '''    if(standard_read_wave)pr_info("STANDARD_READ_WINDOW requested=%u\\n",standard_read_window_pages);
    if(standard_read_wave)
        pr_info("STANDARD_READ_WAVE''')
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]}
    assert changed=={'vfs.c','standard_kernel.h','read_plan.h','read_wave.h'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
