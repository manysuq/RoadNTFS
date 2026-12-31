#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate bounded larger-folio NORMAL fixed-DATA experiment. Default off."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-folio-source-view'
def stage(out):
    sp=importlib.util.spec_from_file_location('std_order0_view',P/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate']
    expected=json.loads((P/'staged-sources.json').read_text())['candidate']
    assert original==expected,'prior source-view drift'
    def sub(n,a,b,count=1):
        p=out/n;s=p.read_text();assert s.count(a)==count,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    v='vfs.c';k='guest_swap_kernel.h';s='standard_kernel.h';d='direct_folio.h'
    sub(v,'#include "swap_fixture.h"','#include "swap_fixture.h"\n#include <linux/bitmap.h>\n#include "folio_view_plan.h"')
    sub(v,'module_param(standard_read_wave,bool,0400);',
        '''module_param(standard_read_wave,bool,0400);
static unsigned int standard_large_folio_pages;
module_param(standard_large_folio_pages,uint,0400);''')
    sub(v,'struct rntfs_sb {','''struct rntfs_sb {
    /* Actual dirty logical 4K blocks, only the one fixed initialized target.
     * Each bit is updated under that block's current file folio lock. */
    DECLARE_BITMAP(slf_dirty,EN_MAX_TARGET_PAGES);
    u64 slf_write_begins,slf_write_large,slf_max_pages;
    u64 slf_read_large,slf_read_pages,slf_read_bios,slf_bio_blocks,slf_scalar_blocks;
    u64 slf_wb_owners,slf_wb_blocks,slf_partial_owners;''')
    sub(v,'struct rntfs_buffered_batch {\n    struct rntfs_dirtystamp time_batch;',
        '''struct rntfs_source_owner {struct folio *folio;u16 mask;};
struct rntfs_buffered_batch {
    struct rntfs_dirtystamp time_batch;''')
    sub(v,'    /* Logical 4K source views. In this refactor only order-0 is allowed:\n     * every view has source_page zero and exactly one WB/ref owner. */',
        '    /* Logical 4K source views with explicit subpage offset and first-owner marker. */')
    sub(v,'    size_t source_owners;',
        '''    size_t source_owners;
    /* One lifetime ref + writeback per real owner, even if its dirty
     * subset has many 4K views. The owner list (not view markers) owns
     * release on success or error. */
    struct rntfs_source_owner owners[RNTFS_ARENA_WB_PAGES];
    struct lfv_shape shape;''')
    sub(v,'''static inline bool rntfs_source_single(const struct rntfs_buffered_batch *b,size_t i)
{
    return i<b->count&&i<ARRAY_SIZE(b->folios)&&b->folios[i]&&
        folio_size(b->folios[i])==RNTFS_SCRATCH&&!b->source_page[i]&&b->source_first[i]==1;
}''',
        '''static inline bool rntfs_source_block(const struct rntfs_buffered_batch *b,size_t i)
{
    size_t pages;
    if(i>=b->count||i>=ARRAY_SIZE(b->folios)||!b->folios[i])return false;
    pages=folio_nr_pages(b->folios[i]);
    if(!standard_large_folio_pages)
        return pages==1&&!b->source_page[i]&&b->source_first[i]==1;
    return pages&&pages<=standard_large_folio_pages&&pages<=LFV_MAX_FOLIO&&
        b->source_page[i]<pages&&b->source_first[i]<=1;
}
static bool rntfs_source_group_valid(const struct rntfs_buffered_batch *b,u64 logical)
{
    size_t j=0,i,k;u64 prev=0;
    if(!b->source_owners||b->source_owners>b->count||b->source_owners>ARRAY_SIZE(b->owners))return false;
    for(i=0;i<b->source_owners;i++){
        struct folio *f=b->owners[i].folio;
        unsigned pages;u16 mask=b->owners[i].mask;
        u64 base,end;bool first=true;
        if(!f)return false;
        pages=folio_nr_pages(f);base=folio_pos(f);
        if(!pages||pages>LFV_MAX_FOLIO||!mask||(mask>>pages)||
           (!standard_large_folio_pages&&(pages!=1||mask!=1))||
           (standard_large_folio_pages&&pages>standard_large_folio_pages)||
           folio_size(f)!=(size_t)pages*RNTFS_SCRATCH||
           !IS_ALIGNED(base,folio_size(f))||base<prev||
           check_add_overflow(base,(u64)folio_size(f),&end)||end>logical)return false;
        for(k=0;k<pages;k++)if(mask&(1u<<k)){
            if(!rntfs_source_block(b,j)||b->folios[j]!=f||b->source_page[j]!=k||
               b->source_first[j]!=first||rntfs_source_pos(b,j)!=base+k*RNTFS_SCRATCH)return false;
            j++;first=false;
        }
        prev=end;
    }
    return j==b->count;
}''')
    sub(v,'static const struct address_space_operations rntfs_buffered_wave_aops;',
        'static const struct address_space_operations rntfs_buffered_wave_aops,rntfs_buffered_large_aops;')
    sub(v,'''            if(mnt->redo_buffered)
                inode->i_mapping->a_ops=(standard_read_wave&&mnt->standard_normal_fast_requested&&
                    number==mnt->profile->id[0])?&rntfs_buffered_wave_aops:&rntfs_buffered_aops;
            else inode->i_mapping->a_ops=&rntfs_aops;''',
        '''            if(mnt->redo_buffered){
                if(standard_large_folio_pages&&mnt->standard_normal_fast_requested&&number==mnt->profile->id[0]){
                    inode->i_mapping->a_ops=&rntfs_buffered_large_aops;
                    mapping_set_folio_order_range(inode->i_mapping,0,ilog2(standard_large_folio_pages));
                }else inode->i_mapping->a_ops=(standard_read_wave&&mnt->standard_normal_fast_requested&&
                    number==mnt->profile->id[0])?&rntfs_buffered_wave_aops:&rntfs_buffered_aops;
            }else inode->i_mapping->a_ops=&rntfs_aops;''')
    sub(v,'static void rntfs_buffered_release_batch(struct rntfs_buffered_batch *b)\n{',
        '#include "large_folio_rw.h"\nstatic void rntfs_buffered_release_batch(struct rntfs_buffered_batch *b)\n{')
    sub(v,'''    WARN_ON_ONCE(b->source_owners!=b->count);
    for(i=0;i<b->count;i++) {
        WARN_ON_ONCE(b->source_page[i]||b->source_first[i]!=1);
        b->source_page[i]=b->source_first[i]=0;
        if (WARN_ON_ONCE(!b->folios[i]))continue;
        /* Still exactly one owner ref and WB per captured order-0 folio,
         * even on validation failure. No large folio flag in this stage. */
        folio_end_writeback(b->folios[i]);folio_put(b->folios[i]);b->folios[i]=NULL;
    }
    b->source_owners=0;b->count=0;''',
        '''    WARN_ON_ONCE(b->source_owners>ARRAY_SIZE(b->owners)||b->count>ARRAY_SIZE(b->folios));
    /* Clear descriptor aliases before releasing the owning references. */
    for(i=0;i<min_t(size_t,b->count,ARRAY_SIZE(b->folios));i++){
        b->source_page[i]=b->source_first[i]=0;b->folios[i]=NULL;
    }
    for(i=0;i<min_t(size_t,b->source_owners,ARRAY_SIZE(b->owners));i++){
        struct folio *f=b->owners[i].folio;
        b->owners[i]=(struct rntfs_source_owner){};
        if(WARN_ON_ONCE(!f))continue;
        folio_end_writeback(f);folio_put(f);
    }
    b->shape=(struct lfv_shape){};b->source_owners=0;b->count=0;''')
    sub(v,'        b->source_owners++;\n        folio_get(folio);b->folios[b->count++]=folio;',
        '''        b->owners[b->source_owners++]=(struct rntfs_source_owner){.folio=folio,.mask=1};
        folio_get(folio);b->folios[b->count++]=folio;''')
    sub(v,'static const struct address_space_operations rntfs_buffered_aops = {',
        '''#include "large_folio_wb.h"
static const struct address_space_operations rntfs_buffered_large_aops = {
    .read_folio=slf_read_folio,
    .readahead=slf_readahead,
    .write_begin=slf_write_begin,
    .write_end=slf_write_end,
    .dirty_folio=filemap_dirty_folio,
    .writepages=slf_writepages,
};
static const struct address_space_operations rntfs_buffered_aops = {''')
    sub(k,'if(!b->count||!b->nr||b->source_owners!=b->count||b->count>b->capacity||b->nr>b->member_capacity||',
        'if(!b->count||!b->nr||b->count>b->capacity||b->nr>b->member_capacity||!rntfs_source_group_valid(b,mnt->profile->logical[0])||')
    sub(k,'rntfs_source_single(b,at+j)','rntfs_source_block(b,at+j)')
    sub(d,'!batch->count||batch->source_owners!=batch->count||!mnt->extent_io)return -EUCLEAN;',
        '!batch->count||!rntfs_source_group_valid(batch,mnt->profile->logical[0])||!mnt->extent_io)return -EUCLEAN;')
    sub(d,'rntfs_source_single(batch,i)','rntfs_source_block(batch,i)')
    sub(d,'for(i=0;i<n;i++)flush_dcache_folio(batch->folios[i]);',
        'for(i=0;i<batch->source_owners;i++)flush_dcache_folio(batch->owners[i].folio);')
    sub(s,'    if((standard_read_window_pages!=32',
        '''    if((standard_large_folio_pages!=0&&standard_large_folio_pages!=4&&
        standard_large_folio_pages!=8&&standard_large_folio_pages!=16)||
       (standard_large_folio_pages&&(!mnt->standard_normal_fast_requested||!standard_normal_contract_fast||
        !standard_direct_folio||standard_read_wave||!IS_ENABLED(CONFIG_TRANSPARENT_HUGEPAGE)||
        enp->logical[0]%(standard_large_folio_pages*B)||enp->tp>EN_MAX_TARGET_PAGES)))return -EINVAL;
    if((standard_read_window_pages!=32''')
    sub(s,'    if(rc&&mnt->typed_pin)rntfs_buffered_error_locked(mnt,mnt->typed_pin->i_mapping,rc);',
        '''    if(!rc&&standard_large_folio_pages&&!bitmap_empty(mnt->slf_dirty,EN_MAX_TARGET_PAGES))rc=-EUCLEAN;
    if(rc&&mnt->typed_pin)rntfs_buffered_error_locked(mnt,mnt->typed_pin->i_mapping,rc);''')
    sub(s,'    if(standard_read_wave)pr_info("STANDARD_READ_WINDOW',
        '''    if(standard_large_folio_pages)
        pr_info("STANDARD_LARGE_FOLIO pages=%u begins=%llu large_begins=%llu max=%llu read_large=%llu read_pages=%llu read_bios=%llu bio_blocks=%llu scalar_blocks=%llu wb_owners=%llu wb_blocks=%llu partial_owners=%llu dirty=%u\\n",
            standard_large_folio_pages,mnt->slf_write_begins,mnt->slf_write_large,mnt->slf_max_pages,mnt->slf_read_large,mnt->slf_read_pages,
            mnt->slf_read_bios,mnt->slf_bio_blocks,mnt->slf_scalar_blocks,mnt->slf_wb_owners,mnt->slf_wb_blocks,mnt->slf_partial_owners,
            bitmap_weight(mnt->slf_dirty,EN_MAX_TARGET_PAGES));
    if(standard_read_wave)pr_info("STANDARD_READ_WINDOW''')
    for n in ('large_folio_rw.h','large_folio_wb.h'):
        (out/n).write_bytes((H/n).read_bytes())
    (out/'folio_view_plan.h').write_bytes((P/'folio_view_plan.h').read_bytes())
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]}
    assert changed=={v,k,s,d,'large_folio_rw.h','large_folio_wb.h','folio_view_plan.h'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
