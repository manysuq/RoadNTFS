#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Independent shape reasoning, not a Linux writeback or I/O test."""
from itertools import product

def group(pages,cap,members,member_pages,old=False):
    batches=[];out=[];nr=0;size=0
    for p in pages:
        adjacent=bool(out and p==out[-1]+1 and size<member_pages)
        if out and (len(out)==cap or p<=out[-1] or (old and p>out[-1]+1) or (not adjacent and nr==members)):
            batches.append(out);out=[];nr=size=0;adjacent=False
        if not adjacent:nr+=1;size=0
        out.append(p);size+=1
    if out:batches.append(out)
    return batches
def validate(b):
    return bool(b) and all(0<=p<4096 for p in b) and all(p<q for p,q in zip(b,b[1:]))
def main():
    for pages in product(range(5),repeat=6):
        for cap,members,member_pages in [(1,1,1),(3,2,2),(4,2,1),(8,4,3)]:
            b=group(pages,cap,members,member_pages)
            assert all(validate(x) and len(x)<=cap for x in b)
            assert [p for x in b for p in x]==list(pages)
    assert not validate([1,1]) and not validate([5,4]) and not validate([4096])
    jobs=[61+4*e if e<16 else 320+13*(e-16) if e<40 else 61+4*(e-40) if e<56 else 900+13*(e-56)for e in range(64)]
    groups=[sorted(p+j for p in jobs[i:i+4]for j in range(4))for i in range(0,64,4)]
    assert sum(len(group(g,2048,128,64,True))for g in groups)==40
    assert sum(len(group(g,2048,128,64))for g in groups)==16
    print('MODEL_ONLY ordered/disjoint bounded groups pass; 40 -> 16 modeled batches')
if __name__=='__main__':main()
