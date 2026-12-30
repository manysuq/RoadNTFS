/* SPDX-License-Identifier: GPL-2.0-only */
/* Physical byte ranges, independent of BIO order and bounded by the
 * already verified whole-guest volume. Each call consumes a nonempty
 * maximal adjacent subrange. No rounded-out or gap-inclusive check. */
static inline int rdf_next_range(const struct ew_order *order,size_t count,
                                  size_t *at,u64 limit,u64 *first,u64 *last)
{
    size_t i=*at;
    u64 p,end;
    if(i>count||!limit||limit%4096)return -1;
    if(i==count)return 0;
    p=order[i].physical;
    if(p%4096||p>limit-4096)return -1;
    *first=p;end=p+4096;i++;
    while(i<count){
        p=order[i].physical;
        if(p%4096||p>limit-4096||p<end)return -1;
        if(p!=end)break;
        end=p+4096;i++;
    }
    *last=end-1;*at=i;
    return 1;
}
