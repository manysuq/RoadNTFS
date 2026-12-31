/* SPDX-License-Identifier: GPL-2.0-only */
/* No change to native source/physical proof or writeback ownership.
 * Only translate already admitted per-4KiB views into larger bio vectors. */
#include "folio_chunks.h"
static_assert(LFC_B==B);
static_assert(LFC_MAX_OWNER==LFV_MAX_FOLIO);
static struct lfc_view rdf_view(const struct rntfs_buffered_batch *b,const struct ew_work *w,size_t i)
{
    struct folio *f=b->folios[i];
    return (struct lfc_view){.owner=f,.logical=rntfs_source_pos(b,i),.physical=w->phys[i],
        .page=b->source_page[i],.pages=folio_nr_pages(f)};
}
static int rdf_chunks(const struct rntfs_buffered_batch *b,struct ew_work *w,size_t first,size_t end,size_t *count)
{
    size_t i=first;
    *count=0;
    if(first>=end||end>b->count||end>EW_PAGES)return -EUCLEAN;
    while(i<end){
        struct lfc_view a=rdf_view(b,w,i);
        size_t next=i+1;
        if(!lfc_valid(&a))return -EUCLEAN;
        while(next<end){
            struct lfc_view x=rdf_view(b,w,next);
            if(!lfc_valid(&x))return -EUCLEAN;
            if(!lfc_next(&a,&x))break;
            a=x;next++;
        }
        if(next-i>LFC_MAX_OWNER)return -EUCLEAN;
        w->rdf_chunks[i]=next-i;
        (*count)++;i=next;
    }
    return i==end&&*count&&*count<=end-first?0:-EUCLEAN;
}
static noinline int rdf_prepare_data(struct super_block *sb,const struct rntfs_buffered_batch *batch,
                                    bool group,size_t *prepared,size_t *adds,size_t *actual)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct ew_work *w=mnt->extent_io;
    size_t n=batch->count,i,j;
    *adds=*actual=0;
    for(i=0;i<n;){
        struct ew_span *span=&w->span[*prepared];size_t end=i+1,vecs;
        int rc;
        /* Preserve the original physical BIO byte boundaries. */
        while(end<n&&end-i<BIO_MAX_VECS&&w->phys[end]==w->phys[i]+(end-i)*B)end++;
        span->first=i;span->n=end-i;vecs=span->n;
        if(group){rc=rdf_chunks(batch,w,i,end,&vecs);if(rc)return rc;}
        span->bio=bio_kmalloc(vecs,GFP_NOFS);
        if(!span->bio)return -ENOMEM;
        bio_init_inline(span->bio,sb->s_bdev,vecs,REQ_OP_WRITE|REQ_SYNC);(*prepared)++;
        init_completion(&span->complete);span->status=BLK_STS_OK;
        span->bio->bi_iter.bi_sector=w->phys[i]>>SECTOR_SHIFT;
        span->bio->bi_private=span;span->bio->bi_end_io=ew_endio;
        for(j=i;j<end;){
            struct folio *f=batch->folios[j];size_t run=group?w->rdf_chunks[j]:1,off=rntfs_source_offset(batch,j);
            if(!run||run>end-j||off>folio_size(f)||run>(folio_size(f)-off)/B)return -EUCLEAN;
            if(!bio_add_folio(span->bio,f,run*B,off))return -EOPNOTSUPP;
            (*adds)++;j+=run;
        }
        if(j!=end||span->bio->bi_iter.bi_size!=span->n*B)return -EUCLEAN;
        *actual+=span->bio->bi_vcnt;i=end;
    }
    return i==n&&*prepared&&*adds&&*actual&&*actual<=*adds&&*adds<=n?0:-EUCLEAN;
}
static void rdf_drop_prepared(struct ew_work *w,size_t *prepared)
{
    while(*prepared){
        struct ew_span *s=&w->span[--(*prepared)];
        bio_uninit(s->bio);kfree(s->bio);s->bio=NULL;
    }
}
