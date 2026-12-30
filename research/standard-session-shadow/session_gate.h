/* SPDX-License-Identifier: GPL-2.0-only
 * Portable prospective session state for the STANDARD NORMAL-CONTRACT SHADOW.
 * Caller serializes transitions; no BIO/VFS API, no terminal-owner claim.
 */
#ifndef ROADNTFS_STANDARD_SESSION_GATE_H
#define ROADNTFS_STANDARD_SESSION_GATE_H
#ifdef __KERNEL__
#include <linux/errno.h>
#include <linux/types.h>
typedef u64 rnsg_u64;
typedef u8 rnsg_u8;
#else
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
typedef uint64_t rnsg_u64;
typedef uint8_t rnsg_u8;
#endif
#define RNSG_MAX_U64 (~(rnsg_u64)0)
#define RNSG_PAGE 4096u
#define RNSG_MAX_MAP 8192u
#define RNSG_MAX_BATCH 2048u
enum rnsg_phase {
    RNSG_NEW, RNSG_READY, RNSG_LEASED, RNSG_SUBMITTED, RNSG_COMPLETED,
    RNSG_FENCING, RNSG_FENCED, RNSG_DRAIN_IO, RNSG_DRAIN_FENCE, RNSG_DEAD
};
struct rnsg_gate {
    rnsg_u64 incarnation, generation, serial, active_generation, published;
    const void *batch;
    size_t pages;
    enum rnsg_phase phase;
};
struct rnsg_token {
    const struct rnsg_gate *object;
    rnsg_u64 incarnation, generation, serial;
    const void *batch;
    size_t pages;
};
static inline int rnsg_init(struct rnsg_gate *g,rnsg_u64 incarnation)
{
    if(!g||!incarnation)return -EINVAL;
    *g=(struct rnsg_gate){.incarnation=incarnation,.generation=1,.phase=RNSG_NEW};
    return 0;
}
static inline bool rnsg_pending(const struct rnsg_gate *g)
{
    return g->phase==RNSG_SUBMITTED||g->phase==RNSG_FENCING||
           g->phase==RNSG_DRAIN_IO||g->phase==RNSG_DRAIN_FENCE;
}
static inline void rnsg_retire(struct rnsg_gate *g,enum rnsg_phase phase)
{
    g->batch=NULL;g->pages=0;g->active_generation=0;g->phase=phase;
}
static inline void rnsg_revoke(struct rnsg_gate *g)
{
    if(g->phase==RNSG_DEAD||g->phase==RNSG_DRAIN_IO||g->phase==RNSG_DRAIN_FENCE)return;
    if(g->generation<RNSG_MAX_U64)++g->generation;
    if(g->phase==RNSG_SUBMITTED)g->phase=RNSG_DRAIN_IO;
    else if(g->phase==RNSG_FENCING)g->phase=RNSG_DRAIN_FENCE;
    else rnsg_retire(g,RNSG_DEAD);
}
/* Only a complete independent live scan may call this, once per mount. */
static inline int rnsg_qualify(struct rnsg_gate *g)
{
    if(!g->incarnation||g->phase!=RNSG_NEW||g->generation==RNSG_MAX_U64)return -ESTALE;
    g->phase=RNSG_READY;return 0;
}
static inline bool rnsg_retained(const struct rnsg_gate *g,const struct rnsg_token *t)
{
    return t&&t->object==g&&t->incarnation==g->incarnation&&
        t->generation==g->active_generation&&t->serial==g->serial&&t->batch&&
        t->batch==g->batch&&t->pages&&t->pages==g->pages;
}
static inline bool rnsg_current(const struct rnsg_gate *g,const struct rnsg_token *t)
{
    return rnsg_retained(g,t)&&t->generation==g->generation&&
           g->phase!=RNSG_DEAD&&g->phase!=RNSG_DRAIN_IO&&g->phase!=RNSG_DRAIN_FENCE;
}
static inline int rnsg_begin(struct rnsg_gate *g,const void *batch,size_t pages,struct rnsg_token *out)
{
    if(!out)return -EINVAL;
    *out=(struct rnsg_token){0};
    if(g->phase!=RNSG_READY||!g->incarnation||g->generation==RNSG_MAX_U64)return -ESTALE;
    if(!batch||!pages||pages>RNSG_MAX_BATCH)return -EINVAL;
    if(g->serial==RNSG_MAX_U64||g->published==RNSG_MAX_U64){
        rnsg_revoke(g);return -EOVERFLOW;
    }
    ++g->serial;g->batch=batch;g->pages=pages;g->active_generation=g->generation;
    g->phase=RNSG_LEASED;
    *out=(struct rnsg_token){g,g->incarnation,g->generation,g->serial,batch,pages};
    return 0;
}
static inline int rnsg_submit(struct rnsg_gate *g,const struct rnsg_token *t)
{
    if(g->phase!=RNSG_LEASED||!rnsg_current(g,t))return -ESTALE;
    g->phase=RNSG_SUBMITTED;return 0;
}
static inline bool rnsg_sink_admitted(const struct rnsg_gate *g,const struct rnsg_token *t,
                                      const void *batch,size_t pages)
{
    return g->phase==RNSG_SUBMITTED&&rnsg_current(g,t)&&t->batch==batch&&t->pages==pages;
}
static inline int rnsg_complete(struct rnsg_gate *g,const struct rnsg_token *t,int io_rc)
{
    if(!rnsg_retained(g,t)||(g->phase!=RNSG_SUBMITTED&&g->phase!=RNSG_DRAIN_IO))
        return -ESTALE;
    if(g->phase==RNSG_DRAIN_IO){rnsg_retire(g,RNSG_DEAD);return io_rc?io_rc:-ECANCELED;}
    if(io_rc){rnsg_revoke(g);rnsg_retire(g,RNSG_DEAD);return io_rc;}
    g->phase=RNSG_COMPLETED;return 0;
}
static inline int rnsg_fence_begin(struct rnsg_gate *g,const struct rnsg_token *t)
{
    if(g->phase!=RNSG_COMPLETED||!rnsg_current(g,t))return -ESTALE;
    g->phase=RNSG_FENCING;return 0;
}
static inline int rnsg_fence_complete(struct rnsg_gate *g,const struct rnsg_token *t,int fence_rc)
{
    if(!rnsg_retained(g,t)||(g->phase!=RNSG_FENCING&&g->phase!=RNSG_DRAIN_FENCE))
        return -ESTALE;
    if(g->phase==RNSG_DRAIN_FENCE){rnsg_retire(g,RNSG_DEAD);return fence_rc?fence_rc:-ECANCELED;}
    if(fence_rc){rnsg_revoke(g);rnsg_retire(g,RNSG_DEAD);return fence_rc;}
    g->phase=RNSG_FENCED;return 0;
}
static inline int rnsg_publish(struct rnsg_gate *g,const struct rnsg_token *t)
{
    if(g->phase!=RNSG_FENCED||!rnsg_current(g,t)||g->published==RNSG_MAX_U64)return -ESTALE;
    ++g->published;rnsg_retire(g,RNSG_READY);return 0;
}
/* Canonical map is made immutable by its owner after full independent audit.
 * Validate ALL members once; exact direct lookup later. No hash/checksum. */
static inline int rnsg_map_at(const rnsg_u64 *map,size_t pages,rnsg_u64 volume,
                             rnsg_u64 logical,rnsg_u64 *physical)
{
    rnsg_u64 p,slot=logical/RNSG_PAGE;
    if(!map||!physical||!pages||pages>RNSG_MAX_MAP||logical%RNSG_PAGE||
       slot>=pages||volume<RNSG_PAGE||volume%RNSG_PAGE)return -EUCLEAN;
    p=map[slot];
    if(!p||p%RNSG_PAGE||p>volume-RNSG_PAGE)return -EUCLEAN;
    *physical=p;return 0;
}
static inline int rnsg_map_validate(const rnsg_u64 *map,size_t pages,rnsg_u64 volume,
                                   rnsg_u8 *seen,size_t seen_bytes)
{
    rnsg_u64 blocks=volume/RNSG_PAGE,need=blocks/8+!!(blocks%8);
    size_t i;
    if(!seen||!map||!pages||pages>RNSG_MAX_MAP||volume%RNSG_PAGE||!need||need>seen_bytes)
        return -EUCLEAN;
    for(i=0;i<(size_t)need;i++)seen[i]=0;
    for(i=0;i<pages;i++){
        rnsg_u64 p,block;size_t byte;rnsg_u8 bit;
        if(rnsg_map_at(map,pages,volume,(rnsg_u64)i*RNSG_PAGE,&p))return -EUCLEAN;
        block=p/RNSG_PAGE;byte=(size_t)(block/8);bit=(rnsg_u8)(1u<<(block%8));
        if(byte>=seen_bytes||(seen[byte]&bit))return -EUCLEAN;
        seen[byte]|=bit;
    }
    return 0;
}
#endif
