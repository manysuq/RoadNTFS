/* SPDX-License-Identifier: GPL-2.0-only */
/* Exact transport coalescing witness, NOT a DATA authority.
 * Caller independently validates every 4K source view and physical map.
 * A run may include only consecutive views of one immutable held owner. */
#define LFC_B 4096u
#define LFC_MAX_OWNER 16u
struct lfc_view {
    const void *owner;
    u64 logical,physical;
    unsigned int page,pages;
};
static inline bool lfc_valid(const struct lfc_view *v)
{
    return v->owner&&v->pages&&v->pages<=LFC_MAX_OWNER&&!(v->pages&(v->pages-1))&&
        v->page<v->pages&&!(v->logical%LFC_B)&&!(v->physical%LFC_B)&&
        v->logical<=~(u64)0-LFC_B&&v->physical<=~(u64)0-LFC_B;
}
static inline bool lfc_next(const struct lfc_view *a,const struct lfc_view *b)
{
    return lfc_valid(a)&&lfc_valid(b)&&a->owner==b->owner&&a->pages==b->pages&&
        a->page+1==b->page&&a->logical+LFC_B==b->logical&&a->physical+LFC_B==b->physical;
}
