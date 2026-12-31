#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate bounded multi-owner read wave for opt-in larger mutable folios."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-large-folio'
def stage(out):
    sp=importlib.util.spec_from_file_location('std_large_folio',P/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate']
    expected=json.loads((P/'staged-sources.json').read_text())['candidate']
    assert original==expected,'prior larger-folio source drift'
    def sub(n,a,b):
        p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    sub('vfs.c','module_param(standard_large_folio_pages,uint,0400);',
        'module_param(standard_large_folio_pages,uint,0400);\nstatic bool standard_large_grouped_read;\nmodule_param(standard_large_grouped_read,bool,0400);')
    sub('vfs.c','    u64 slf_wb_owners,slf_wb_blocks,slf_partial_owners;',
        '''    u64 slf_wb_owners,slf_wb_blocks,slf_partial_owners;
    u64 slg_waves,slg_pages,slg_owners,slg_bios,slg_max,slg_drained,slg_fallback,slg_fallback_pages,slg_fail;
    u64 slg_failed_waves,slg_failed_pages,slg_failed_owners,slg_failed_bios;
    atomic64_t slg_alloc_fallback;''')
    sub('vfs.c','    atomic64_set(&mount->buffered_full_new,0);',
        '    atomic64_set(&mount->slg_alloc_fallback,0);\n    atomic64_set(&mount->buffered_full_new,0);')
    sub('large_folio_rw.h','''static void slf_readahead(struct readahead_control *rac)
{
    struct folio *f;''',
        '''#include "large_read_wave.h"
static void slf_readahead(struct readahead_control *rac)
{
    struct folio *f;
    if(standard_large_grouped_read){slg_readahead(rac);return;}''')
    sub('standard_kernel.h','    if((standard_large_folio_pages!=0',
        '    if(standard_large_grouped_read&&!standard_large_folio_pages)return -EINVAL;\n    if((standard_large_folio_pages!=0')
    sub('standard_kernel.h','    if(standard_large_folio_pages)\n        pr_info("STANDARD_LARGE_FOLIO',
        '''    if(standard_large_grouped_read)
        pr_info("STANDARD_LARGE_READ_WAVE waves=%llu pages=%llu owners=%llu bios=%llu max=%llu drained=%llu fallback=%llu fallback_pages=%llu fail=%llu alloc_fallback_pages=%lld failed_waves=%llu failed_pages=%llu failed_owners=%llu failed_bios=%llu\\n",
            mnt->slg_waves,mnt->slg_pages,mnt->slg_owners,mnt->slg_bios,mnt->slg_max,mnt->slg_drained,mnt->slg_fallback,mnt->slg_fallback_pages,mnt->slg_fail,atomic64_read(&mnt->slg_alloc_fallback),mnt->slg_failed_waves,mnt->slg_failed_pages,mnt->slg_failed_owners,mnt->slg_failed_bios);
    if(standard_large_folio_pages)
        pr_info("STANDARD_LARGE_FOLIO''')
    (out/'large_read_wave.h').write_bytes((H/'large_read_wave.h').read_bytes())
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]}
    assert changed=={'vfs.c','large_folio_rw.h','standard_kernel.h','large_read_wave.h'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
