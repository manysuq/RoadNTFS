#!/usr/bin/env python3
"""Normal geometry, new bounded candidate policy. No device or mounted image."""
from pathlib import Path
import tempfile,sys,struct,os,subprocess as sp,random,json,shlex
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-pool-write'))
import pool_write_gate as pg
from pool_write_normal import mapped, runs
rg,nt=pg.rg,pg.rg.nt
N,K,B,FREE=4096,64,4096,65535

def policy(slots,vs,accept,slack=2,limit=8):
    """Use only previously occupied slots for copying; never recycle these
    releases in the same decision. Reserve headroom is policy, not authority."""
    assert vs==sorted(set(vs)) and all(0<=v<N for v in vs)
    if not vs or len(vs)>K:return None
    homes={v:j for j,v in enumerate(slots)if v is not None}
    earlier_free=[j for j,v in enumerate(slots)if v is None]
    # New edits cannot use even a simultaneously returned old user's slot.
    if sum(v not in homes for v in vs)>len(earlier_free):return None
    cold=sorted(v for v in homes if v not in vs)
    for n in range(min(len(cold),limit,K-len(vs))+1):
        keep=cold[:n];all_v=sorted(vs+keep);a=slots[:];it=iter(earlier_free)
        for v in all_v:
            if v in homes:a[homes[v]]=None
            else:a[next(it)]=v
        if a.count(None)<slack:continue
        candidate=accept(a)
        if candidate is not None:return a,keep,candidate
    return None

def main():
  v,res=rg.payload();res=res[:K*B]
  with tempfile.TemporaryDirectory()as name:
    f=pg.generate(Path(name),True,v,res);raw=f['image'].read_bytes();boot=raw[:512]
    m0=nt.get(raw,48,'Q')*B;ml=nt.data(nt.rec_decode(raw[m0:m0+1024],512))[3]
    pos=[nt.mapstart(ml,i*1024,1024,B)for i in f['ids'][:2]]
    bases=[p//B for p in f['ranges'][:2]];seed=[raw[p:p+1024]for p in pos]
    cmd=shlex.split(os.environ.get('POOL_PLAN_LOADER',''))+[os.environ['POOL_RECORD_BIN'],*map(str,[len(raw),*bases,f['ids'][0],f['seq'][0],f['ids'][1],f['seq'][1]])]
    rng=random.Random(27763)
    traces={'same_two':[[17,3000]for _ in range(96)],'adjacent_forward':[[2*i,2*i+1]for i in range(96)],'uniform_two':[sorted(rng.sample(range(N),2))for _ in range(96)],'hot16':[sorted(rng.sample([16+97*j for j in range(16)],2))for _ in range(96)],'mixed':[[17,3000]if i%10<8 else sorted([100+3*i,2000+2*i])for i in range(96)]}
    rows=[]
    for name,edits in traces.items():
        rec=seed[:];slots=[None]*K;want=list(range(N));reserve=list(range(-K,0));phys=dict(zip(*[sum(z,[]) for z in [mapped(slots,bases),[want[:],reserve]]]))
        ok=copied=affected=peak=0;native_max=[0,0];refused=[]
        for i,vs in enumerate(edits):
            def accept(a):
                q=[runs(x)for x in mapped(a,bases)]
                if max(map(len,q))>32:return None
                try:return [rg.pairs.new_record(rec[k],q[k],[N,K][k])for k in (0,1)]
                except rg.pairs.DoesNotFit:return None
            result=policy(slots,vs,accept)
            if result is None:refused.append(i);continue
            nxt,copy,post=result;both=sorted(vs+copy)
            data=sp.check_output(cmd+[','.join(str(FREE if v is None else v)for v in slots),','.join(map(str,both))],input=boot+b''.join(rec))
            assert data.startswith(b'FIT\n') and len(data)==4+2*K+2048
            rust=[None if x==FREE else x for x in struct.unpack_from('<64H',data,4)]
            assert rust==nxt and data[4+2*K:]==b''.join(post)
            a,b=mapped(slots,bases);na,nb=mapped(nxt,bases);assert len(set(na+nb))==N+K
            old=[phys[x]for x in a];assert old==want
            # Copy all selected source VALUES before writing. Destinations
            # must be exclusively prior scratch, including unchanged bytes.
            batch={q:old[q]for q in copy}
            for j,q in enumerate(vs):batch[q]=(i+1)*N+j
            assert len({na[q]for q in both})==len(both) and {na[q]for q in both}<=set(b)
            for q in both:phys[na[q]]=batch[q]
            assert [phys[x]for x in a]==old
            for q in vs:want[q]=batch[q]
            assert [phys[x]for x in na]==want
            slots,rec=nxt,post;ok+=1;copied+=len(copy);affected+=int(bool(copy));peak=max(peak,len(copy))
            native_max=[max(mx,len(nt.data(nt.rec_decode(z,512))[3]))for mx,z in zip(native_max,rec)]
        rows.append(dict(workload=name,attempted=len(edits),user_S_acks=ok,durable_S_decisions=ok,separate_maintenance_D=0,coalesced_copy_pages=copied,user_acks_with_copied_pages=affected,peak_extra_pages_one_ack=peak,peak_native_runs=native_max,requires_other_policy=refused))
    print(json.dumps(dict(scope='ordinary model; exact Rust plans and actual two native FILEs; no QEMU or recovery numbers',reserve_pages=K,headroom_pages=2,max_extra_pages=8,rows=rows),indent=2))
if __name__=='__main__':main()
