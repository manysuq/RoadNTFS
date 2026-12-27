# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary positive admissions via independent complete native FILE encoder."""
import prepared as p
import normal,policy_oracle
pool=normal.pool;rg=pool.rg;nt=rg.nt;B=4096;N=4096;K=64
# Same 27 two-page positions as the existing timing comparison plus 8
# interleaved one/two-page writes to exercise mixed costs in a single mount.
OPS=list(policy_oracle.ops)+[(700,1),(1024,1),(2101,2),(706,1),(4004,2),(3300,1),(3940,2),(259,1)]
def simulate(records,bases,operations,cap=2,headroom=2):
    slots=[None]*K;events=[]
    for first,n in operations:
        user=list(range(first,first+n));old=list(slots)
        cold=sorted(x for x in old if x is not None and x not in user)[:min(cap,n)]
        selected=None
        for kc in range(len(cold)+1):
            keep=cold[:kc];edits=sorted(keep+user);after=old[:];available=iter(i for i,was in enumerate(old) if was is None)
            try:
                for v in edits:
                    if v in old:after[old.index(v)]=None
                    else:after[next(available)]=v
                if after.count(None)<headroom:continue
                phys=pool.mapped(after,bases);runs=list(map(pool.runs,phys))
                if any(len(r)>32 for r in runs):continue
                new_records=[rg.pairs.new_record(z,r,l) for z,r,l in zip(records,runs,(N,K))]
            except(StopIteration,rg.pairs.DoesNotFit):
                continue
            selected=(keep,after,new_records);break
        if selected is None:kind='F';keep=[];after=old;new_records=records
        else:kind='S';keep,after,new_records=selected
        events.append((kind,first,n,old,after,keep));slots,records=after,new_records
    return events,records
def metadata(raw,ids=(64,68)):
    mft=nt.data(nt.rec_decode(raw[nt.get(raw,48,'Q')*B:nt.get(raw,48,'Q')*B+1024],512))[3]
    pos=[nt.mapstart(mft,i*1024,1024,B) for i in ids];return pos,[raw[p:p+1024] for p in pos]
