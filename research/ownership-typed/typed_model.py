#!/usr/bin/env python3
"""Independent bounded crash state oracle, not the C/Rust implementation.
Sector copies may remain old/new; torn decision/descriptor/DATA cells
are recognizable BAD. HOME/guard sectors are old/new only; arbitrary
bystander corruption is a fail-closed case (actual guest tests cover it).
No physical device or input images. Count generated histories, not unique
states or a hardware durability claim.
"""
from dataclasses import dataclass
from itertools import product
from copy import deepcopy
BAD='invalid'
INIT,G,A,CL_OLD,CL_NEW=range(5)
@dataclass(frozen=True)
class Desc:
    guard_seq:int
    attempt:int
    old_epoch:int
    old_token:int
    new_token:int
@dataclass(frozen=True)
class Cert:
    seq:int;attempt:int;old:int;state:int;d:object
@dataclass
class Disk:
    # Each descriptor bank has two independently persistable fragments.
    selectors:list
    banks:list
    home:list     # two mutable physical group sector-sets, symbolic epoch
    guard:list    # primary and mirror, two sectors each
    data:list     # two physical DATA ranges with two cells apiece

def start():
    i=Cert(0,0,0,INIT,None)
    return Disk([i,i,None,None],[[None,None],[None,None]],[0,0],[0,0,0,0],[[0,0],[-1,-1]])
def selected(s):
    good=[c for c in s.selectors if isinstance(c,Cert)]
    assert good
    c=max(good,key=lambda c:c.seq)
    assert all(x==c for x in good if x.seq==c.seq),'conflicting selected copies'
    if c.state!=INIT:
        a=s.banks[c.attempt%2];assert a==[c.d,c.d],'missing selected descriptor'
        d=c.d;assert (d.attempt,d.old_epoch)==(c.attempt,c.old)
        assert c.seq==d.guard_seq+(0 if c.state==G else 2 if c.state==CL_NEW else 1)
    return c
def changes_marker(c):
    k=(c.seq%2)*2
    return [('selectors',(k,),c,True),('selectors',(k+1,),c,True)]
def repair(s,c):
    # A reliable warm barrier is implicit. Never rewrite a valid current
    # replica just to repair its unreadable-CRC sibling. At most one write.
    bank=(c.seq%2)*2
    assert any(s.selectors[i]==c for i in (bank,bank+1))
    return [('selectors',(i,),c,True) for i in (bank,bank+1) if s.selectors[i]!=c]
def change(s,item,which):
    arr,idx,value,tear=item
    xs=getattr(s,arr)
    for i in idx[:-1]:xs=xs[i]
    if which==1:xs[idx[-1]]=value
    elif which==2:xs[idx[-1]]=BAD
    else:assert which==0
def stable(s,phase):
    n=deepcopy(s)
    for item in phase:change(n,item,1)
    return n
def cuts(s,phase):
    for choices in product(*(range(3) if item[-1] else range(2) for item in phase)):
        n=deepcopy(s)
        for item,which in zip(phase,choices):change(n,item,which)
        yield n
def verify(s):
    c=selected(s)
    if c.state==INIT:
        assert s.home==[0,0] and s.guard==[0]*4
        return c,0,0
    d=c.d
    choose_new=c.state in (A,CL_NEW)
    epoch=d.old_epoch+int(choose_new);token=d.new_token if choose_new else d.old_token
    if c.state==A:
        assert s.guard==[1]*4 and all(x in (d.old_epoch,d.old_epoch+1) for x in s.home)
    else:
        assert s.home==[epoch,epoch] and all(x in (0,1) for x in s.guard)
    assert s.data[epoch%2]==[token,token],'selected logical payload wrong'
    return c,epoch,token
def recovery(s):
    c,e,t=verify(s)
    phases=[repair(s,c)]
    if c.state==INIT:return phases
    if c.state==A:
        phases.append([('home',(i,),e,False) for i in range(2)])
        phases.append(changes_marker(Cert(c.seq+1,c.attempt,c.old,CL_NEW,c.d)))
    elif c.state==G:
        phases.append(changes_marker(Cert(c.seq+1,c.attempt,c.old,CL_OLD,c.d)))
    if any(s.guard):phases.append([('guard',(i,),0,False) for i in range(4)])
    return phases
def drained(s):
    for phase in recovery(s):s=stable(s,phase)
    c,e,t=verify(s)
    assert c.state in (INIT,CL_OLD,CL_NEW) and s.guard==[0]*4
    bank=(c.seq%2)*2;assert s.selectors[bank:bank+2]==[c,c]
    return s,e,t
def transaction(s,new_token):
    c,e,old_token=verify(s)
    assert s.guard==[0]*4 and c.state in (INIT,CL_OLD,CL_NEW)
    d=Desc(c.seq+1,c.attempt+1,e,old_token,new_token);g=Cert(d.guard_seq,d.attempt,e,G,d)
    a=Cert(d.guard_seq+1,d.attempt,e,A,d);cl=Cert(d.guard_seq+2,d.attempt,e,CL_NEW,d)
    return [
        repair(s,c), # warm stabilize prior CLEAN; don't rewrite healthy twin
        [('banks',(d.attempt%2,i),d,True) for i in range(2)],
        changes_marker(g),
        [('guard',(i,),1,False) for i in range(4)],
        [('data',(1-e%2,i),new_token,True) for i in range(2)],
        changes_marker(a),
        [('home',(i,),e+1,False) for i in range(2)],
        changes_marker(cl),
        [('guard',(i,),0,False) for i in range(4)],
    ]
def main():
    stable_state=start();counts=[0,0,0,0]
    # One aborted attempt, then two committed epochs. Distinct attempts
    # can reuse the same logical epoch after a cancelled GUARD.
    for attempt,new in enumerate((101,202,303,404)):
        phases=transaction(stable_state,new)
        c0,e0,t0=verify(stable_state);s=stable_state
        for pi,phase in enumerate(phases):
            for cut in cuts(s,phase):
                c,e,t=verify(cut)
                assert (e,t) in ((e0,t0),(e0+1,new))
                drain,e2,t2=drained(cut);assert (e,t)==(e2,t2)
                counts[0]+=1
                # Recovery itself can be interrupted at any phase;
                # every such history must recover to the same decision.
                r=cut
                for replay_phase in recovery(cut):
                    for recut in cuts(r,replay_phase):
                        _,e3,t3=drained(recut);assert (e3,t3)==(e,t)
                        counts[1]+=1
                    r=stable(r,replay_phase)
                # A warm restart selected clean can lose one readable
                # replica (CRC erasure) and still select the same state.
                dc,_,_=verify(drain)
                for k in range(4):
                    if drain.selectors[k]==dc:
                        damaged=deepcopy(drain);damaged.selectors[k]=BAD
                        _,e3,t3=drained(damaged);assert (e3,t3)==(e,t)
                        counts[2]+=1
            s=stable(s,phase)
            if attempt==0 and pi==4:
                # Actual GUARD sees new shadow bytes but no ACTIVE.
                stable_state,e,t=drained(s);assert e==e0 and t==t0
                counts[3]+=1;break
        else:
            stable_state,e,t=drained(s);assert e==e0+1 and t==new
    # Negative: rewriting BOTH healthy CLEAN replicas can destroy the
    # only valid generation if both sectors tear beyond old/new bytes.
    n=start()
    for item in changes_marker(selected(n)):change(n,item,2)
    try:selected(n)
    except AssertionError:pass
    else:raise AssertionError('unsafe repair negative missed')
    print('TYPED_MODEL_PASS phase_cuts=%d replay_recuts=%d single_crc_erasures=%d aborted_attempts=%d; negative unsafe identical rewrite rejected'%tuple(counts))
if __name__=='__main__':main()
