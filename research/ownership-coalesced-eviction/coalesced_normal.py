#!/usr/bin/env python3
from pathlib import Path
import re,sys
import coalesced_gate as cg
import turnover_normal as prior
from ordinary_model import policy
def oracle(changes,current,candidate,tx,target,log):
    expected=[];B=cg.pg.B
    for e,vs in enumerate(changes):
        old=current();before=list(old)
        def accept(nxt):
            assert current()==before
            edit=sorted(v for v in set(x for x in before+nxt if x is not None)
                        if (before.index(v)if v in before else None)!=(nxt.index(v)if v in nxt else None))
            fit=candidate(edit)
            if fit is not None:assert fit[0]==nxt;return fit[1]
        fit=policy(old,vs,accept);assert fit is not None
        nxt,copy,post=fit
        blocks={q:bytes((e*61+i*37+b*11)%256 for b in range(B))for i,q in enumerate(vs)}
        unchanged={q:bytes(target[q*B:q*B+B])for q in copy};blocks.update(unchanged);edit=sorted(blocks)
        tx(edit,[blocks[v]for v in edit],nxt,post)
        assert all(bytes(target[q*B:q*B+B])==a for q,a in unchanged.items())
        if copy:expected.append((e+1,len(vs),len(copy)))
    seen=[tuple(map(int,m))for m in re.findall(r'POOL_COMBINED epoch=(\d+) user=(\d+) copy=(\d+)',log)]
    assert seen==expected and len(seen)>0 and 'POOL_RECENTER' not in log
    return f'coalesced_acks={len(seen)} extra_pages={sum(c for e,n,c in seen)} maintenance_D=0'
if __name__=='__main__':assert sys.argv[1:] in (['forward'],['scattered']);prior.main(sys.argv[1],cg.instrument,oracle)
