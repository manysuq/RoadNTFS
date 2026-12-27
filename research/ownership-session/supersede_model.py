#!/usr/bin/env python3
"""Positive S-only logical model. Explore every 3-VCN delta and every
between-fsync worker schedule for three epochs, including repeated owners.
Never touches a device and does not model sector loss or persistence ordering."""
from itertools import product
from dataclasses import dataclass
N=3
@dataclass(frozen=True)
class D:
    e:int; src:int; dst:int; home_e:int; home_mask:int; logical:tuple
def read(data,mask):return tuple(data[(mask>>i)&1][i] for i in range(N))
def run(edits,workers):
    owner=[[(s,i,0) for i in range(N)] for s in (0,1)]
    stable=read(owner,0);d=D(0,0,0,0,0,stable)
    e=0;h=(0,0);pending=False;writes=0;checks=0
    for delta,worker in zip(edits,workers):
        if pending and worker:
            h=(d.e,d.dst);pending=False;writes+=1
        assert h in ((d.home_e,d.home_mask),(d.e,d.dst))
        e+=1;prior=d;goal=list(stable)
        for i in range(N):
            if delta>>i&1:
                v=(2,i,e);goal[i]=v
                owner[1-(d.dst>>i&1)][i]=v
                assert read(owner,d.dst)==stable;checks+=1
        assert e==prior.e+1
        d=D(e,prior.dst,prior.dst^delta,*h,tuple(goal))
        assert read(owner,d.dst)==tuple(goal) and (d.home_e,d.home_mask)==h
        # The previous promise remains valid until publication; now this
        # published result is the one returned after a successful fsync.
        stable=tuple(goal);pending=True;checks+=1
    assert pending;h=(d.e,d.dst);writes+=1
    assert h==(len(edits),d.dst) and read(owner,h[1])==stable
    return writes,checks
if __name__=='__main__':
    hist={};cases=checks=0
    for ds in product(range(1,1<<N),repeat=3):
        for ws in product((False,True),repeat=2):
            c,b=run(ds,(False,*ws));hist[c]=hist.get(c,0)+1;cases+=1;checks+=b
    assert set(hist)=={1,2,3} and sum(hist.values())==1372
    print(f'SUPERSEDE_LOGICAL_PASS cases={cases} checked_publishing_boundaries={checks} HOME_writes={hist}')
