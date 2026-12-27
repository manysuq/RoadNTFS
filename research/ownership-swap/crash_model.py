#!/usr/bin/env python3
"""Independent bounded crash model for a preallocated whole-file mapping swap.
No kernel, disks, hashing scheme research, time measurement or general NTFS claims.
"""
from itertools import product
from collections import Counter
import json

T=object()                         # checksum/USA-invalid sector value
SLOTS=range(4); DESC=(4,5); HOME=range(10,14)
class Refuse(Exception): pass
def check(v):
    if not v:raise Refuse
def setv(s,ed):
    a=list(s)
    for k,v in ed:a[k]=v
    return tuple(a)
def payload(e):return (('bytes',e,0),('bytes',e,1))
def bank(gen):return (2*(gen%2),2*(gen%2)+1)
def orient(g):return ((g+1)//2)%2
def pdata(r):return (6+2*r,7+2*r)
def homes(g):
    r=orient(g);return (('target',r),('target',r),('scratch',1-r),('scratch',1-r))
def desc(g):
    return (('owner-pair',g,64,65,orient(g)),
            ('post-images',g,homes(g),payload((g+1)//2)))
def cert(g):return ('cert',g,desc(g) if g%2 else None)
def seed():
    return (cert(0),cert(0),None,None,None,None,*payload(0),*payload(-1),*homes(0))
def latest(s):
    v=[c for i,c in enumerate(s[:4]) if c is not None and c is not T and i in bank(c[1])]
    check(v); gen=max(c[1] for c in v); v=[c for c in v if c[1]==gen]
    check(all(c==v[0] for c in v));return v[0]
def steps(s):
    c=latest(s);g=c[1];check(g%2==0 and clean_read(s)==payload(g//2))
    n=g+1;p=orient(n)
    return [list(zip(pdata(p),payload(n//2+1)))+list(zip(DESC,desc(n))),
            list(zip(bank(n),[cert(n)]*2)),
            list(zip(HOME,homes(n))),
            list(zip(bank(n+1),[cert(n+1)]*2))]
def clean_read(s):
    c=latest(s); g=c[1]; check(g%2==0 and c==cert(g))
    check(tuple(s[i] for i in HOME)==homes(g))
    return tuple(s[i] for i in pdata(orient(g)))
def recovery_steps(s):
    c=latest(s);g=c[1]
    if g%2==0:
        clean_read(s); return []
    check(c==cert(g) and tuple(s[i] for i in DESC)==c[2])
    check(tuple(s[i] for i in pdata(orient(g)))==c[2][1][3])
    return [list(zip(HOME,homes(g))),list(zip(bank(g+1),[cert(g+1)]*2))]
def finish_recovery(s):
    for w in recovery_steps(s):s=setv(s,w)
    return s
def cuts(s,w):
    # Independent old/new/invalid-torn results for every listed sector.
    for pattern in product(range(3),repeat=len(w)):
        yield setv(s,[(i,v if p==1 else T) for (i,v),p in zip(w,pattern) if p!=0])

def main():
    s=seed();counts=Counter()
    for epoch in (1,2,3):
        start=s; phases=steps(s)
        for k,w in enumerate(phases):
            for d in cuts(s,w):
                allowed=[payload(epoch-1),payload(epoch)] if k<2 else [payload(epoch)]
                out=clean_read(finish_recovery(d));assert out in allowed
                counts['append_or_drain_cuts']+=1
                # Recovery itself may lose power during redo or clean publish.
                r=d
                for rw in recovery_steps(r):
                    for rr in cuts(r,rw):
                        assert clean_read(finish_recovery(rr))==out
                        counts['recovery_recuts']+=1
                    r=setv(r,rw)
                if k>=2:
                    # Independent post-ACK failure of any ONE selector sector.
                    for i in SLOTS:
                        cc=setv(d,[(i,T)])
                        assert clean_read(finish_recovery(cc))==payload(epoch)
                        counts['post_ack_single_selector_faults']+=1
            s=setv(s,w)
        assert clean_read(s)==payload(epoch)
        active=setv(setv(start,phases[0]),phases[1])
        for i in (*DESC,*pdata(orient(2*epoch-1))):
            bad=setv(active,[(i,T)])
            try:finish_recovery(bad)
            except Refuse:counts['pre_home_fail_closed']+=1
            else:raise AssertionError('selected corruption accepted')
        # A coherent but unauthorized descriptor is not a warrant to redirect writes.
        g=2*epoch-1
        fake=(('owner-pair',g,64,999,orient(g)),desc(g)[1])
        forged=('cert',g,fake); bad=setv(active,list(zip(DESC,fake))+[(i,forged) for i in bank(g)])
        try:finish_recovery(bad)
        except Refuse:counts['wrong_owner_rejected']+=1
        else:raise AssertionError('wrong owner accepted')
    # Demonstrate why a warm open may not treat a volatile CLEAN as permission
    # to overwrite the previous descriptor. Durable media still selects ACTIVE(1).
    x=seed();p=steps(x)
    durable=setv(setv(x,p[0]),p[1]); warm=setv(setv(durable,p[2]),p[3])
    next_stage=steps(warm)[0]
    # New descriptor partially replaces the old one before warm CLEAN reached media.
    without_guard=setv(durable,[next(e for e in next_stage if e[0]==DESC[0])])
    try:finish_recovery(without_guard)
    except Refuse:counts['unsafe_warm_reuse_counterexamples']+=1
    else:raise AssertionError
    # A successful stable barrier on warm CLEAN first makes the same mutation safe.
    with_guard=setv(warm,[next(e for e in next_stage if e[0]==DESC[0])])
    assert clean_read(finish_recovery(with_guard))==payload(1)
    # Negative control: previous CLEAN + single ACKed ACTIVE replica only -> if
    # ACTIVE later becomes unreadable, a naive fallback can silently lose ACK.
    naked=setv(x,p[0]); naked=setv(naked,[p[1][0]])
    naked=setv(naked,[(p[1][0][0],T)])
    assert clean_read(finish_recovery(naked))==payload(0)
    counts['single_copy_negative_control']=1
    print(json.dumps(dict(counts),sort_keys=True,indent=2))
if __name__=='__main__':main()
