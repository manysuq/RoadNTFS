#!/usr/bin/env python3
"""Independent finite-state oracle vs the exact C selector topology."""
from pathlib import Path
import tempfile,subprocess as sp,ctypes as ct,itertools
H=Path(__file__).resolve().parent
INIT,GUARD,ACTIVE,ABORT,CLEAN=range(5)
def choices(limit):
    histories=[[(0,0,0,INIT,0)]]
    for _ in range(limit):
        result=[]
        for path in histories:
            seq,attempt,epoch,state,_=path[-1]
            epoch+=state==CLEAN;d=100+attempt%2;g=(seq+1,attempt+1,epoch,GUARD,d)
            result += [path+[g,(seq+2,attempt+1,epoch,ABORT,d)],
                       path+[g,(seq+2,attempt+1,epoch,ACTIVE,d),(seq+3,attempt+1,epoch,CLEAN,d)]]
        histories=result
    return histories
def main():
    cc='''#include <stdint.h>
#include <stdbool.h>
typedef uint32_t u32;typedef uint64_t u64;
enum {INIT,GUARD,ACTIVE,CLEAN_OLD,CLEAN_NEW};
struct typed_choice {u64 seq,attempt,old_epoch;u32 state,digest;};
static u64 current_epoch(const struct typed_choice*s){return s->old_epoch+(s->state==CLEAN_NEW);}
'''+(H/'range_history.h').read_text()+'''
int reachable(struct typed_choice s){return range_reachable(&s);}
int pairwise(struct typed_choice p,struct typed_choice n){return range_history(&p,&n);}
'''
    class C(ct.Structure):
        _fields_=[('s',ct.c_uint64),('a',ct.c_uint64),('e',ct.c_uint64),('k',ct.c_uint32),('d',ct.c_uint32)]
    with tempfile.TemporaryDirectory() as d:
        src=Path(d)/'topology.c';so=Path(d)/'topology.so';src.write_text(cc)
        sp.run(['cc','-std=c11','-shared','-fPIC','-O2','-Wall','-Werror',src,'-o',so],check=True)
        lib=ct.CDLL(str(so));lib.reachable.argtypes=[C];lib.pairwise.argtypes=[C,C]
        histories=choices(6);states=set(x for p in histories for x in p)
        legal={(p[i],p[j]) for p in histories for i in range(len(p)) for j in (i+1,i+2) if j<len(p)}
        queried=0
        for seq,at,ep,st in itertools.product(range(20),range(1,7),range(6),range(1,5)):
            if ep>=at:continue
            x=(seq,at,ep,st,100+(at-1)%2)
            assert bool(lib.reachable(C(*x)))==(x in states),x
            queried+=1
        edges=0
        for p,n in itertools.product(states,repeat=2):
            if n[0]<=p[0] or n[0]>p[0]+3:continue
            assert bool(lib.pairwise(C(*p),C(*n)))==((p,n) in legal),(p,n)
            if p[1]==n[1]:
                bad=(*n[:-1],n[-1]^0x111)
                assert not lib.pairwise(C(*p),C(*bad)),(p,bad)
            edges+=1
        print(f'RANGE_TOPOLOGY_PASS {len(histories)} histories {queried} state checks {edges} ordered pairs')
if __name__=='__main__':main()
