/* SPDX-License-Identifier: GPL-2.0-only */
/* Pure bounded logical source-shape planner for multi-page folio work.
 * Does not authorize a write, resolve disk addresses, set a dirty bit,
 * acquire a ref or acknowledge I/O. Caller binds actual owner/offset and
 * checks independent current physical mapping before actual submission.
 */
#ifndef ROADNTFS_FOLIO_VIEW_PLAN_H
#define ROADNTFS_FOLIO_VIEW_PLAN_H
#ifdef __KERNEL__
#include <linux/types.h>
typedef u64 lfv_u64;
typedef u32 lfv_u32;
#else
#include <stdint.h>
typedef uint64_t lfv_u64;
typedef uint32_t lfv_u32;
#endif
#define LFV_MAX_FOLIO 16u
#define LFV_MAX_BATCH 2048u
#define LFV_MAX_MEMBERS 128u
#define LFV_MAX_MEMBER 32u
enum lfv_result { LFV_OK=0, LFV_RETRY=1, LFV_INVALID=-1 };
/* Ends are exclusive logical 4K block indices. owner_end bounds the
 * entire previous folio, not only its dirty subset. slots counts actual
 * dirty 4K source descriptors, owners counts original writeback folios. */
struct lfv_shape {
    lfv_u64 owner_end,logical_end;
    unsigned slots,members,last_slots,owners;
};
static inline int lfv_valid(const struct lfv_shape *s,lfv_u64 total,
                            unsigned cap,unsigned members,unsigned limit)
{
    if(!s||!total||!cap||cap>LFV_MAX_BATCH||!members||members>LFV_MAX_MEMBERS||
       !limit||limit>LFV_MAX_MEMBER)return 0;
    if(!s->slots)
        return !s->owner_end&&!s->logical_end&&!s->members&&!s->last_slots&&!s->owners;
    return s->slots<=cap&&s->members&&s->members<=members&&s->members<=s->slots&&
        s->last_slots&&s->last_slots<=limit&&s->last_slots<=s->slots&&
        s->owners&&s->owners<=s->slots&&s->slots<=s->owners*LFV_MAX_FOLIO&&
        s->slots<=s->members*limit&&s->slots>=s->members+s->last_slots-1&&
        s->logical_end>=s->last_slots&&s->logical_end<=s->owner_end&&
        s->owner_end<=total;
}
/* Preflight COMPLETE dirty subset of one locked, initialized owner. No
 * partial capture: a full-batch result leaves *out untouched so caller
 * can commit prior complete owners and retry, still holding new owner
 * lock. An impossible empty-batch shape is invalid (no endless retry).
 */
static inline int lfv_append(const struct lfv_shape *before,lfv_u64 first,unsigned pages,
                             lfv_u32 mask,lfv_u64 total,unsigned cap,unsigned members,
                             unsigned limit,struct lfv_shape *out)
{
    struct lfv_shape tmp;
    unsigned i;
    if(!out||!lfv_valid(before,total,cap,members,limit)||
       !pages||pages>LFV_MAX_FOLIO||(pages&(pages-1))||
       !mask||(mask>>pages)||(first&(pages-1))||
       pages>total||first>total-pages||first<before->owner_end)
        return LFV_INVALID;
    tmp=*before;
    for(i=0;i<pages;i++)if(mask&(1u<<i)){
        lfv_u64 pos=first+i;
        if(tmp.slots==cap)return before->slots?LFV_RETRY:LFV_INVALID;
        if(tmp.slots&&pos==tmp.logical_end&&tmp.last_slots<limit)
            tmp.last_slots++;
        else {
            if(tmp.members==members)return before->slots?LFV_RETRY:LFV_INVALID;
            tmp.members++;tmp.last_slots=1;
        }
        tmp.slots++;tmp.logical_end=pos+1;
    }
    tmp.owners++;tmp.owner_end=first+pages;
    *out=tmp;
    return LFV_OK;
}
#endif
