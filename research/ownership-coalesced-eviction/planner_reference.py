#!/usr/bin/env python3
"""Call the actual importable kernel planner on ordinary native FILEs, comparing
a separately implemented host policy, including when a 0-copy plan already fits.
No mounting, user-supplied device, disk addresses in metadata, or kernel debug."""
from pathlib import Path
import tempfile,subprocess as sp,ctypes as ct,random
import ordinary_model as model
rg=model.rg;nt=rg.nt;N,K,B=model.N,model.K,model.B
def run():
    here=Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix='rntfs-bound-planner-') as name:
        t=Path(name);src=t/'bridge.c';lib=t/'plan.so'
        src.write_text('''
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
typedef uint8_t u8;typedef uint16_t u16;typedef uint64_t u64;
#define RMASK 512u
#define B 4096u
static const u64 swap_ranges[2]={10000*4096ull,6500*4096ull};
static const void *memchr_inv(const void *p, int value,size_t size){
 const u8 *b=p;for(size_t i=0;i<size;i++)if(b[i]!=value)return b+i;return NULL;}
static u16 get_unaligned_le16(const u8 *p){return (u16)(p[0]|((u16)p[1]<<8));}
static void put_unaligned_le16(u16 v,u8 *p){p[0]=v&255;p[1]=v>>8;}
#include "pool_map.h"
#include "coalesced_plan.h"
int propose(const u8 *prior,const u16 *user,unsigned int n,unsigned int max,
  ce_native_fit_fn fn,void *ctx,struct ce_plan *plan){
    return ce_plan_bounded(prior,user,n,0,max,2,fn,ctx,plan);
}
''')
        sp.run(['cc','-std=c11','-O2','-fPIC','-shared','-Wall','-Wextra','-Werror','-Wno-unused-function','-Wno-misleading-indentation','-I',here,'-I',here.parent/'ownership-pool-write',src,'-o',lib],check=True)
        class Plan(ct.Structure):
            _fields_=[('next',ct.c_ubyte*512),('edit',ct.c_ushort*10),('keep',ct.c_ushort*8),('n',ct.c_uint),('nk',ct.c_uint),('free',ct.c_uint)]
        U=ct.POINTER(ct.c_ubyte);CB=ct.CFUNCTYPE(ct.c_int,ct.c_void_p,U);dll=ct.CDLL(str(lib))
        dll.propose.argtypes=[U,ct.POINTER(ct.c_ushort),ct.c_uint,ct.c_uint,CB,ct.c_void_p,ct.POINTER(Plan)];dll.propose.restype=ct.c_int
        v,res=rg.payload();f=model.pg.generate(t,True,v,res[:K*B]);raw=f['image'].read_bytes();bases=[p//B for p in f['ranges'][:2]]
        m=nt.get(raw,48,'Q')*B;ml=nt.data(nt.rec_decode(raw[m:m+1024],512))[3]
        pos=[nt.mapstart(ml,i*1024,1024,B) for i in f['ids'][:2]];seed=[raw[p:p+1024] for p in pos]
        traces={'forward':[[2*i,2*i+1]for i in range(96)],'pressure':[[v,v+1]for v in [17+139*i for i in range(23)]+[17,156,3214,3492]],'repeated':[[17,3000]]*96}
        rng=random.Random(9217);traces['scattered']=[sorted(rng.sample(range(N),2)) for _ in range(96)]
        checked=0;fallback=0
        for limit in [0,2,8]:
            for trace in traces.values():
                slots=[None]*K;records=seed[:]
                for vs in trace:
                    def fit(s):
                        rr=[model.runs(x)for x in model.mapped(s,bases)]
                        if max(map(len,rr))>32:return None
                        try:return [rg.pairs.new_record(records[i],rr[i],[N,K][i])for i in (0,1)]
                        except rg.pairs.DoesNotFit:return None
                    expected=model.policy(slots,vs,fit,slack=2,limit=limit)
                    # Explicitly keep the old table byte-for-byte; callbacks
                    # examine only canonical valid layout and current records.
                    pack=lambda vals:b''.join((0 if v is None else v+1).to_bytes(2,'little')for v in vals).ljust(512,b'\0')
                    def unpack(a):return [None if (v:=a[2*i]|a[2*i+1]<<8)==0 else v-1 for i in range(K)]
                    failures=[]
                    @CB
                    def cb(_,new):
                        try:return 0 if fit(unpack(new)) is not None else 1
                        except Exception as e:failures.append(str(e));return -1
                    prev=(ct.c_ubyte*512).from_buffer_copy(pack(slots));p=Plan()
                    rc=dll.propose(prev,(ct.c_ushort*len(vs))(*vs),len(vs),limit,cb,None,ct.byref(p))
                    assert not failures and bytes(prev)==pack(slots)
                    if expected is None:assert rc==1;fallback+=1
                    else:
                        assert rc==0
                        after,copy,post=expected
                        assert list(p.keep[:p.nk])==copy and list(p.edit[:p.n])==sorted(vs+copy) and unpack(p.next)==after and p.free==after.count(None)
                        slots,records=after,post
                    checked+=1
        print(f'COALESCED_PLAN_MODEL_PASS proposals={checked} capacity={fallback} max_extra_sweeps=0,2,8 originals=two_real_native_FILEs')
if __name__=='__main__':run()
