/* SPDX-License-Identifier: GPL-2.0-only
 * Portable bounded per-request coverage arithmetic used by the experimental
 * wide direct kernel stage and the independent host exhaustive tests.
 * No disk/I/O authority or synchronization is granted by these helpers.
 * The caller owns the callback-safe hook lock and actual BIO lifetime.
 */
#ifndef RNTFS_WDIO_COVERAGE_H
#define RNTFS_WDIO_COVERAGE_H
#define WDIO_NARROW_PAGES 32u
#define WDIO_WIDE_PAGES 256u
#define WDIO_COVER_WORDS (WDIO_WIDE_PAGES/64u)
struct wdio_cover {u64 words[WDIO_COVER_WORDS];};

static inline bool wdio_cover_valid(unsigned int limit,unsigned int first,unsigned int n)
{
    return limit&&limit<=WDIO_WIDE_PAGES&&n&&first<limit&&n<=limit-first;
}
/* Only called on bounded validated inputs (or prefix n=0).
 * A whole word has an explicit case; never shift by 64. */
static inline u64 wdio_cover_word(unsigned int first,unsigned int n,unsigned int w)
{
    unsigned int base=w*64u,lo=first>base?first:base;
    unsigned int end=first+n,hi=end<base+64u?end:base+64u;
    unsigned int count;
    if(lo>=hi)return 0;
    count=hi-lo;
    if(count==64u)return ~(u64)0;
    return (((u64)1<<count)-1)<<(lo-base);
}
/* All-or-nothing range insertion. Never leave a partial mark on refusal,
 * including a conflict in the second word of a boundary-spanning range. */
static inline bool wdio_cover_insert(struct wdio_cover *c,unsigned int cap,
                                     unsigned int first,unsigned int n)
{
    unsigned int w,lo,hi;
    if(!wdio_cover_valid(cap,first,n))return false;
    lo=first/64u;hi=(first+n-1u)/64u;
    for(w=lo;w<=hi;w++)if(c->words[w]&wdio_cover_word(first,n,w))return false;
    for(w=lo;w<=hi;w++)c->words[w]|=wdio_cover_word(first,n,w);
    return true;
}
static inline bool wdio_cover_contains(const struct wdio_cover *c,unsigned int cap,
                                       unsigned int first,unsigned int n)
{
    unsigned int w,lo,hi;
    if(!wdio_cover_valid(cap,first,n))return false;
    lo=first/64u;hi=(first+n-1u)/64u;
    for(w=lo;w<=hi;w++){
        u64 m=wdio_cover_word(first,n,w);
        if((c->words[w]&m)!=m)return false;
    }
    return true;
}
/* Exact prefix, including all unused tails up to the maximum capacity. */
static inline bool wdio_cover_prefix(const struct wdio_cover *c,unsigned int n)
{
    unsigned int w;
    if(n>WDIO_WIDE_PAGES)return false;
    for(w=0;w<WDIO_COVER_WORDS;w++)if(c->words[w]!=wdio_cover_word(0,n,w))return false;
    return true;
}
static inline bool wdio_cover_subset(const struct wdio_cover *a,const struct wdio_cover *b)
{
    unsigned int w;
    for(w=0;w<WDIO_COVER_WORDS;w++)if(a->words[w]&~b->words[w])return false;
    return true;
}
static inline bool wdio_cover_equal(const struct wdio_cover *a,const struct wdio_cover *b)
{
    unsigned int w;
    for(w=0;w<WDIO_COVER_WORDS;w++)if(a->words[w]!=b->words[w])return false;
    return true;
}
/* Core synchronous return account. The caller separately verifies each
 * actual slot's contiguous range/done status and exact signed return bytes. */
static inline bool wdio_cover_accounted(const struct wdio_cover *submitted,
                                        const struct wdio_cover *finished,
                                        unsigned int capacity,unsigned int nr,
                                        unsigned int next,unsigned int slots,
                                        unsigned int callbacks,unsigned int inflight,
                                        bool protocol)
{
    return !protocol&&!inflight&&capacity&&capacity<=WDIO_WIDE_PAGES&&
        nr&&nr<=capacity&&next<=nr&&slots<=capacity&&callbacks==slots&&
        wdio_cover_prefix(submitted,next)&&wdio_cover_subset(finished,submitted);
}
#endif
