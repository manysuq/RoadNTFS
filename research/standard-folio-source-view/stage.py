#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate order-0 source-view refactor, enabling no larger mutable folios."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-read-window'
def stage(out):
    sp=importlib.util.spec_from_file_location('std_read_window_views',P/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate']
    expected=json.loads((P/'staged-sources.json').read_text())['candidate']
    assert original==expected,'prior read-window source drift'
    def sub(n,a,b,count=1):
        p=out/n;s=p.read_text();assert s.count(a)==count,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    v='vfs.c';k='guest_swap_kernel.h';s='standard_kernel.h';p='pool_map.h';d='direct_folio.h';g='session_kernel.h'
    sub(v,'    struct folio *folios[RNTFS_ARENA_WB_PAGES];',
        '''    struct folio *folios[RNTFS_ARENA_WB_PAGES];
    /* Logical 4K source views. In this refactor only order-0 is allowed:
     * every view has source_page zero and exactly one WB/ref owner. */
    u8 source_page[RNTFS_ARENA_WB_PAGES],source_first[RNTFS_ARENA_WB_PAGES];
    size_t source_owners;''')
    sub(v,'};\nextern int rntfs_arena_append_vector',
        '''};
static inline size_t rntfs_source_offset(const struct rntfs_buffered_batch *b,size_t i)
{
    return (size_t)b->source_page[i]*RNTFS_SCRATCH;
}
static inline u64 rntfs_source_pos(const struct rntfs_buffered_batch *b,size_t i)
{
    struct folio *f;loff_t pos;u64 off;
    size_t sub;
    if(i>=b->count||i>=ARRAY_SIZE(b->folios)||(f=b->folios[i])==NULL)return U64_MAX;
    sub=rntfs_source_offset(b,i);pos=folio_pos(f);
    if(pos<0||sub>folio_size(f)||RNTFS_SCRATCH>folio_size(f)-sub||
       check_add_overflow((u64)pos,(u64)sub,&off))return U64_MAX;
    return off;
}
static inline bool rntfs_source_single(const struct rntfs_buffered_batch *b,size_t i)
{
    return i<b->count&&i<ARRAY_SIZE(b->folios)&&b->folios[i]&&
        folio_size(b->folios[i])==RNTFS_SCRATCH&&!b->source_page[i]&&b->source_first[i]==1;
}
extern int rntfs_arena_append_vector''')
    sub(v,'    if(WARN_ON_ONCE(!b || b->count || b->nr || !b->capacity',
        '    if(WARN_ON_ONCE(!b || b->count || b->nr || b->source_owners || !b->capacity')
    sub(v,'(b->count && folio_pos(b->folios[b->count-1])+RNTFS_SCRATCH>pos)',
        '(b->count && rntfs_source_pos(b,b->count-1)>(u64)pos-RNTFS_SCRATCH)')
    # Previous logical page at or before pos-B required. Guard unsigned
    # underflow explicitly; valid repeated position zero is never adjacent.
    sub(v,'(b->count && rntfs_source_pos(b,b->count-1)>(u64)pos-RNTFS_SCRATCH)',
        '(b->count && (pos<RNTFS_SCRATCH||rntfs_source_pos(b,b->count-1)>(u64)pos-RNTFS_SCRATCH))')
    sub(v,'        folio_get(folio);b->folios[b->count++]=folio;',
        '''        b->source_page[b->count]=0;b->source_first[b->count]=1;
        b->source_owners++;
        folio_get(folio);b->folios[b->count++]=folio;''')
    sub(v,'    for(i=0;i<b->count;i++) {\n        if (WARN_ON_ONCE(!b->folios[i]))continue;\n        folio_end_writeback(b->folios[i]);folio_put(b->folios[i]);b->folios[i]=NULL;\n    }\n    b->count=0;',
        '''    WARN_ON_ONCE(b->source_owners!=b->count);
    for(i=0;i<b->count;i++) {
        WARN_ON_ONCE(b->source_page[i]||b->source_first[i]!=1);
        b->source_page[i]=b->source_first[i]=0;
        if (WARN_ON_ONCE(!b->folios[i]))continue;
        /* Still exactly one owner ref and WB per captured order-0 folio,
         * even on validation failure. No large folio flag in this stage. */
        folio_end_writeback(b->folios[i]);folio_put(b->folios[i]);b->folios[i]=NULL;
    }
    b->source_owners=0;b->count=0;''')
    sub(k,'    if(!b->count||!b->nr||b->count>b->capacity||b->nr>b->member_capacity||',
        '    if(!b->count||!b->nr||b->source_owners!=b->count||b->count>b->capacity||b->nr>b->member_capacity||')
    sub(k,'            if(!f||f->mapping!=mapping||folio_size(f)!=B||!folio_test_writeback(f)||folio_pos(f)!=m->off+j*B||',
        '            if(!rntfs_source_single(b,at+j)||f->mapping!=mapping||!folio_test_writeback(f)||rntfs_source_pos(b,at+j)!=m->off+j*B||')
    sub(s,'u64 off=folio_pos(batch->folios[i]),p,live=0,left=0,end;',
        'u64 off=rntfs_source_pos(batch,i),p,live=0,left=0,end;')
    sub(g,'folio_pos(batch->folios[i])','rntfs_source_pos(batch,i)',3)
    sub(p,'u64 p=rphys(mnt,view,folio_pos(batch->folios[i])/B),end;',
        'u64 p=rphys(mnt,view,rntfs_source_pos(batch,i)/B),end;')
    sub(p,'kmap_local_folio(batch->folios[i],0)','kmap_local_folio(batch->folios[i],rntfs_source_offset(batch,i))')
    sub(d,'       !batch->count||!mnt->extent_io)return -EUCLEAN;',
        '       !batch->count||batch->source_owners!=batch->count||!mnt->extent_io)return -EUCLEAN;')
    sub(d,'        if(!f||f->mapping!=mapping||folio_size(f)!=B||!folio_test_writeback(f)||',
        '        if(!rntfs_source_single(batch,i)||f->mapping!=mapping||!folio_test_writeback(f)||')
    sub(d,'        off=folio_pos(f);','        off=rntfs_source_pos(batch,i);')
    sub(d,'bio_add_folio(span->bio,batch->folios[j],B,0)','bio_add_folio(span->bio,batch->folios[j],B,rntfs_source_offset(batch,j))')
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]}
    assert changed=={v,k,s,p,d,g},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))
