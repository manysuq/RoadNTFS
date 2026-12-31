#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Explicit order-5 fixed DATA folio candidate; existing owner bounds remain default."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-wide-data-window'
def stage(out):
    sp=importlib.util.spec_from_file_location('std_wide',P/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate']
    expected=json.loads((P/'staged-sources.json').read_text())['candidate']
    assert original==expected,'prior wide source drift'
    def sub(n,a,b,count=1):
        p=out/n;s=p.read_text();assert s.count(a)==count,(n,a[:100],s.count(a),count);p.write_text(s.replace(a,b))
    f='folio_view_plan.h'
    sub(f,'#define LFV_MAX_FOLIO 16u','#define LFV_MAX_FOLIO 16u\n#define LFV_ORDER5_MAX_FOLIO 32u')
    sub(f,'''static inline int lfv_valid_bound(const struct lfv_shape *s,lfv_u64 total,
                            unsigned cap,unsigned members,unsigned limit,unsigned max_batch)
{
    if((max_batch''','''static inline int lfv_mask_fits(lfv_u32 mask,unsigned pages,unsigned max_owner)
{
    /* Explicit full-width case; never shift a 32-bit mask by 32. */
    return (max_owner==LFV_MAX_FOLIO||max_owner==LFV_ORDER5_MAX_FOLIO)&&
        pages&&pages<=max_owner&&!(pages&(pages-1))&&mask&&
        (pages==LFV_ORDER5_MAX_FOLIO||!(mask>>pages));
}
static inline int lfv_valid_owner_bound(const struct lfv_shape *s,lfv_u64 total,
                            unsigned cap,unsigned members,unsigned limit,unsigned max_batch,unsigned max_owner)
{
    if((max_owner!=LFV_MAX_FOLIO&&max_owner!=LFV_ORDER5_MAX_FOLIO)||(max_batch''')
    sub(f,'s->slots<=s->owners*LFV_MAX_FOLIO','s->slots<=s->owners*max_owner')
    sub(f,'static inline int lfv_valid(const struct lfv_shape *s,lfv_u64 total,','''static inline int lfv_valid_bound(const struct lfv_shape *s,lfv_u64 total,
                            unsigned cap,unsigned members,unsigned limit,unsigned max_batch)
{
    return lfv_valid_owner_bound(s,total,cap,members,limit,max_batch,LFV_MAX_FOLIO);
}
static inline int lfv_valid(const struct lfv_shape *s,lfv_u64 total,''')
    sub(f,'''static inline int lfv_append_bound(const struct lfv_shape *before,lfv_u64 first,unsigned pages,
                             lfv_u32 mask,lfv_u64 total,unsigned cap,unsigned members,
                             unsigned limit,unsigned max_batch,struct lfv_shape *out)''','''static inline int lfv_append_owner_bound(const struct lfv_shape *before,lfv_u64 first,unsigned pages,
                             lfv_u32 mask,lfv_u64 total,unsigned cap,unsigned members,
                             unsigned limit,unsigned max_batch,unsigned max_owner,struct lfv_shape *out)''')
    sub(f,'''    if(!out||!lfv_valid_bound(before,total,cap,members,limit,max_batch)||
       !pages||pages>LFV_MAX_FOLIO||(pages&(pages-1))||
       !mask||(mask>>pages)||(first&(pages-1))||''','''    if(!out||!lfv_valid_owner_bound(before,total,cap,members,limit,max_batch,max_owner)||
       !lfv_mask_fits(mask,pages,max_owner)||(first&(pages-1))||''')
    sub(f,'static inline int lfv_append(const struct lfv_shape *before,lfv_u64 first,unsigned pages,','''/* The original 16-page owner bound remains explicit for old callers. */
static inline int lfv_append_bound(const struct lfv_shape *before,lfv_u64 first,unsigned pages,
                             lfv_u32 mask,lfv_u64 total,unsigned cap,unsigned members,
                             unsigned limit,unsigned max_batch,struct lfv_shape *out)
{
    return lfv_append_owner_bound(before,first,pages,mask,total,cap,members,limit,max_batch,LFV_MAX_FOLIO,out);
}
static inline int lfv_append(const struct lfv_shape *before,lfv_u64 first,unsigned pages,''')
    sub('vfs.c','struct rntfs_source_owner {struct folio *folio;u16 mask;};','struct rntfs_source_owner {struct folio *folio;u32 mask;};')
    sub('vfs.c','pages<=standard_large_folio_pages&&pages<=LFV_MAX_FOLIO&&','pages<=standard_large_folio_pages&&pages<=LFV_ORDER5_MAX_FOLIO&&')
    sub('vfs.c','unsigned pages;u16 mask=b->owners[i].mask;','unsigned pages;u32 mask=b->owners[i].mask;')
    sub('vfs.c','if(!pages||pages>LFV_MAX_FOLIO||!mask||(mask>>pages)||','''if(!lfv_mask_fits(mask,pages,standard_large_folio_pages==LFV_ORDER5_MAX_FOLIO?
                                      LFV_ORDER5_MAX_FOLIO:LFV_MAX_FOLIO)||''')
    sub('large_folio_rw.h','#define SLF_MAX 16u','#define SLF_MAX LFV_ORDER5_MAX_FOLIO')
    sub('large_folio_wb.h','struct folio *folio,u16 mask,const struct lfv_shape *shape','struct folio *folio,u32 mask,const struct lfv_shape *shape')
    sub('large_folio_wb.h','        u16 mask=0;','        u32 mask=0;')
    sub('large_folio_wb.h','unsigned nofs=memalloc_nofs_save(),shape_bound=LFV_MAX_BATCH;','''unsigned nofs=memalloc_nofs_save(),shape_bound=LFV_MAX_BATCH;
    unsigned owner_bound=standard_large_folio_pages==LFV_ORDER5_MAX_FOLIO?LFV_ORDER5_MAX_FOLIO:LFV_MAX_FOLIO;''')
    sub('large_folio_wb.h','lfv_append_bound(&b->shape,base,pages,mask,PS_N,b->capacity,b->member_capacity,RNTFS_BUFFERED_MEMBER_PAGES,shape_bound,&next)','lfv_append_owner_bound(&b->shape,base,pages,mask,PS_N,b->capacity,b->member_capacity,RNTFS_BUFFERED_MEMBER_PAGES,shape_bound,owner_bound,&next)',2)
    sub('standard_kernel.h','if(standard_direct_owner_chunks&&(!standard_direct_folio||!standard_large_folio_pages))return -EINVAL;', '''if(standard_direct_owner_chunks&&(!standard_direct_folio||!standard_large_folio_pages||
        standard_large_folio_pages>LFV_MAX_FOLIO))return -EINVAL;''')
    sub('standard_kernel.h','standard_large_folio_pages!=8&&standard_large_folio_pages!=16)||','standard_large_folio_pages!=8&&standard_large_folio_pages!=16&&standard_large_folio_pages!=LFV_ORDER5_MAX_FOLIO)||')
    sub('standard_kernel.h','    if(standard_large_grouped_read&&!standard_large_folio_pages)return -EINVAL;','''    if(standard_large_grouped_read&&!standard_large_folio_pages)return -EINVAL;
    if(standard_large_folio_pages==LFV_ORDER5_MAX_FOLIO&&MAX_PAGECACHE_ORDER<5)return -EOPNOTSUPP;''')
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]}
    assert changed=={'vfs.c','folio_view_plan.h','large_folio_rw.h','large_folio_wb.h','standard_kernel.h'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
