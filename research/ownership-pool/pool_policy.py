#!/usr/bin/env python3
"""Real native admission frequency, not an I/O/latency/throughput benchmark.
Start each trace from the same unmodified two ordinary native FILE records.
A non-fit merely **classifies** a future alternate action; no fixed WAL runs.
"""
from pathlib import Path
import random,struct,subprocess as sp,shlex,os,json
FREE=65535;K=64;N=4096
def measure(boot,volume,base,ids,records):
    cmd=shlex.split(os.environ.get('POOL_PLAN_LOADER',''))+[os.environ['POOL_RECORD_BIN'],
           *map(str,[volume,*base,ids[0][0],ids[0][1],ids[1][0],ids[1][1]])]
    def plan(slots,raw,edit):
        args=[','.join(map(str,slots)),','.join(map(str,sorted(set(edit))))]
        res=sp.check_output(cmd+args,input=boot+raw[0]+raw[1])
        if res==b'REFUSE Capacity\n':return None
        assert res[:4]==b'FIT\n' and len(res)==4+2*K+2048,res[:40]
        new=list(struct.unpack_from('<64H',res,4));p=res[4+2*K:]
        return new,[p[:1024],p[1024:]]
    rng=random.Random(27763)
    traces={
        'same_two_discontiguous_pages':[[17,3000] for _ in range(96)],
        'adjacent_pairs_moving_forward':[[2*i,2*i+1] for i in range(96)],
        'uniform_discontiguous_pair':[sorted(rng.sample(range(N),2)) for _ in range(96)],
        'two_among_sixteen_hot_pages':[sorted(rng.sample([16+97*j for j in range(16)],2)) for _ in range(96)],
        'eight_hot_pairs_then_two_new':[[17,3000] if i%10<8 else [100+3*i,2000+2*i] for i in range(96)]
    }
    rows=[]
    for name,cases in traces.items():
        slots=[FREE]*K;raw=list(records);sf=0;fallback=0;peak=0;first=None
        for n,e in enumerate(cases,1):
            new=plan(slots,raw,e)
            if new is None:
                fallback+=1
                if first is None:first=n
            else:
                slots,raw=new;peak=max(peak,K-slots.count(FREE));sf+=1
        rows.append(dict(workload=name,requests=len(cases),pool_fit=sf,needs_independent_fallback=fallback,first_nonfit_1based=first,peak_bound_slots=peak))
    report={'scope':'native two-FILE admission only; no fixed-WAL execution, no timing or durability claim',
            'target_pages':N,'reserve_pages':K,'max_native_runs':32,'rows':rows}
    print('POOL_ADMISSION_STUDY '+json.dumps(report,sort_keys=True),flush=True)
    return report
