#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate experimental 4096-view Standard NORMAL batch, original S cap unchanged."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-large-folio-chunks'
def stage(out):
    sp=importlib.util.spec_from_file_location('std_chunks',P/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate']
    expected=json.loads((P/'staged-sources.json').read_text())['candidate']
    assert original==expected,'prior chunk source drift'
    def sub(n,a,b):
        p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    sub('vfs.c','module_param(standard_large_single_read,uint,0400);',
        'module_param(standard_large_single_read,uint,0400);\nstatic bool standard_fixed_data_wide;\nmodule_param(standard_fixed_data_wide,bool,0400);')
    sub('pool_map.h','''struct ew_work {
 struct buffer_head *bh[EW_PAGES];
 u64 phys[EW_PAGES];
 struct ew_order order[EW_PAGES];
 struct ew_span span[EW_PAGES];
 u16 rdf_chunks[EW_PAGES];
};''','#include "wide_work.h"')
    sub('pool_map.h',''' size_t n=batch->count,i,j,refs=0,locked=0,nspan=0,prepared=0;''',
        ''' size_t n=batch->count,i,j,refs=0,locked=0,nspan=0,prepared=0,limit=0;''')
    sub('pool_map.h',''' if(!mnt->experimental_overwrite||!mnt->typed_ready||!w||!n||n>EW_PAGES||n>PS_K||
    sb_rdonly(sb)||bdev_read_only(sb->s_bdev)||sb->s_blocksize!=B||PAGE_SIZE!=B)return -EINVAL;''',
        ''' /* Legacy S/reserve users still have their original 2048 limit.
  * The explicitly qualified fixed-DATA Standard path never consumes reserve;
  * it alone may use the exact enrolled target as its bounded DATA window. */
 if(!mnt->profile)return -EUCLEAN;
 limit=PS_K;
 if(standard_fixed_data_wide&&mnt->standard_work){
  if(!mnt->standard_normal_fast_requested||!mnt->standard_session_shadow||!w||w->capacity!=EW_WIDE_PAGES||
     batch->capacity!=EW_WIDE_PAGES||PS_N!=EW_WIDE_PAGES||PS_K!=EW_PAGES)return -EUCLEAN;
  limit=PS_N;
 }
 if(!mnt->experimental_overwrite||!mnt->typed_ready||!w||!n||n>w->capacity||n>limit||
    sb_rdonly(sb)||bdev_read_only(sb->s_bdev)||sb->s_blocksize!=B||PAGE_SIZE!=B)return -EINVAL;''')
    sub('guest_swap_kernel.h','mnt->extent_io=kvzalloc(sizeof(*mnt->extent_io),GFP_NOFS);',
        'mnt->extent_io=ew_alloc(EW_PAGES);')
    sub('chunk_kernel.h','end>EW_PAGES','end>w->capacity')
    sub('direct_folio.h','!batch->count||!rntfs_source_group_valid(batch,mnt->profile->logical[0])||!mnt->extent_io',
        '!batch->count||!rntfs_source_group_valid(batch,mnt->profile->logical[0])||!mnt->extent_io||batch->count>mnt->extent_io->capacity')
    # Gate default remains 2048, width chosen only at creation, carried by token/cert.
    sub('session_gate.h','#define RNSG_MAX_BATCH 2048u','#define RNSG_MAX_BATCH 2048u\n#define RNSG_MAX_BATCH_WIDE 4096u')
    sub('session_gate.h','    size_t pages;\n    enum rnsg_phase phase;',
        '    size_t pages,max_batch;\n    enum rnsg_phase phase;')
    sub('session_gate.h','    const void *batch;\n    size_t pages;\n};\nstatic inline int rnsg_init',
        '    const void *batch;\n    size_t pages,max_batch;\n};\nstatic inline int rnsg_init')
    sub('session_gate.h','''static inline int rnsg_init(struct rnsg_gate *g,rnsg_u64 incarnation)
{
    if(!g||!incarnation)return -EINVAL;
    *g=(struct rnsg_gate){.incarnation=incarnation,.generation=1,.phase=RNSG_NEW};
    return 0;
}''',
        '''static inline bool rnsg_limit_valid(const struct rnsg_gate *g)
{
    return g&&(g->max_batch==RNSG_MAX_BATCH||g->max_batch==RNSG_MAX_BATCH_WIDE);
}
static inline int rnsg_init_limit(struct rnsg_gate *g,rnsg_u64 incarnation,size_t max_batch)
{
    if(!g||!incarnation||(max_batch!=RNSG_MAX_BATCH&&max_batch!=RNSG_MAX_BATCH_WIDE))return -EINVAL;
    *g=(struct rnsg_gate){.incarnation=incarnation,.generation=1,.phase=RNSG_NEW,.max_batch=max_batch};
    return 0;
}
static inline int rnsg_init(struct rnsg_gate *g,rnsg_u64 incarnation)
{
    return rnsg_init_limit(g,incarnation,RNSG_MAX_BATCH);
}''')
    sub('session_gate.h','    if(!g->incarnation||g->phase!=RNSG_NEW||g->generation==RNSG_MAX_U64)return -ESTALE;',
        '    if(!rnsg_limit_valid(g)||!g->incarnation||g->phase!=RNSG_NEW||g->generation==RNSG_MAX_U64)return -ESTALE;')
    sub('session_gate.h','        t->batch==g->batch&&t->pages&&t->pages==g->pages;',
        '        t->batch==g->batch&&t->pages&&t->pages==g->pages&&rnsg_limit_valid(g)&&t->max_batch==g->max_batch&&t->pages<=g->max_batch;')
    sub('session_gate.h','    if(!batch||!pages||pages>RNSG_MAX_BATCH)return -EINVAL;',
        '    if(!batch||!pages||!rnsg_limit_valid(g)||pages>g->max_batch)return -EINVAL;')
    sub('session_gate.h','    *out=(struct rnsg_token){g,g->incarnation,g->generation,g->serial,batch,pages};',
        '    *out=(struct rnsg_token){g,g->incarnation,g->generation,g->serial,batch,pages,g->max_batch};')
    sub('fast_binding.h','    rnsg_u64 incarnation,gate_generation;\n    bool valid;',
        '    rnsg_u64 incarnation,gate_generation;\n    size_t gate_limit;\n    bool valid;')
    sub('fast_binding.h','       !rnsg_fast_identity_valid(i)||g->phase!=RNSG_READY||rnsg_pending(g)||',
        '       !rnsg_fast_identity_valid(i)||!rnsg_limit_valid(g)||g->phase!=RNSG_READY||rnsg_pending(g)||')
    sub('fast_binding.h','c->gate_generation=g->generation;c->valid=true;',
        'c->gate_generation=g->generation;c->gate_limit=g->max_batch;c->valid=true;')
    sub('fast_binding.h','       c->gate_generation==g->generation&&g->phase!=RNSG_NEW',
        '       c->gate_generation==g->generation&&rnsg_limit_valid(g)&&c->gate_limit==g->max_batch&&g->phase!=RNSG_NEW')
    sub('session_kernel.h','    if(rnsg_init(&s->gate,instance)){kvfree(s);return -EUCLEAN;}',
        '''    if((standard_fixed_data_wide&&!mnt->standard_normal_fast_requested)||
       rnsg_init_limit(&s->gate,instance,standard_fixed_data_wide?RNSG_MAX_BATCH_WIDE:RNSG_MAX_BATCH)){
        kvfree(s);return -EUCLEAN;
    }''')
    sub('session_kernel.h','!batch->count||batch->count>RNSG_MAX_BATCH||batch->count>batch->capacity||',
        '!batch->count||!rnsg_limit_valid(&s->gate)||batch->count>s->gate.max_batch||batch->count>batch->capacity||')
    sub('standard_kernel.h','    if(standard_direct_owner_chunks&&(!standard_direct_folio||!standard_large_folio_pages))return -EINVAL;',
        '''    if(standard_fixed_data_wide&&(!enp||!mnt->standard_normal_fast_requested||!standard_normal_contract_fast||
       !standard_direct_folio||!standard_large_folio_pages||PS_N!=EW_WIDE_PAGES||PS_K!=EW_PAGES||s_window_pages!=EW_PAGES))return -EINVAL;
    if(standard_direct_owner_chunks&&(!standard_direct_folio||!standard_large_folio_pages))return -EINVAL;''')
    sub('standard_kernel.h','    cap=min_t(size_t,PS_K,s_window_pages);',
        '''    static_assert(EW_WIDE_PAGES==RNSG_MAX_BATCH_WIDE&&EW_PAGES==RNSG_MAX_BATCH);
    cap=standard_fixed_data_wide?PS_N:min_t(size_t,PS_K,s_window_pages);
    if(!cap||cap>RNTFS_ARENA_WB_PAGES||
       (standard_fixed_data_wide&&(!mnt->standard_session_shadow||mnt->standard_session_shadow->gate.max_batch!=cap)))
        return -EUCLEAN;''')
    sub('standard_kernel.h','    mnt->extent_io=kvzalloc(sizeof(*mnt->extent_io),GFP_NOFS);',
        '    mnt->extent_io=ew_alloc(standard_fixed_data_wide?EW_WIDE_PAGES:EW_PAGES);')
    sub('standard_kernel.h','    if(standard_large_single_read)\n        pr_info("STANDARD_LARGE_SINGLE_READ',
        '''    if(standard_fixed_data_wide)
        pr_info("STANDARD_WIDE_WINDOW capacity=%zu extent=%zu gate=%zu max=%llu\\n",
            mnt->buffered_work->capacity,mnt->extent_io->capacity,mnt->standard_session_shadow->gate.max_batch,mnt->buffered_max_pages);
    if(standard_large_single_read)
        pr_info("STANDARD_LARGE_SINGLE_READ''')
    # The complete-owner logical planner also has an independent limit.
    # Preserve its old default API; explicit wide caller selects the new bound
    # only when matching the already initialized private session gate.
    sub('folio_view_plan.h','#define LFV_MAX_BATCH 2048u','#define LFV_MAX_BATCH 2048u\n#define LFV_MAX_BATCH_WIDE 4096u')
    sub('folio_view_plan.h','static inline int lfv_valid(const struct lfv_shape *s,lfv_u64 total,\n                            unsigned cap,unsigned members,unsigned limit)',
        'static inline int lfv_valid_bound(const struct lfv_shape *s,lfv_u64 total,\n                            unsigned cap,unsigned members,unsigned limit,unsigned max_batch)')
    sub('folio_view_plan.h','    if(!s||!total||!cap||cap>LFV_MAX_BATCH||!members||members>LFV_MAX_MEMBERS||',
        '    if((max_batch!=LFV_MAX_BATCH&&max_batch!=LFV_MAX_BATCH_WIDE)||!s||!total||!cap||cap>max_batch||!members||members>LFV_MAX_MEMBERS||')
    sub('folio_view_plan.h','/* Preflight COMPLETE dirty subset',
        '''static inline int lfv_valid(const struct lfv_shape *s,lfv_u64 total,
                            unsigned cap,unsigned members,unsigned limit)
{
    return lfv_valid_bound(s,total,cap,members,limit,LFV_MAX_BATCH);
}
/* Preflight COMPLETE dirty subset''')
    sub('folio_view_plan.h','static inline int lfv_append(const struct lfv_shape *before,lfv_u64 first,unsigned pages,',
        'static inline int lfv_append_bound(const struct lfv_shape *before,lfv_u64 first,unsigned pages,')
    sub('folio_view_plan.h','                             unsigned limit,struct lfv_shape *out)',
        '                             unsigned limit,unsigned max_batch,struct lfv_shape *out)')
    sub('folio_view_plan.h','!lfv_valid(before,total,cap,members,limit)','!lfv_valid_bound(before,total,cap,members,limit,max_batch)')
    sub('folio_view_plan.h','    *out=tmp;\n    return LFV_OK;\n}\n#endif',
        '''    *out=tmp;
    return LFV_OK;
}
static inline int lfv_append(const struct lfv_shape *before,lfv_u64 first,unsigned pages,
                             lfv_u32 mask,lfv_u64 total,unsigned cap,unsigned members,
                             unsigned limit,struct lfv_shape *out)
{
    return lfv_append_bound(before,first,pages,mask,total,cap,members,limit,LFV_MAX_BATCH,out);
}
#endif''')
    sub('large_folio_wb.h','    unsigned nofs=memalloc_nofs_save();\n    mutex_lock(&mnt->buffered_wb_lock);',
        '''    unsigned nofs=memalloc_nofs_save(),shape_bound=LFV_MAX_BATCH;
    mutex_lock(&mnt->buffered_wb_lock);
    if(standard_fixed_data_wide&&mnt->standard_work&&mnt->standard_normal_fast_requested&&
       mnt->standard_session_shadow&&mnt->standard_session_shadow->gate.max_batch==LFV_MAX_BATCH_WIDE&&
       b&&b->capacity==LFV_MAX_BATCH_WIDE)shape_bound=LFV_MAX_BATCH_WIDE;''')
    p=out/'large_folio_wb.h';s=p.read_text();a='lfv_append(&b->shape,base,pages,mask,PS_N,b->capacity,b->member_capacity,RNTFS_BUFFERED_MEMBER_PAGES,&next)'
    assert s.count(a)==2
    p.write_text(s.replace(a,'lfv_append_bound(&b->shape,base,pages,mask,PS_N,b->capacity,b->member_capacity,RNTFS_BUFFERED_MEMBER_PAGES,shape_bound,&next)'))
    (out/'wide_work.h').write_bytes((H/'wide_work.h').read_bytes())
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]}
    assert changed=={'vfs.c','pool_map.h','guest_swap_kernel.h','chunk_kernel.h','direct_folio.h','session_gate.h','fast_binding.h','session_kernel.h','standard_kernel.h','wide_work.h','folio_view_plan.h','large_folio_wb.h'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
