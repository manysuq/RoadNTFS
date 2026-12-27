#!/usr/bin/env python3
"""Finite extensional equivalence on all valid small maps; normal 64-slot
and native geometries are qualified by the kernel positive workload."""
from pathlib import Path
import tempfile,subprocess as sp,ctypes as ct,itertools,struct,json
def main():
    here=Path(__file__).resolve().parent
    original=(here.parent/'ownership-pool-write'/'pool_map.h').read_text()
    fast=(here/'projected.h').read_text()
    c='''
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
typedef uint8_t u8;typedef uint16_t u16;typedef uint64_t u64;
#define RMASK 512u
#define B 4096u
static const u64 swap_ranges[2]={10000*4096ull,6500*4096ull};
static const void *memchr_inv(const void *p, int value,size_t size){const u8 *b=p;for(size_t i=0;i<size;i++)if(b[i]!=value)return b+i;return NULL;}
static u16 get_unaligned_le16(const u8 *p){return (u16)(p[0]|((u16)p[1]<<8));}
static void put_unaligned_le16(u16 v,u8 *p){p[0]=v&255;p[1]=v>>8;}
'''
    states=0;ok=0;pairs=0
    with tempfile.TemporaryDirectory(prefix='rntfs-finite-slot-algebra-') as name:
        t=Path(name)
        for k,n in [(1,3),(2,4),(3,5),(4,5)]:
            p=t/f'caps{k}.c';lib=t/f'caps{k}.so'
            s=c+original.replace('#define PS_K 64u',f'#define PS_K {k}u').replace('#define PS_N 4096u',f'#define PS_N {n}u').replace('static bool ps_relation(', 'static bool old_relation(')+fast
            s+='''
int compare(const u8 *p,const u8 *q){return (old_relation(p,q)?1:0)|(ps_relation(p,q)?2:0);}
'''
            p.write_text(s);sp.run(['cc','-std=c11','-O2','-fPIC','-shared',p,'-o',lib],check=True)
            a=ct.CDLL(str(lib)).compare; a.argtypes=[ct.c_char_p,ct.c_char_p];a.restype=ct.c_int
            maps=[x for x in itertools.product(range(n+1),repeat=k) if len([v for v in x if v])==len(set(x)-{0})]
            packed={x:struct.pack('<'+'H'*k,*x).ljust(512,b'\0')for x in maps}
            def apply(m,s):
                nxt=list(m);empty=iter(i for i,v in enumerate(m)if v==0)
                for v in s:
                    if v in m:nxt[m.index(v)]=0
                    else:
                        j=next(empty,None)
                        if j is None:return None
                        nxt[j]=v
                return tuple(nxt)
            states+=len(maps)
            for x in maps:
                legitimate={apply(x,s)for size in range(1,n+1)for s in itertools.combinations(range(1,n+1),size)}-{None}
                for y in maps:
                    result=a(packed[x],packed[y]);assert result==(3 if y in legitimate else 0),(k,n,x,y,result)
                    pairs+=1;ok+=y in legitimate
    print('SLOT_RELATION_EXHAUSTIVE '+json.dumps(dict(canonical_states=states,ordered_pairs=pairs,reachable_nonempty_sorted_exchanges=ok)))
if __name__=='__main__':main()
