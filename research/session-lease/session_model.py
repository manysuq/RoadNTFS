#!/usr/bin/env python3
"""Finite, non-cryptographic persistence model. Not a real native PnP witness."""
from dataclasses import dataclass,replace
from itertools import product
from typing import Optional

@dataclass(frozen=True)
class Guard:
    lease:str='CLOSED' # latest durably selected lease phase
    anchor:int=0       # seq of a validated terminal transaction at transition
    primary:int=0      # native DIRTY flag from main MFT record
    mirror:int=0       # native DIRTY flag from MFTMirr
    tx:int=0          # sequence of independently selected transaction root
    layout:int=0
    active:str=''      # S or F, never both
    foreign:bool=False # MODEL ONLY. NEVER consulted by a recovery decision
    data:int=0

class Refusal(Exception):pass
def ck(ok):
    if not ok:raise Refusal()
def eligible(s):
    return not s.active
def observed(s):
    return tuple(getattr(s,n) for n in Guard.__dataclass_fields__ if n!='foreign')
def mount_decision(s):
    """No writing implicitly. Selection of both ledgers and independent
    metadata/ownership/geometry proofs are a precondition outside this model."""
    l,p,m=s.lease,s.primary,s.mirror
    if l=='CLOSED':
        ck(eligible(s) and s.tx==s.anchor and (p,m)==(0,0))
        return 'acquire'
    if l=='ACQUIRE':
        ck(eligible(s) and s.tx==s.anchor and (p,m)==(0,0))
        return 'acquire-again' # if native bits have changed, do not adopt foreign dirty
    if l=='OPEN':
        ck(s.tx>=s.anchor and (p,m)==(1,1))
        return 'recover-tx' if s.active else 'continue'
    if l=='DRAIN':
        ck(eligible(s) and s.tx==s.anchor and p==1)
        return 'finish-mirror' # last native primary was never released at this phase
    if l=='RELEASE':
        ck(eligible(s) and s.tx==s.anchor and (p,m)==(0,0))
        return 'confirm-closed' # an observed dirty primary is ambiguous: NO clear
    raise Refusal()
def acquire(s):
    assert mount_decision(s)=='acquire' and not s.foreign
    a=replace(s,lease='ACQUIRE',anchor=s.tx)
    b=replace(a,primary=1);c=replace(b,mirror=1)
    return [a,b,c,replace(c,lease='OPEN')]
def grant(s,kind):
    assert mount_decision(s)=='continue' and not s.foreign
    a=replace(s,tx=s.tx+1,active=kind)
    return [a,replace(a,tx=a.tx+1,active='',layout=a.layout+(kind=='S'),data=a.data+1)]
def close(s):
    assert mount_decision(s)=='continue' and eligible(s) and not s.foreign
    a=replace(s,lease='DRAIN',anchor=s.tx)
    b=replace(a,mirror=0)
    # This order is essential: a cold DRAIN may repeat mirror clear only
    # while the original native dirty primary has never been released.
    c=replace(b,lease='RELEASE')
    d=replace(c,primary=0)
    return [a,b,c,d,replace(d,lease='CLOSED')]
def foreign_history(s):
    # During continuous exclusive live mount a third party cannot intervene.
    # After a power cut we cannot call that boolean an on-media attestation.
    # A stock client may observe a clean native primary, modify dirty flags
    # without changing our private marker, e.g. before writing any user data.
    if s.primary or s.active:return []
    return [replace(s,primary=1,mirror=m,foreign=True) for m in {0,1}]
def probe(s):
    try:return mount_decision(s)
    except Refusal:return 'refuse'
def main():
    clean=Guard(); legal=blocked=foreign=interleavings=0
    for kinds in product('FS',repeat=4):
        chain=acquire(clean);cur=chain[-1]
        for kind in kinds:
            terms=grant(cur,kind);chain+=terms;cur=terms[-1]
        end=close(cur);chain+=end
        assert chain[-1].primary==chain[-1].mirror==0 and chain[-1].layout==kinds.count('S')
        for s in [clean,*chain]:
            action=probe(s)
            if action=='refuse':blocked+=1
            else:legal+=1
            for other in foreign_history(s):
                foreign+=1;assert probe(other)=='refuse', (other,probe(other))
        # Fully open permits alternating F/S over any length without touching
        # native guard again, then closing requires exact terminal witness.
        assert all((s.primary,s.mirror)==(1,1) for s in chain if s.lease=='OPEN')
        # An interrupted unfinished release and a later foreign open can be
        # byte-identical on all modeled evidence. One must not be auto-cleared.
        original_release=end[2];extern=replace(end[3],primary=1,foreign=True)
        assert observed(original_release)==observed(extern)
        assert probe(original_release)==probe(extern)=='refuse'
        # Likewise prepared acquisition with foreign-selected DIRTY cannot
        # be safely adopted just because the in-volume marker is ours.
        prepared=chain[1];rival=replace(chain[0],primary=1,foreign=True)
        assert observed(prepared)==observed(rival) and probe(rival)==probe(prepared)=='refuse'
        for lease in ('CLOSED','ACQUIRE','DRAIN','RELEASE'):
            for q in (0,1):
                bad=Guard(lease=lease,primary=q,mirror=q,tx=1,anchor=0)
                assert probe(bad)=='refuse'
                assert probe(replace(bad,tx=0,active='F'))=='refuse'
                interleavings+=2
    print('SESSION_MODEL_PASS histories=16 allowed_cuts=',legal,'ambiguous_refusals=',blocked,
          'foreign_dirty_never_adopted_or_cleared=',foreign,'contradictory_authorities_refused=',interleavings)
    print('COUNTEREXAMPLE ACM: own acquisition Pdirty/Mclean == foreign dirty; RELEASE: own uncleared Pdirty/Mclean == foreign reopen; automatic repair without external invariant unsafe.')
if __name__=='__main__':main()
