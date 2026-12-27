/* SPDX-License-Identifier: GPL-2.0-only */
/* Called after valid_choice has bounded the nonzero attempt and epoch.
 * Each previous attempt used two records, plus one if committed. Each
 * previous exchange commit advanced the epoch, so at least old_epoch
 * attempts committed. A fixed commit consumed the same three records. */
static bool mx_reachable(const struct typed_choice *s)
{
    u64 prior = s->attempt - 1;
    unsigned int phase;

    switch (s->state) {
    case GUARD: case FIX_GUARD:
        phase = 1;
        break;
    case ACTIVE: case FIX_ACTIVE: case CLEAN_OLD: case FIX_ABORT:
        phase = 2;
        break;
    case CLEAN_NEW: case FIX_CLEAN:
        phase = 3;
        break;
    default:
        return false;
    }
    return s->seq >= 2 * prior + s->old_epoch + phase &&
           s->seq <= 3 * prior + phase;
}

static bool mx_edge(const struct typed_choice *p, const struct typed_choice *n)
{
    if (n->seq != p->seq + 1)
        return false;
    if (n->state == GUARD || n->state == FIX_GUARD)
        return (p->state == INIT || p->state == CLEAN_NEW || p->state == CLEAN_OLD ||
                p->state == FIX_CLEAN || p->state == FIX_ABORT) &&
               n->attempt == p->attempt + 1 && n->old_epoch == current_epoch(p);
    if (n->attempt != p->attempt || n->old_epoch != p->old_epoch || n->digest != p->digest)
        return false;
    return (p->state == GUARD && (n->state == ACTIVE || n->state == CLEAN_OLD)) ||
           (p->state == ACTIVE && n->state == CLEAN_NEW) ||
           (p->state == FIX_GUARD && (n->state == FIX_ACTIVE || n->state == FIX_ABORT)) ||
           (p->state == FIX_ACTIVE && n->state == FIX_CLEAN);
}

/* An interrupted replacement can leave both generations in one bank.
 * A missing intermediate decision must be possible even when neither
 * copy survived. Never publish or select this hypothetical record. */
static bool mx_path(const struct typed_choice *p, const struct typed_choice *n)
{
    struct typed_choice mid;

    if (n->seq == p->seq + 1)
        return mx_edge(p, n);
    if (n->seq != p->seq + 2)
        return false;

    if (n->state == GUARD || n->state == FIX_GUARD) {
        /* The missing record terminates the older attempt. */
        mid = *p;
        switch (p->state) {
        case GUARD:      mid.state = CLEAN_OLD; break;
        case FIX_GUARD:  mid.state = FIX_ABORT; break;
        case ACTIVE:     mid.state = CLEAN_NEW; break;
        case FIX_ACTIVE: mid.state = FIX_CLEAN; break;
        default: return false;
        }
    } else {
        /* The missing record belongs to the newer attempt. */
        mid = *n;
        switch (n->state) {
        case CLEAN_NEW: mid.state = ACTIVE; break;
        case FIX_CLEAN: mid.state = FIX_ACTIVE; break;
        case ACTIVE: case CLEAN_OLD: mid.state = GUARD; break;
        case FIX_ACTIVE: case FIX_ABORT: mid.state = FIX_GUARD; break;
        default: return false;
        }
    }
    mid.seq = p->seq + 1;
    return mx_edge(p, &mid) && mx_edge(&mid, n);
}
