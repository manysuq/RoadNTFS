#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate single-folio bypass vs direct demand read under grouped large NORMAL."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-large-folio-grouped-read'
def stage(out):
    sp=importlib.util.spec_from_file_location('std_large_group',P/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate']
    expected=json.loads((P/'staged-sources.json').read_text())['candidate']
    assert original==expected,'prior grouped source drift'
    def sub(n,a,b):
        p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    sub('vfs.c','module_param(standard_large_grouped_read,bool,0400);',
        'module_param(standard_large_grouped_read,bool,0400);\nstatic unsigned standard_large_single_read;\nmodule_param(standard_large_single_read,uint,0400);')
    sub('vfs.c','    atomic64_t slg_alloc_fallback;',
        '    atomic64_t slg_alloc_fallback,slg_one_bypass,slg_one_requested,slg_one_direct,slg_one_fallback,slg_one_fail;')
    sub('vfs.c','    atomic64_set(&mount->slg_alloc_fallback,0);',
        '    atomic64_set(&mount->slg_alloc_fallback,0);\n    atomic64_set(&mount->slg_one_bypass,0);atomic64_set(&mount->slg_one_requested,0);\n    atomic64_set(&mount->slg_one_direct,0);atomic64_set(&mount->slg_one_fallback,0);atomic64_set(&mount->slg_one_fail,0);')
    sub('standard_kernel.h','    if(standard_large_grouped_read&&!standard_large_folio_pages)return -EINVAL;',
        '    if(standard_large_single_read>2||(standard_large_single_read&&!standard_large_grouped_read))return -EINVAL;\n    if(standard_large_grouped_read&&!standard_large_folio_pages)return -EINVAL;')
    sub('standard_kernel.h','    if(standard_large_grouped_read)\n        pr_info("STANDARD_LARGE_READ_WAVE',
        '''    if(standard_large_single_read)
        pr_info("STANDARD_LARGE_SINGLE_READ mode=%u bypass=%lld requested=%lld direct=%lld fallback=%lld fail=%lld\\n",
            standard_large_single_read,atomic64_read(&mnt->slg_one_bypass),atomic64_read(&mnt->slg_one_requested),atomic64_read(&mnt->slg_one_direct),atomic64_read(&mnt->slg_one_fallback),atomic64_read(&mnt->slg_one_fail));
    if(standard_large_grouped_read)
        pr_info("STANDARD_LARGE_READ_WAVE''')
    # Extract the exact prior grouped identity gate, without dropping any check.
    p=out/'large_read_wave.h';s=p.read_text()
    start=s.index('    if(!mnt->standard_normal_fast_requested')
    end=s.index('    rc=slg_views_locked',start)
    guard=s[start:end]
    assert guard.endswith('{rc=-EUCLEAN;goto out;}\n')
    body=guard.replace('{rc=-EUCLEAN;goto out;}','return -EUCLEAN;')+'    return 0;\n'
    s=s[:start]+'    rc=slg_identity_locked(inode);if(rc)goto out;\n'+s[end:]
    anchor='static noinline int slg_read_locked('
    identity='''static int slg_identity_locked(struct inode *inode)
{
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct rntfs_file_data *d=inode->i_private;
    lockdep_assert_held(&mnt->write_lock);
'''+body+'}\n'
    assert s.count(anchor)==1;s=s.replace(anchor,identity+anchor)
    assert s.count('    struct rntfs_file_data *d=inode->i_private;struct blk_plug plug;')==1
    s=s.replace('    struct rntfs_file_data *d=inode->i_private;struct blk_plug plug;','    struct blk_plug plug;')
    p.write_text(s)
    sub('large_read_wave.h','static void slg_readahead(struct readahead_control *rac)',
        '#include "one_read.h"\nstatic void slg_readahead(struct readahead_control *rac)')
    sub('large_read_wave.h','''    struct slg_work *w=kvzalloc(sizeof(*w),GFP_NOFS);
    struct folio *f;size_t j,pages;
    while((f=readahead_folio(rac))!=NULL){''',
        '''    struct slg_work *w;
    struct folio *f;size_t j,pages;
    /* VFS counts base pages, not folios. The one-page request cannot form
     * a multi-page wave, so skip the allocation and range-fallback lock. */
    if(standard_large_single_read&&readahead_count(rac)<=1){
        while((f=readahead_folio(rac))!=NULL){
            if(!folio_test_uptodate(f)){
                atomic64_inc(&mnt->slg_one_bypass);
                if(standard_large_single_read==2&&folio_nr_pages(f)==1)
                    slg_one_fill_locked(f);
                else slf_fill_locked(f,0);
            }
            folio_unlock(f);
        }
        return;
    }
    w=kvzalloc(sizeof(*w),GFP_NOFS);
    while((f=readahead_folio(rac))!=NULL){''')
    sub('large_folio_rw.h','''static int slf_read_folio(struct file *file,struct folio *folio)
{
    int rc=slf_fill_locked(folio,0);''',
        '''static noinline int slg_one_fill_locked(struct folio *f);
static int slf_read_folio(struct file *file,struct folio *folio)
{
    int rc=standard_large_single_read==2&&folio_nr_pages(folio)==1&&!folio_test_uptodate(folio)?
        slg_one_fill_locked(folio):slf_fill_locked(folio,0);''')
    (out/'one_read.h').write_bytes((H/'one_read.h').read_bytes())
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]}
    assert changed=={'vfs.c','standard_kernel.h','large_folio_rw.h','large_read_wave.h','one_read.h'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
