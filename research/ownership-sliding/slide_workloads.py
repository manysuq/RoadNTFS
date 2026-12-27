#!/usr/bin/env python3
"""Real Rust permutation planner + both native 1 KiB FILE postimage budgets.
This models normal data identities, not guest latency or recovery."""
import sliding_gate as sg
from pathlib import Path
import tempfile,subprocess as sp,struct,random,os,shlex,json
rg=sg.rg;nt=sg.nt;N=4096;K=64;B=4096
def map_from(w):
 if w==bytes(512):return [list(range(N)),list(range(N,N+K))]
 assert w[:4]==b'PM01';at=8;maps=[]
 for count in w[4:6]:
  a=[]
  for _ in range(count):
   base,n=struct.unpack_from('<HH',w,at);at+=4;a.extend(range(base,base+n))
  maps.append(a)
 assert not any(w[at:]) and list(map(len,maps))==[N,K] and len(set(maps[0]+maps[1]))==N+K
 return maps
def runs(ids,base):
 a=[]
 for v in ids:
  l=base[0]+v if v<N else base[1]+v-N
  if a and a[-1][1]+a[-1][2]==l:a[-1][2]+=1
  else:a.append([sum(x[2] for x in a),l,1])
 return list(map(tuple,a))
def plan():
 k=Path(os.environ['SLIDE_PLAN_BIN']);cmd=shlex.split(os.environ.get('SLIDE_PLAN_LOADER',''))+[str(k)]
 v,res=rg.payload();rng=random.Random(27763)
 traces={'same_two':[[17,3000] for _ in range(96)],'adjacent_forward':[[2*i,2*i+1]for i in range(96)],'uniform_two':[sorted(rng.sample(range(N),2))for _ in range(96)],'hot16':[sorted(rng.sample([16+97*j for j in range(16)],2))for _ in range(96)],'mixed':[[17,3000]if i%10<8 else sorted([100+3*i,2000+2*i]) for i in range(96)]}
 traces['single_dsync_pressure27']=[[v,v+1]for v in [17+139*i for i in range(23)]+[17,156,3214,3492]]
 with tempfile.TemporaryDirectory()as name:
  t=Path(name);f=sg.gen(t,True,v,res[:K*B]);raw=f['image'].read_bytes();m0=nt.get(raw,48,'Q')*B;ml=nt.data(nt.rec_decode(raw[m0:m0+1024],512))[3]
  pos=[nt.mapstart(ml,i*1024,1024,B) for i in f['ids'][:2]];seed=[raw[p:p+1024]for p in pos];base=[p//B for p in f['ranges'][:2]];out=[]
  for name,edits in traces.items():
   old=bytes(512);rec=seed[:];p=list(range(N+K));want=p[:N];ok=0;peak=[0,0];refused=[]
   for e,vs in enumerate(edits):
    blob=sp.check_output(cmd,input=old+struct.pack('<2H',*vs))
    if blob==b'CAP\n':refused.append(e+1);continue
    assert len(blob)==512
    a,b=map_from(old);n,q=map_from(blob);pairs=[runs(x,base)for x in [n,q]]
    try:post=[rg.pairs.new_record(rec[i],pairs[i],[N,K][i])for i in (0,1)]
    except rg.pairs.DoesNotFit:refused.append(e+1);continue
    assert max(map(len,pairs))<=32
    prev=[p[x]for x in a]
    for j,v in enumerate(vs):
     k=b.index(n[v]);assert q[k]==a[v]and n[v]not in a
     want[v]=p[n[v]]=(1+e)*(N+K)+j
    assert [p[x]for x in a]==prev and [p[x]for x in n]==want
    old,rec=blob,post;ok+=1;peak=[max(c,len(r))for c,r in zip(peak,pairs)]
   out.append(dict(workload=name,attempted=len(edits),S_fit=ok,capacity_needs_F_or_other=len(edits)-ok,first_uncovered_user_call=refused[0] if refused else None,maintenance_D=0,maintenance_data_pages=0,peak_native_runs=peak))
 print(json.dumps(dict(scope='Rust permutation plus actual two FILE sizes, independent byte-value oracle; no QEMU timings',rows=out),indent=2))
if __name__=='__main__':plan()
