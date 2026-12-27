# SPDX-License-Identifier: GPL-2.0-only
"""Independent native FILE/runs/slot admission for the deterministic test workload."""
from policy import j
import pool_write_normal as pool
N,K,B=4096,64,j.B;ops=[(17+139*i,2) for i in range(23)]+[(17,2),(156,2),(3214,2),(17+25*139,2)]
def plan(records,bases,*,stable_native_layout=False):
    slots=[None]*K;events=[]
    for first,n in ops:
        old=list(slots);cand=list(old);avail=iter(k for k,v in enumerate(old) if v is None)
        try:
            for v in range(first,first+n):
                if v in old:cand[old.index(v)]=None
                else:cand[next(avail)]=v
            loc=pool.mapped(cand,bases);runs=list(map(pool.runs,loc))
            if any(len(z)>32 for z in runs):raise pool.rg.pairs.DoesNotFit
            rec=[pool.rg.pairs.new_record(z,r,l) for z,r,l in zip(records,runs,(N,K))]
        except (StopIteration,pool.rg.pairs.DoesNotFit):
            kind='F';loc=pool.mapped(old,bases);rec=records[:] if stable_native_layout else [pool.rg.pairs.new_record(z,pool.runs(rr),l) for z,rr,l in zip(records,loc,(N,K))]
        else:kind='S';slots=cand
        records=rec;events.append((kind,first,n,old,list(slots)))
    return events,records
