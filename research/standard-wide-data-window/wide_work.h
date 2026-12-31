/* SPDX-License-Identifier: GPL-2.0-only */
/* One mount-owned allocation with exact per-array capacity. The original
 * 2048-page extent workspace is the default. Only Standard fixed-DATA
 * wide may request 4096; no growth of legacy/S mounts or stack arrays. */
#define EW_WIDE_PAGES 4096u
struct ew_work {
    size_t capacity;
    struct buffer_head **bh;
    u64 *phys;
    struct ew_order *order;
    struct ew_span *span;
    u16 *rdf_chunks;
    u8 storage[] __aligned(__alignof__(struct ew_span));
};
static struct ew_work *ew_alloc(size_t cap)
{
    struct ew_work *w;
    size_t per,bytes;
    u8 *p;
    if(cap!=EW_PAGES&&cap!=EW_WIDE_PAGES)return NULL;
    per=sizeof(*w->bh)+sizeof(*w->phys)+sizeof(*w->order)+sizeof(*w->span)+sizeof(*w->rdf_chunks);
    if(check_mul_overflow(cap,per,&bytes))return NULL;
    w=kvzalloc(struct_size(w,storage,bytes),GFP_NOFS);
    if(!w)return NULL;
    w->capacity=cap;p=w->storage;
    w->bh=(void *)p;p+=cap*sizeof(*w->bh);
    w->phys=(void *)p;p+=cap*sizeof(*w->phys);
    w->order=(void *)p;p+=cap*sizeof(*w->order);
    w->span=(void *)p;p+=cap*sizeof(*w->span);
    w->rdf_chunks=(void *)p;p+=cap*sizeof(*w->rdf_chunks);
    if(p!=w->storage+bytes||
       !IS_ALIGNED((unsigned long)w->bh,__alignof__(*w->bh))||
       !IS_ALIGNED((unsigned long)w->phys,__alignof__(*w->phys))||
       !IS_ALIGNED((unsigned long)w->order,__alignof__(*w->order))||
       !IS_ALIGNED((unsigned long)w->span,__alignof__(*w->span))||
       !IS_ALIGNED((unsigned long)w->rdf_chunks,__alignof__(*w->rdf_chunks))){
        kvfree(w);return NULL;
    }
    return w;
}
