#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
import ctypes as c,subprocess as sp,tempfile,unittest,struct
from pathlib import Path
H=Path(__file__).resolve().parent
U=c.c_uint64;I=c.c_uint;R=(U*3)
class V(c.Structure):_fields_=[('epoch',U),('target',U),('pool',U),('slots',I),('at',c.c_uint16*64)]
def bind(tmp):
    q=Path(tmp)/'compact.c';o=Path(tmp)/'compact.so'
    q.write_text('''#include <stdbool.h>
typedef unsigned long long u64;
#include "compact_view.h"
int obs(struct cv_view *v,u64 ep,u64 a,u64 b,unsigned n,const struct cv_run *t,unsigned tn,const struct cv_run *r,unsigned rn){return cv_observe(v,ep,a,b,n,t,tn,r,rn);}
int testspan(const struct cv_view *v,u64 ep,unsigned a,unsigned n,const u64 *phys){return cv_span(v,ep,a,n,phys);}
void pack(const struct cv_view *v,unsigned char *p){cv_pack(v,p);}
''')
    sp.run(['cc','-shared','-fPIC','-O2','-Wall','-Wextra','-Werror','-I',H,q,'-o',o],check=True)
    lib=c.CDLL(str(o));lib.obs.argtypes=[c.POINTER(V),U,U,U,I,c.POINTER(R),I,c.POINTER(R),I]
    lib.testspan.argtypes=[c.POINTER(V),U,I,I,c.POINTER(U)];lib.pack.argtypes=[c.POINTER(V),c.POINTER(c.c_uint8)];return lib
def flatten(r):return [l+i for v,l,n in r for i in range(n)]
def runs(a):
    s=0;z=[]
    for j in range(1,len(a)+1):
        if j==len(a) or a[j]!=a[j-1]+1:z.append((s,a[s],j-s));s=j
    return z
def observe(lib,ep,a,b,slots,t,r):
    view=V();tv=(R*len(t))(*(R(*x) for x in t));rv=(R*len(r))(*(R(*x) for x in r))
    assert lib.obs(c.byref(view),ep,a,b,slots,tv,len(t),rv,len(r))==1;return view
def check(lib,v,t,assigned):
    arr=(c.c_uint8*128)();lib.pack(c.byref(v),arr)
    assert list(struct.unpack('<64H',bytes(arr)))==[assigned.get(j,65535) for j in range(64)]
    for n in range(1,5):
        for i in range(4096-n+1):assert lib.testspan(c.byref(v),v.epoch,i,n,(U*n)(*(4096*z for z in t[i:i+n])))==1
    return 16378
class Positive(unittest.TestCase):
    def test_native_shape_and_canonical_slot_certificate(self):
        with tempfile.TemporaryDirectory() as td:
            lib=bind(td)
            for bases,sz,ep,assigned in [((1280,9500),64,0,{}),((1280,9500),64,7,{1:2999,6:3000,0:73}),((15000,2300),7,36,{0:0,6:4095}),((15000,2300),7,58,{1:2999,6:3000,0:73})]:
                a,b=bases;t=list(range(a,a+4096));p=list(range(b,b+sz))
                for j,v in assigned.items():t[v],p[j]=p[j],t[v]
                view=observe(lib,ep,a,b,sz,runs(t),runs(p));self.assertEqual(check(lib,view,t,assigned),16378)
if __name__=='__main__':unittest.main()
