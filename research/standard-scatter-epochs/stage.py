#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate ordinary-only scatter WB epoch: same durable completion, more members per batch."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('compiled',HERE.parent/'standard-compiled-stamp'/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    origin=base.stage(out)
    def sub(name,a,b):
        p=out/name;s=p.read_text();assert s.count(a)==1,(name,a[:120],s.count(a));p.write_text(s.replace(a,b))
    sub('standard_kernel.h','module_param(standard_native_ordinary,bool,0400);','''module_param(standard_native_ordinary,bool,0400);
static bool ordinary_scatter_epochs;
module_param(ordinary_scatter_epochs,bool,0400);''')
    # Only ordinary single-file fixed overwrite has the independently
    # audited multi-member validator and noncontiguous DATA BIO planner.
    # Default and all other profiles retain the original split boundary.
    sub('vfs.c','''            if(b->count==b->capacity || (b->count && folio_pos(b->folios[b->count-1])+RNTFS_SCRATCH!=pos) || (!adjacent && b->nr==b->member_capacity)) {''','''            bool scatter=ordinary_scatter_epochs&&standard_native_ordinary&&ordinary_grant&&
                mnt->standard_work&&mnt->direct_state&&mnt->typed_ready&&b->borrowed&&extent_submit;
            bool discontinuity=b->count&&folio_pos(b->folios[b->count-1])+RNTFS_SCRATCH!=pos;
            /* Keep sorted, distinct logical intervals. Never cross a
             * writeback_iter wrap/revisit, or a full page/member budget.
             * Each of the selected folios stays under writeback until
             * one checked DATA+metadata+flush epoch succeeds/fails.
             * A gap is just another member; never fill it from stale HOME.
             */
            bool can_join_gap=scatter&&b->count&&folio_pos(b->folios[b->count-1])+RNTFS_SCRATCH<pos;
            if(b->count==b->capacity || (discontinuity&&!can_join_gap) || (!adjacent && b->nr==b->member_capacity)) {''')
    # Add one independently observable summary field: the same batch
    # summaries count members and pages only after durable publication.
    sub('standard_kernel.h','    direct_summary(mnt,rc);','''    direct_summary(mnt,rc);
    pr_info("DIRECT_SCATTER_SUMMARY enabled=%u max_pages=%llu max_members=%llu\\n",
        ordinary_scatter_epochs,mnt->buffered_max_pages,mnt->buffered_max_members);''')
    return {'baseline':origin,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.rglob('*'))if p.is_file()}}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))
