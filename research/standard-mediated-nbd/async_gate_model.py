#!/usr/bin/env python3
"""Bounded model for a prospective kernel-owned terminal backend.

The lock protects short transitions only; lower submits, completions, full
qualification reads and flush are separate events. This is not kernel code.
It assumes a private terminal backing and separate trusted typed owner entry.
"""
from collections import Counter, deque
from dataclasses import dataclass, replace
import json

LIMIT = 5  # finite model bound: no wrap or new authority after exhaustion
PLAN = 0b11
IDLE, SCAN, OWNER, FENCE, FENCED, DRAIN = range(6)
PHASE = ["IDLE", "SCAN", "OWNER", "FENCE", "FENCED", "DRAIN"]

@dataclass(frozen=True)
class S:
    generation: int = 0
    incarnation: int = 0
    cert: int = -1
    phase: int = IDLE
    unknown: int = 0
    protected_ok: bool = True
    submitted: int = 0
    inflight: int = 0
    completed: int = 0
    fence_pending: bool = False
    fence_ok: bool = False
    attempts: int = 0
    acks: int = 0

def clear(s):
    return replace(s,phase=IDLE,submitted=0,inflight=0,completed=0,
                   fence_pending=False,fence_ok=False)

def drained(s):
    return clear(s) if not (s.inflight or s.fence_pending) else s

def revoke(s,variant):
    s=replace(s,cert=-1,generation=min(LIMIT,s.generation+1),
              phase=DRAIN,fence_ok=False)
    if variant=="early_release" and (s.inflight or s.fence_pending):
        return replace(s,phase=IDLE)
    return drained(s)

def transitions(s,variant="correct"):
    if (s.phase==IDLE or variant=="unknown_during_owner" and s.phase==OWNER) and (
            s.unknown<2 and s.generation<LIMIT):
        if variant=="late_invalidate":
            yield "unknown_admit_without_invalidation",replace(s,unknown=s.unknown+1)
        else:
            yield "unknown_admit_invalidate_before_lower_submit",replace(
                s,unknown=s.unknown+1,cert=-1,generation=s.generation+1)
    if s.unknown:
        # Either completion may have modified protected sectors, even on an
        # I/O error. Never assume a failed write made no physical change.
        for change in (False,True):
            yield "unknown_complete_protected" if change else "unknown_complete_data",replace(
                s,unknown=s.unknown-1,protected_ok=s.protected_ok and not change)
    if (s.phase==IDLE and (not s.unknown or variant=="scan_pending")
            and s.generation<LIMIT):
        yield "qualification_start",replace(s,phase=SCAN,cert=-1)
    if s.phase==SCAN:
        yield "scan_complete",replace(s,phase=IDLE,
                                      cert=s.generation if s.protected_ok else -1)
        yield "scan_abort",replace(s,phase=IDLE,cert=-1)
    if s.phase==IDLE and not s.unknown and s.generation<LIMIT:
        # Replacement/remap only after admissions and lower completions drain.
        yield "replace_terminal_backing",replace(s,incarnation=s.incarnation+1,
                                                  generation=s.generation+1,
                                                  cert=-1,protected_ok=True)
    if (s.phase==IDLE and not s.unknown and s.cert==s.generation
            and s.generation<LIMIT and s.attempts<2):
        yield "begin_typed_owner_lease",replace(s,phase=OWNER,attempts=s.attempts+1)
    if s.phase==OWNER:
        for i in (0b01,0b10):
            if not s.submitted&i:
                # Single short critical section checks generation and consumes an
                # exact declared immutable sector range before lower submission.
                yield f"owner_admit_{i}",replace(s,submitted=s.submitted|i,
                                                inflight=s.inflight|i)
        if s.completed==PLAN and not s.inflight:
            yield "checked_flush_submit",replace(s,phase=FENCE,fence_pending=True)
    if s.phase in (OWNER,DRAIN):
        for i in (0b01,0b10):
            if s.inflight&i:
                new=replace(s,inflight=s.inflight&~i,completed=s.completed|i)
                yield f"owner_complete_ok_{i}",drained(new) if s.phase==DRAIN else new
                new=replace(s,inflight=s.inflight&~i)
                yield f"owner_complete_error_{i}",revoke(new,variant)
    if s.phase in (FENCE,DRAIN) and s.fence_pending:
        new=replace(s,fence_pending=False)
        if s.phase==FENCE:
            yield "flush_complete_ok",replace(new,phase=FENCED,fence_ok=True)
            if variant=="unchecked_flush":
                yield "flush_complete_error_ignored",replace(new,phase=FENCED)
            else:
                yield "flush_complete_error",revoke(new,variant)
        else:
            yield "cancelled_flush_drained",drained(new)
    if s.phase in (OWNER,FENCE,FENCED):
        yield "revoke_or_disconnect",revoke(s,variant)
    if s.phase==FENCED:
        yield "publish_checked_ack",clear(replace(s,acks=s.acks+1))

def invariant(s):
    if s.unknown and (s.phase!=IDLE or s.cert!=-1):
        return "unknown admission/pending I/O overlaps certificate or non-idle gate"
    if s.phase==IDLE and (s.inflight or s.fence_pending or s.submitted or s.completed):
        return "gate reopened before lower operations drained"
    if s.phase in (OWNER,FENCE,FENCED) and (s.cert!=s.generation or not s.protected_ok):
        return "active owner lacks current exact protected-state certificate"
    if s.phase==SCAN and s.cert!=-1:
        return "qualification exposes certificate before scan finishes"
    if s.cert!=-1 and (s.cert!=s.generation or not s.protected_ok):
        return "stale qualification"
    if s.inflight & s.completed or (s.inflight|s.completed)&~s.submitted:
        return "completion accounting violated"
    if s.phase==FENCE and (s.completed!=PLAN or s.inflight or not s.fence_pending):
        return "flush before exact completions"
    if s.phase==FENCED and (not s.fence_ok or s.completed!=PLAN or s.inflight or s.fence_pending):
        return "publication enabled without successful checked fence"
    if s.phase==DRAIN and (s.cert!=-1 or not (s.inflight or s.fence_pending)):
        return "revoked owner exposes authority or leaks drained state"
    if not 0<=s.acks<=s.attempts<=2:
        return "publication count"
    return None

def search(variant):
    init=S()
    seen={init:None}
    todo=deque([init])
    edges=Counter()
    while todo:
        s=todo.popleft()
        for event,n in transitions(s,variant):
            edges[event]+=1
            issue=invariant(n)
            if issue:
                trace=[event]
                while seen[s] is not None:
                    old,e=seen[s]
                    trace.append(e)
                    s=old
                return dict(variant=variant,states=len(seen),transitions=sum(edges.values()),
                            violation=issue,witness=list(reversed(trace)))
            if n not in seen:
                seen[n]=(s,event)
                todo.append(n)
    return dict(variant=variant,states=len(seen),transitions=sum(edges.values()),
                terminal_acks=sum(x.acks==2 for x in seen),max_acks=max(x.acks for x in seen),
                event_counts=dict(sorted(edges.items())),violation=None)

def main():
    variants=("correct","early_release","late_invalidate","scan_pending",
              "unknown_during_owner","unchecked_flush")
    results=[search(v) for v in variants]
    assert results[0]["violation"] is None and results[0]["max_acks"]==2
    assert all(r["violation"] for r in results[1:])
    print(json.dumps(results,indent=2))

if __name__=="__main__":
    main()
