/* SPDX-License-Identifier: GPL-2.0-only
 * Range-only selector topology. Neither an INIT nor a legacy fixed/swap
 * certificate is silently reinterpreted under this wire format.
 * An aborted attempt uses two marker generations; a committed attempt
 * uses three and advances layout epoch once. Thus seq is exact here. */
static bool range_reachable(const struct typed_choice *s)
{
    u32 phase= s->state==GUARD?1:s->state==ACTIVE||s->state==CLEAN_OLD?2:3;
    return s->seq==2*(s->attempt-1)+s->old_epoch+phase;
}
static bool range_edge(const struct typed_choice *p,const struct typed_choice *n)
{
    if(n->seq!=p->seq+1)return false;
    if(n->state==GUARD)
        return (p->state==INIT||p->state==CLEAN_OLD||p->state==CLEAN_NEW)&&
               n->attempt==p->attempt+1&&n->old_epoch==current_epoch(p);
    if(n->attempt!=p->attempt||n->old_epoch!=p->old_epoch||n->digest!=p->digest)
        return false;
    return (p->state==GUARD&&(n->state==ACTIVE||n->state==CLEAN_OLD))||
           (p->state==ACTIVE&&n->state==CLEAN_NEW);
}
static bool range_history(const struct typed_choice *p,const struct typed_choice *n)
{
    struct typed_choice m;
    if(n->seq==p->seq+1)return range_edge(p,n);
    if(n->seq!=p->seq+2)return false;
    if(n->state==GUARD){
        m=*p;
        if(p->state==GUARD)m.state=CLEAN_OLD;
        else if(p->state==ACTIVE)m.state=CLEAN_NEW;
        else return false;
    }else{
        m=*n;
        if(n->state==ACTIVE||n->state==CLEAN_OLD)m.state=GUARD;
        else if(n->state==CLEAN_NEW)m.state=ACTIVE;
        else return false;
    }
    m.seq=p->seq+1;return range_edge(p,&m)&&range_edge(&m,n);
}
