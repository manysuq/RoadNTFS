#!/usr/bin/env python3
"""Normal capacity planning: actual native FILE admission plus page-value
semantics. No disk writes under a simulated decision and no timing claim."""
from pathlib import Path
import tempfile,sys,struct,os,subprocess as sp,random,json,shlex
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-pool-write'))
import pool_write_gate as pg
from pool_write_normal import mapped
N=4096;K=64;B=4096;FREE=65535;rg=pg.rg;nt=rg.nt
def main():
    v,res=rg.payload();res=res[:K*B]
    with tempfile.TemporaryDirectory() as name:
        t=Path(name);f=pg.generate(t,True,v,res);raw=f['image'].read_bytes();boot=raw[:512]
        m0=nt.get(raw,48,'Q')*B;mft=nt.data(nt.rec_decode(raw[m0:m0+1024],512))[3]
        pos=[nt.mapstart(mft,i*1024,1024,B) for i in f['ids'][:2]];records=[raw[p:p+1024] for p in pos];base=[p//B for p in f['ranges'][:2]]
        cmd=shlex.split(os.environ.get('POOL_PLAN_LOADER',''))+[os.environ['POOL_RECORD_BIN'],
             *map(str,[len(raw),*base,f['ids'][0],f['seq'][0],f['ids'][1],f['seq'][1]])]
        def admit(slots,old,edits):
            r=sp.check_output(cmd+[','.join(str(FREE if v is None else v) for v in slots),','.join(map(str,edits))],input=boot+b''.join(old))
            if r==b'REFUSE Capacity\n':return None
            assert r[:4]==b'FIT\n' and len(r)==4+2*K+2048
            return [None if x==FREE else x for x in struct.unpack_from('<64H',r,4)], [r[4+2*K:4+2*K+1024],r[4+2*K+1024:]]
        rng=random.Random(27763)
        traces={'same_two':[[17,3000] for _ in range(96)],'adjacent_forward':[[2*i,2*i+1] for i in range(96)],
                'uniform_two':[sorted(rng.sample(range(N),2)) for _ in range(96)],
                'hot16':[sorted(rng.sample([16+97*j for j in range(16)],2)) for _ in range(96)],
                'mixed':[[17,3000] if i%10<8 else sorted([100+3*i,2000+2*i]) for i in range(96)]}
        rows=[]
        for name,trace in traces.items():
            for strategy in ('capacity_only','reset_all_after_capacity'):
                slots=[None]*K;old=records[:];orig=list(range(N));reserve=list(range(-K,0));want=orig[:]
                attempted=len(trace);acks=0;fallback=0;steps=0;copied=0;peak=0;native_max=0
                # All slots contain distinct references; copies may make
                # duplicate VALUES, not duplicate ownership.
                phys={**{base[0]+i:x for i,x in enumerate(orig)},**{base[1]+i:x for i,x in enumerate(reserve)}}
                def values(sl):
                    return [phys[p] for p in mapped(sl,base)[0]]
                for i,changes in enumerate(trace):
                    candidate=admit(slots,old,changes)
                    if candidate is None and strategy=='reset_all_after_capacity':
                        occupied=sorted(q for q in slots if q is not None)
                        if occupied:
                            mant=admit(slots,old,occupied);assert mant is not None and all(x is None for x in mant[0])
                            src=mapped(slots,base)[0];dst=mapped(mant[0],base)[0];old_values=values(slots)
                            for q in occupied:
                                assert dst[q] not in src and phys[src[q]]==want[q]
                                phys[dst[q]]=phys[src[q]]
                            assert values(slots)==old_values==want and values(mant[0])==want
                            slots,old=mant;steps+=1;copied+=len(occupied)
                            candidate=admit(slots,old,changes)
                    if candidate is None:fallback+=1;continue
                    nxt,rec=candidate;src=mapped(slots,base)[0];dst=mapped(nxt,base)[0];prior=values(slots)
                    for j,q in enumerate(changes):
                        assert dst[q] not in src and prior[q]==want[q]
                        want[q]=(1+i)*N+j;phys[dst[q]]=want[q]
                    assert values(slots)==prior and values(nxt)==want
                    slots,old=nxt,rec;acks+=1;peak=max(peak,K-slots.count(None))
                    native_max=max(native_max,*[len(nt.data(nt.rec_decode(b,512))[3]) for b in old])
                rows.append(dict(workload=name,policy=strategy,user_ops=attempted,S_fit=acks,needs_other_policy=fallback,maintenance_D=steps,
                                 maintenance_copy_pages=copied,maintenance_copy_bytes=copied*B,maintenance_extra_DATA_D_edges=steps*2,
                                 peak_used_slots=peak,peak_native_runs=native_max))
        print(json.dumps({'scope':'actual Rust native FILE admissions; maintenance page-value simulation, not kernel timing or recovery',
                          'target_pages':N,'reserve_pages':K,'rows':rows},indent=2))
if __name__=='__main__':main()
