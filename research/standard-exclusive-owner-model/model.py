#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Pure finite reference model: conditional mount-owned exact authority.

No devices, kernel, privileged actions, or production writer changes.
The only fast authority below assumes ALL metadata/geometry writes are
mediated by the same exclusive backend gate, including unknown writers.
"""
from collections import deque,Counter
from dataclasses import dataclass,replace
import argparse

MAX_GEN=2       # deliberately small; exhaustion fails closed, no wrap
MAX_MOUNT=2     # abstract distinct device/mount incarnations, no reuse
PAGES=4

@dataclass(frozen=True,slots=True)
class Native:
    target:tuple[int,int]
    reserve:int
    protected:int
    bitmap:int
    guard:int
    clean:bool

NATIVE=(
    Native((0,1),2,3,15,1,True),       # initial admitted target
    Native((2,1),0,3,15,1,True),       # stale page 0 becomes reserve
    Native((3,1),2,0,15,1,True),       # stale page 0 becomes metadata
    Native((0,0),2,3,15,1,True),       # alias: invalid
    Native((0,1),2,3,14,1,True),       # allocation bit missing
    Native((0,1),2,3,15,2,True),       # other valid exact guard bytes
    Native((0,1),2,3,15,1,False),      # dirty/unqualified log
)
DIRTY=6

def full_native_audit(meta:int)->bool:
    """Abstract initial census predicate, not an actual NTFS parser."""
    m=NATIVE[meta]
    p=(*m.target,m.reserve,m.protected)
    return (len(set(p))==PAGES and sorted(p)==list(range(PAGES)) and
            m.bitmap==sum(1<<i for i in p) and m.guard in (1,2) and m.clean)

@dataclass(frozen=True,slots=True)
class Cert:
    mount:int
    gen:int
    snapshot:int       # exact full native metadata tuple above, not a hash
    target:tuple[int,int]

@dataclass(frozen=True,slots=True)
class Lease:
    cert:Cert
    selected:int       # logical bits for two fixed target pages
    value:int          # intended abstract user payload bit
    submitted:int=0
    completed:int=0

@dataclass(frozen=True,slots=True)
class State:
    mediated:bool     # a PROVED backend contract, not inferred from mount
    mount:int=0
    gen:int=0
    meta:int=0
    cert:Cert|None=None
    lease:Lease|None=None
    pending:int|None=None  # exclusive untrusted-metadata mutation lease
    visible:int=0     # abstract current four physical payload bits
    durable:int=0     # abstract checked-fence durable payload bits
    frozen:bool=False
    failed:bool=False

def next_gen(s:State)->int:
    return min(MAX_GEN+1,s.gen+1)

def idle(s:State)->bool:
    return s.lease is None and s.pending is None

def token_matches(s:State,c:Cert)->bool:
    # Fast path checks only authority incarnation/epoch and current gate
    # state, NOT actual native bytes. The exact byte equality is a proved
    # inductive invariant tested by reference_invariant() below.
    return (s.mediated and not s.failed and not s.frozen and
            s.mount<=MAX_MOUNT and s.gen<=MAX_GEN and s.pending is None and
            c.mount==s.mount and c.gen==s.gen and s.cert==c)

def qualify(s:State)->State|None:
    # Complete initial native verification must hold the same gate as
    # mutation leases; a pending external mutation cannot overlap it.
    if (not s.mediated or not idle(s) or s.failed or s.frozen or
            s.mount>MAX_MOUNT or s.gen>MAX_GEN or not full_native_audit(s.meta)):
        return None
    return replace(s,cert=Cert(s.mount,s.gen,s.meta,NATIVE[s.meta].target))

def admit(s:State,mask:int,value:int)->State|None:
    if (not idle(s) or s.cert is None or not token_matches(s,s.cert) or
            mask not in (1,2,3) or value not in (0,1)):
        return None
    # Lease spans every native BIO through successful checked flush.
    return replace(s,lease=Lease(s.cert,mask,value))

def begin_unknown(s:State,new_meta:int)->State|None:
    if (not idle(s) or s.frozen or not 0<=new_meta<len(NATIVE)):
        return None
    # Invalidate BEFORE even the first possible protected byte change.
    # A pending writer blocks both admission and qualification.
    return replace(s,gen=next_gen(s),cert=None,pending=new_meta)

def apply_unknown(s:State)->State|None:
    if s.pending is None or s.lease is not None:return None
    return replace(s,meta=s.pending,pending=None)

def submit(s:State,i:int)->State|None:
    l=s.lease
    if (l is None or i not in (0,1) or not token_matches(s,l.cert) or
            not (l.selected&(1<<i)) or l.submitted&(1<<i)):
        return None
    # The driver intentionally uses only its admitted immutable plan.
    # The independent reference asserts this is still the actual target
    # owner in check_transition() -- it is NOT a second assumed audit.
    page=l.cert.target[i]
    val=(s.visible&~(1<<page))|(l.value<<page)
    return replace(s,visible=val,lease=replace(l,submitted=l.submitted|(1<<i)))

def complete(s:State,i:int)->State|None:
    l=s.lease
    if (l is None or i not in (0,1) or not token_matches(s,l.cert) or
            not (l.submitted&(1<<i)) or l.completed&(1<<i)):
        return None
    return replace(s,lease=replace(l,completed=l.completed|(1<<i)))

def flush_ack(s:State)->State|None:
    l=s.lease
    if (l is None or not token_matches(s,l.cert) or
            l.submitted!=l.selected or l.completed!=l.selected):
        return None
    physical=sum(1<<p for i,p in enumerate(l.cert.target)if l.selected&(1<<i))
    # Checked fence after all ordinary completions, then release the lease.
    return replace(s,durable=(s.durable&~physical)|(s.visible&physical),lease=None)

def fail_io(s:State)->State|None:
    if s.lease is None:return None
    # Partial writes may already be visible (or persist at a later crash).
    # No ACK, latch failure, invalidate and require fresh qualification.
    return replace(s,failed=True,gen=next_gen(s),cert=None,lease=None)

def freeze(s:State)->State|None:
    if not idle(s) or s.frozen:return None
    return replace(s,frozen=True,gen=next_gen(s),cert=None)

def thaw(s:State)->State|None:
    if not s.frozen or not idle(s):return None
    return replace(s,frozen=False)

def revoke_backend(s:State)->State|None:
    # The backend may not expose an unmediated mutation path until
    # active DATA/metadata leases have completed/aborted and drained.
    # This models graceful synchronous revocation, not arbitrary
    # asynchronous loss of the underlying enforcement premise.
    if not s.mediated or not idle(s):return None
    return replace(s,mediated=False,gen=next_gen(s),cert=None)

def new_mount(s:State,meta:int,initial_payload:int,*,retain_mediation:bool=True)->State:
    # Mount/incarnation exhaustion is terminal in this finite model.
    # A new incarnation of the same proved controlled backend may
    # qualify anew; replacement with no proof cannot inherit authority.
    return State(s.mediated and retain_mediation,min(MAX_MOUNT+1,s.mount+1),0,meta,
                 visible=initial_payload,durable=initial_payload)

def crash_choices(s:State):
    # Unacknowledged writes need NOT be lost: any subset of current dirty
    # abstract payload bits may persist. A completed checked fence has
    # already placed the acknowledged bits in durable.
    dirty=s.visible^s.durable
    subset=dirty
    while True:
        persist=(s.durable&~subset)|(s.visible&subset)
        # Unknown metadata mutation may be old, new, or unqualified/torn.
        metas={s.meta}
        if s.pending is not None:metas.update((s.pending,DIRTY))
        for meta in sorted(metas):yield new_mount(s,meta,persist)
        if subset==0:break
        subset=(subset-1)&dirty

def reference_invariant(s:State):
    """Independent full-state oracle; NEVER a guard in the fast actions."""
    assert 0<=s.visible<16 and 0<=s.durable<16
    if s.pending is not None:
        assert s.lease is None and s.cert is None
    if s.cert is not None:
        c=s.cert
        assert s.mediated and not s.failed and not s.frozen
        assert c.mount==s.mount<=MAX_MOUNT and c.gen==s.gen<=MAX_GEN
        assert c.snapshot==s.meta and full_native_audit(s.meta)
        assert c.target==NATIVE[s.meta].target
    if s.lease is not None:
        l=s.lease;m=NATIVE[s.meta]
        assert s.cert==l.cert and s.pending is None and token_matches(s,l.cert)
        assert l.selected in (1,2,3) and l.value in (0,1)
        assert l.completed&~l.submitted==0 and l.submitted&~l.selected==0
        assert l.cert.target==m.target
        for i,p in enumerate(l.cert.target):
            if l.selected&(1<<i):
                assert p!=m.reserve and p!=m.protected
                if l.submitted&(1<<i):assert (s.visible>>p)&1==l.value
    if s.failed or s.frozen or not s.mediated:
        assert s.lease is None and s.cert is None

def successors(s:State):
    q=qualify(s)
    if q is not None and q!=s:yield 'full_initial_audit',q
    if s.lease is not None:
        for i in (0,1):
            t=submit(s,i)
            if t is not None:yield 'submit'+str(i),t
            t=complete(s,i)
            if t is not None:yield 'complete'+str(i),t
        t=flush_ack(s)
        if t is not None:yield 'checked_flush_ack',t
        t=fail_io(s)
        if t is not None:yield 'ordinary_eio',t
    elif s.pending is not None:
        t=apply_unknown(s)
        if t is not None:yield 'apply_unknown_metadata',t
    else:
        for mask in (1,2,3):
            for value in (0,1):
                t=admit(s,mask,value)
                if t is not None:yield 'admit_data',t
        for meta in range(len(NATIVE)):
            t=begin_unknown(s,meta)
            if t is not None:yield 'invalidate_before_unknown',t
        t=freeze(s)
        if t is not None:yield 'freeze',t
        t=thaw(s)
        if t is not None:yield 'thaw',t
        t=revoke_backend(s)
        if t is not None:yield 'revoke_backend',t
        # A new device/mount incarnation cannot reuse old proof/writer lease.
        if s.mount<=MAX_MOUNT:
            for meta in (0,1,2,DIRTY):
                yield 'media_or_remount',new_mount(s,meta,0)
                if s.mediated:yield 'unproved_replacement',new_mount(s,meta,0,retain_mediation=False)
    # Crash/media loss can abort any phase; no stale mount certificate.
    if s.mount<=MAX_MOUNT or s.lease is not None or s.pending is not None:
        for t in crash_choices(s):yield 'crash',t

def check_transition(old:State,action:str,new:State):
    reference_invariant(old);reference_invariant(new)
    if action.startswith('submit'):
        l=old.lease;assert l is not None
        i=int(action[-1]);p=l.cert.target[i];m=NATIVE[old.meta]
        assert p==m.target[i] and p not in (m.reserve,m.protected)
        assert old.meta==new.meta and old.durable==new.durable
        assert (new.visible^old.visible)&~(1<<p)==0
    if action=='checked_flush_ack':
        l=old.lease;assert l is not None
        assert l.completed==l.submitted==l.selected and new.lease is None
        assert old.meta==new.meta and old.cert==new.cert
        for i,p in enumerate(l.cert.target):
            if l.selected&(1<<i):assert (new.durable>>p)&1==l.value
    if action=='invalidate_before_unknown':
        assert old.meta==new.meta and new.cert is None and new.pending is not None
        assert new.gen>old.gen or new.gen==MAX_GEN+1
    if action=='apply_unknown_metadata':
        assert old.cert is None and old.pending is not None and new.cert is None
    if action in ('crash','media_or_remount','unproved_replacement','ordinary_eio','freeze','revoke_backend'):
        assert new.cert is None and new.lease is None
    if not old.mediated:assert action not in ('admit_data','checked_flush_ack')

def explore(mediated:bool,depth:int|None):
    start=State(mediated)
    seen={start};queue=deque([(start,0)]);counts=Counter();max_depth=0
    while queue:
        s,d=queue.popleft();max_depth=max(max_depth,d)
        reference_invariant(s)
        if depth is not None and d==depth:continue
        for action,t in successors(s):
            check_transition(s,action,t);counts[action]+=1
            if t not in seen:
                if len(seen)>=1_000_000:raise RuntimeError("model state limit; no completeness claim")
                seen.add(t);queue.append((t,d+1))
    return dict(mediated=mediated,depth=max_depth,complete=(depth is None or max_depth<depth),states=len(seen),transitions=sum(counts.values()),
                admissions=counts['admit_data'],submissions=counts['submit0']+counts['submit1'],
                acknowledged=counts['checked_flush_ack'],ordinary_errors=counts['ordinary_eio'],
                crash_transitions=counts['crash'],unknown_mutations=counts['apply_unknown_metadata'],
                backend_revocations=counts['revoke_backend'],unproved_replacements=counts['unproved_replacement'],
                invariant_violations=0)

def counterexamples():
    s=qualify(State(True));assert s is not None
    t=admit(s,1,1);assert t is not None and t.lease.cert.target[0]==0
    # The enforced gate forbids an external metadata writer during lease.
    assert begin_unknown(t,2) is None
    assert revoke_backend(t) is None
    revoked=revoke_backend(s);assert revoked is not None and revoked.cert is None
    assert qualify(revoked) is None and admit(revoked,1,1) is None
    replacement=new_mount(s,2,0,retain_mediation=False)
    assert replacement.cert is None and qualify(replacement) is None
    # OUTSIDE THE CONTRACT: write not mediated/not invalidated. Same
    # mount/generation, reference snapshot changed, old page 0 now protected.
    external_bypass=replace(s,meta=2)
    assert token_matches(external_bypass,external_bypass.cert)
    bad=admit(external_bypass,1,1);assert bad is not None
    phys=bad.lease.cert.target[0]
    assert phys==NATIVE[bad.meta].protected and phys!=NATIVE[bad.meta].target[0]
    # Even post-checking gen cannot undo a BIO to the wrong owner if
    # metadata changes after the preflight but before submission.
    post_only=replace(t,meta=2,gen=1,cert=None)
    assert post_only.lease.cert.gen!=post_only.gen
    assert post_only.lease.cert.target[0]==NATIVE[post_only.meta].protected
    # A late notification with no pre-invalidation gives the same
    # previously constructed stale generation window.
    # Qualification must not occur while a preinvalidated writer is pending.
    pending=begin_unknown(s,2);assert pending is not None
    assert pending.cert is None and qualify(pending) is None and admit(pending,1,1) is None
    after=apply_unknown(pending);assert after is not None and qualify(after).cert.target[0]==3
    # Same numeric generation, different mount: old token is not valid.
    remount=new_mount(s,2,0)
    stale=replace(remount,cert=s.cert)
    assert stale.cert.gen==stale.gen and stale.cert.mount!=stale.mount
    assert admit(stale,1,1) is None
    # Completed BIO is not a successful durability fence.
    u=submit(t,0);assert u is not None and u.visible!=u.durable
    v=complete(u,0);assert v is not None and v.visible!=v.durable
    crash=list(crash_choices(v))
    assert any(q.durable==v.durable for q in crash)
    ack=flush_ack(v);assert ack is not None and ack.visible==ack.durable
    # Mixed completion order; cannot ACK partial completion.
    both=admit(s,3,1);assert both is not None
    both=complete(submit(both,1),1);assert flush_ack(both) is None
    both=complete(submit(both,0),0);assert flush_ack(both) is not None
    # Failed/completely unproved authority and generation exhaustion fail closed.
    assert qualify(State(False)) is None
    exhausted=begin_unknown(qualify(replace(State(True),gen=MAX_GEN)),1)
    assert exhausted is not None and exhausted.gen==MAX_GEN+1
    assert qualify(apply_unknown(exhausted)) is None
    return {
        'unmediated_or_late_invalidation':{'old_target_page':0,'actual_new_target':3,'stale_page_now':'protected','same_gen':True},
        'post_generation_check_only':{'stale_BIO_target_is_protected':True,'late_ack_refusal_not_repair':True},
        'qualification_during_pending_mutation':'refused',
        'revocation_while_in_flight_or_unproved_replacement':'refused_or_no_fast_authority',
        'mount_generation_reuse':'refused_by_incarnation',
        'completion_without_flush':'crash_can_lose_unacknowledged_data',
        'partial_completion_and_unproved_backend_and_generation_exhaustion':'refused',
    }

if __name__=='__main__':
    import json
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--depth',type=int,default=10)
    p.add_argument('--complete',action='store_true',help='Explore closed finite graph until no new reachable state')
    a=p.parse_args();assert 1<=a.depth<=32
    depth=None if a.complete else a.depth
    good=explore(True,depth);unproved=explore(False,depth)
    assert good['acknowledged']>0 and unproved['admissions']==unproved['acknowledged']==0
    print(json.dumps({'proved_mediated_model':good,'unproved_backend_model':unproved,
                      'explicit_counterexamples':counterexamples()},indent=2,sort_keys=True))
