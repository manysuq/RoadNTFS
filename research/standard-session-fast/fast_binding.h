/* SPDX-License-Identifier: GPL-2.0-only
 * Conditional NORMAL mount identity. Not a terminal/raw writer exclusion proof.
 * All pointer values are borrowed identities protected by the owning mount lock
 * and pinned target inode, never dereferenced or persisted by this helper. */
#ifndef ROADNTFS_STANDARD_FAST_BINDING_H
#define ROADNTFS_STANDARD_FAST_BINDING_H
#include "session_gate.h"
struct rnsg_fast_identity {
    const void *mount,*sb,*bdev,*profile,*volume_state,*inode,*file_state;
    const void *census_current,*census_saved;
    size_t volume_state_bytes,file_bytes,census_len;
    rnsg_u64 owner,sequence,logical,volume_bytes,epoch,file_epoch,layout,map_generation;
};
struct rnsg_fast_cert {
    struct rnsg_fast_identity id;
    rnsg_u64 incarnation,gate_generation;
    bool valid;
};
static inline bool rnsg_fast_identity_valid(const struct rnsg_fast_identity *i)
{
    return i&&i->mount&&i->sb&&i->bdev&&i->profile&&i->volume_state&&i->inode&&i->file_state&&
        i->census_current&&i->census_saved&&i->census_current!=i->census_saved&&
        i->volume_state_bytes&&i->file_bytes&&i->census_len&&i->owner&&i->sequence&&
        i->logical&&!(i->logical%RNSG_PAGE)&&i->logical<=i->volume_bytes&&
        i->logical/RNSG_PAGE<=RNSG_MAX_MAP&&!(i->volume_bytes%RNSG_PAGE)&&
        !i->epoch&&!i->file_epoch&&!i->layout&&i->map_generation&&i->map_generation!=RNSG_MAX_U64;
}
static inline bool rnsg_fast_identity_equal(const struct rnsg_fast_identity *a,const struct rnsg_fast_identity *b)
{
    return rnsg_fast_identity_valid(a)&&rnsg_fast_identity_valid(b)&&
        a->mount==b->mount&&a->sb==b->sb&&a->bdev==b->bdev&&a->profile==b->profile&&
        a->volume_state==b->volume_state&&a->inode==b->inode&&a->file_state==b->file_state&&
        a->census_current==b->census_current&&a->census_saved==b->census_saved&&
        a->volume_state_bytes==b->volume_state_bytes&&a->file_bytes==b->file_bytes&&a->census_len==b->census_len&&
        a->owner==b->owner&&a->sequence==b->sequence&&a->logical==b->logical&&a->volume_bytes==b->volume_bytes&&
        a->epoch==b->epoch&&a->file_epoch==b->file_epoch&&a->layout==b->layout&&a->map_generation==b->map_generation;
}
/* Caller has just completed the legacy oracle and independent full map proof
 * under the same writer lock. No reuse until a first checked publication. */
static inline int rnsg_fast_certify(struct rnsg_fast_cert *c,const struct rnsg_gate *g,
 const struct rnsg_fast_identity *i,bool full_native_audit,bool entire_map_checked,bool observed_error)
{
    if(!c||!g||c->valid||!full_native_audit||!entire_map_checked||observed_error||
       !rnsg_fast_identity_valid(i)||g->phase!=RNSG_READY||rnsg_pending(g)||
       g->published||!g->incarnation||!g->generation||g->generation==RNSG_MAX_U64)return -EUCLEAN;
    c->id=*i;c->incarnation=g->incarnation;c->gate_generation=g->generation;c->valid=true;return 0;
}
static inline bool rnsg_fast_bound(const struct rnsg_fast_cert *c,const struct rnsg_gate *g,
 const struct rnsg_fast_identity *now,bool observed_error)
{
    return c&&g&&c->valid&&!observed_error&&c->incarnation==g->incarnation&&
       c->gate_generation==g->generation&&g->phase!=RNSG_NEW&&g->phase!=RNSG_DEAD&&
       g->phase!=RNSG_DRAIN_IO&&g->phase!=RNSG_DRAIN_FENCE&&rnsg_fast_identity_equal(&c->id,now);
}
static inline bool rnsg_fast_can_omit(const struct rnsg_fast_cert *c,const struct rnsg_gate *g,
 const struct rnsg_fast_identity *now,bool observed_error)
{
    return rnsg_fast_bound(c,g,now,observed_error)&&g->phase==RNSG_READY&&!rnsg_pending(g)&&g->published>0;
}
static inline void rnsg_fast_invalidate(struct rnsg_fast_cert *c,struct rnsg_gate *g,rnsg_u64 *map_generation)
{
    if(c&&c->valid){c->valid=false;if(map_generation&&*map_generation<RNSG_MAX_U64)++*map_generation;}
    if(g)rnsg_revoke(g);
}
#endif
