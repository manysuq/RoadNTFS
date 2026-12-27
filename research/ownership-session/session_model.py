#!/usr/bin/env python3
"""A small functional ordering model for S→S only, not a block/power simulator.
At each named ordered-write boundary, stop issuing new requests and verify
that recovery picks either the already-ACKed state or the just-published next
state, never an overwritten spare payload. No devices, external input or I/O."""
from dataclasses import dataclass,replace
from itertools import product
N=4
@dataclass(frozen=True)
class Decision:
    session:int; gen:int; prior:int; mask:int; values:tuple
@dataclass(frozen=True)
class Header:
    serial:int; sid:int; base:int; kind:str
@dataclass
class State:
    hdr:Header
    manifest:list
    native:list
    flags:list
    data:list
    acks:list
    fences:dict
    checks:int=0
def root():
    d=Decision(0,0,0,0,())
    return State(Header(0,0,0,'closed'),[d,d,None,None],[0,0],[0,0],
                 [[(k,i,0) for i in range(N)] for k in (0,1)],
                 [tuple((0,i,0) for i in range(N))],{})
def choose(s):
    valid=[d for d in s.manifest if d is not None];m=max(valid,key=lambda d:d.gen)
    assert all(d==m for d in valid if d.gen==m.gen)
    assert all(d.gen<=m.gen and m.gen-d.gen<=2 for d in valid)
    return m
def logical(s,mask):
    return tuple(s.data[(mask>>i)&1][i] for i in range(N))
def verify(s):
    d=choose(s);h=s.hdr;assert h.kind in ('closed','open')
    if h.kind=='closed':
        assert d.gen==h.base and s.native==[d.gen,d.gen]
    else:
        assert d.gen>=h.base
        if d.gen>h.base:
            assert d.session==h.sid and s.flags==[1,1]
            assert all(x in (d.gen-1,d.gen) for x in s.native)
        else:
            assert s.native==[d.gen,d.gen]
    assert all(0<=i<N and s.data[(d.mask>>i)&1][i]==value for i,value in d.values)
    # Against an externally maintained list of user-observable file states.
    read=logical(s,d.mask)
    assert d.gen in (len(s.acks)-1,len(s.acks))
    if d.gen<len(s.acks):
        assert read==s.acks[d.gen]
    # A recovered latest unacknowledged epoch is permitted; its payload is
    # additionally checked against a complete external expectation by txn().
    s.checks+=1;return read
def fence(s,n):s.fences[n]=s.fences.get(n,0)+1;verify(s)
def checkpoint(s):
    d=choose(s)
    if s.native!=[d.gen,d.gen]:
        for i in (0,1):s.native[i]=d.gen;verify(s)
        fence(s,'home')
def open_session(s):
    d=choose(s);h=s.hdr
    assert h.kind=='closed' and s.native==[d.gen,d.gen] and s.flags==[0,0]
    s.hdr=Header(h.serial+1,h.sid+1,d.gen,'open');fence(s,'open')
    for i in (0,1):s.flags[i]=1;verify(s)
    fence(s,'dirty')
def txn(s,delta):
    assert s.hdr.kind=='open' and s.flags==[1,1] and delta
    checkpoint(s);p=choose(s);old=s.acks[-1];assert verify(s)==old
    epoch=p.gen+1;newmask=p.mask^delta;goal=list(old);values=[]
    for i in range(N):
        if delta&(1<<i):
            target=(newmask>>i)&1;value=(2,i,epoch);goal[i]=value;values.append((i,value))
            s.data[target][i]=value
            assert verify(s)==old # selected payload remains intact during every scratch write
    fence(s,'data')
    n=Decision(s.hdr.sid,epoch,p.mask,newmask,tuple(values));goal=tuple(goal)
    assert n.prior==p.mask and p.gen+1==n.gen
    for j in (0,1):
        s.manifest[2*(epoch%2)+j]=n;assert verify(s)==goal
    fence(s,'decision')
    s.acks.append(goal);assert verify(s)==goal
def close(s):
    checkpoint(s);d=choose(s);h=s.hdr;s.hdr=Header(h.serial+1,h.sid,d.gen,'closed');fence(s,'closed')
    for j in (0,1):s.flags[j]=0;verify(s)
    fence(s,'clean')
def main():
    checks=cases=0
    # Cover same, disjoint, partially overlapping, complete and all transitions.
    for a,b,c in product(range(1,1<<N),repeat=3):
        s=root();verify(s);open_session(s);txn(s,a);txn(s,b);txn(s,c);close(s)
        # Reopen empty and then repeat after native guard was fully clean.
        open_session(s);close(s);open_session(s);txn(s,a);close(s)
        assert s.flags==[0,0] and s.native==[4,4] and choose(s).session==3
        assert s.fences['decision']==4 and s.fences['data']==4 and s.fences['home']==4
        checks+=s.checks;cases+=1
    print(f'SESSION_ORDER_MODEL_PASS cases={cases} observed_boundaries={checks}; 3 per-epoch nominal fences plus session start/end')
if __name__=='__main__':main()
