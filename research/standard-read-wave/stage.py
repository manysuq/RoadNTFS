#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate synchronous Standard read-wave stage; unchanged optional direct writer."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-direct-folio'
def stage(out):
    sp=importlib.util.spec_from_file_location('std_direct_readwave',P/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate']
    expected=json.loads((P/'staged-sources.json').read_text())['candidate']
    assert original==expected,'prior direct stage source drift'
    def sub(n,a,b):
        p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    for f in ('read_plan.h','read_wave.h'):(out/f).write_bytes((H/f).read_bytes())
    v='vfs.c';s='standard_kernel.h'
    sub(v,'module_param(joint_s_layout,uint,0400);',
        'module_param(joint_s_layout,uint,0400);\nstatic bool standard_read_wave;\nmodule_param(standard_read_wave,bool,0400);')
    sub(v,'struct rntfs_sb {','''struct rntfs_sb {
    u64 srw_attempts,srw_submitted,srw_pages,srw_bios,srw_drained,srw_max_pages;
    u64 srw_fallback,srw_scalar_pages,srw_fail;
    atomic64_t srw_alloc_scalar_pages,srw_single_pages;''')
    sub(v,'static const struct address_space_operations rntfs_buffered_aops;',
        'static const struct address_space_operations rntfs_buffered_aops;\nstatic const struct address_space_operations rntfs_buffered_wave_aops;')
    sub(v,'\t\tinode->i_mapping->a_ops = ((struct rntfs_sb *)sb->s_fs_info)->redo_buffered ?\n\t\t\t&rntfs_buffered_aops : &rntfs_aops;',
        '''        {
            struct rntfs_sb *mnt=sb->s_fs_info;
            if(mnt->redo_buffered)
                inode->i_mapping->a_ops=(standard_read_wave&&mnt->standard_normal_fast_requested&&
                    number==mnt->profile->id[0])?&rntfs_buffered_wave_aops:&rntfs_buffered_aops;
            else inode->i_mapping->a_ops=&rntfs_aops;
        }''')
    sub(v,'static const char rntfs_buffered_full_marker;',
        '#include "read_wave.h"\nstatic const char rntfs_buffered_full_marker;')
    sub(v,'static const struct address_space_operations rntfs_aops = {',
        '''/* Identical mutable file operations; only this extra opt-in vnode
 * aops adds the synchronous wave over VFS-chosen folios. */
static const struct address_space_operations rntfs_buffered_wave_aops = {
    .read_folio=rntfs_buffered_read_folio,
    .readahead=srw_readahead,
    .write_begin=rntfs_buffered_write_begin,
    .write_end=rntfs_buffered_write_end,
    .dirty_folio=filemap_dirty_folio,
    .writepages=rntfs_buffered_writepages,
};
static const struct address_space_operations rntfs_aops = {''')
    sub(s,'    if(standard_direct_folio&&(!mnt->standard_normal_fast_requested',
        '    if(standard_read_wave&&(!mnt->standard_normal_fast_requested||!standard_normal_contract_fast||!IS_ENABLED(CONFIG_BUFFER_HEAD)))return -EINVAL;\n    if(standard_direct_folio&&(!mnt->standard_normal_fast_requested')
    sub(s,'    if(standard_direct_folio)\n        pr_info("STANDARD_DIRECT_SUMMARY',
        '''    if(standard_read_wave)
        pr_info("STANDARD_READ_WAVE attempts=%llu submitted=%llu pages=%llu bios=%llu drained=%llu max=%llu fallback=%llu scalar_pages=%llu alloc_scalar_pages=%lld single_pages=%lld fail=%llu\\n",
            mnt->srw_attempts,mnt->srw_submitted,mnt->srw_pages,mnt->srw_bios,mnt->srw_drained,
            mnt->srw_max_pages,mnt->srw_fallback,mnt->srw_scalar_pages,atomic64_read(&mnt->srw_alloc_scalar_pages),atomic64_read(&mnt->srw_single_pages),mnt->srw_fail);
    if(standard_direct_folio)
        pr_info("STANDARD_DIRECT_SUMMARY''')
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]}
    assert changed=={'vfs.c','standard_kernel.h','read_plan.h','read_wave.h'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
