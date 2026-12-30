#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Independent exact-state, set, scheduling and receipt oracles."""
import json,random
from dataclasses import replace
import model as m
P=m.P
POL=m.Policy('test','synthetic-device',True,True,True,True)
books={}
def reserve(ctx,x,p,q,now,finished,label):
    # One live issuer per exclusive lease; label is test scenario only.
    if p.lease not in books:books[p.lease]=m.AttemptIssuer(p.lease)
    return m.reserve(ctx,x,p,q,now,finished,books[p.lease].issue())
def req(v,msg):
    if not v:raise ValueError(msg)
def blocked(fn,name):
    try:fn()
    except ValueError:return
    raise ValueError('unsafe operation accepted '+name)
def request(i,c=None,seq=1,t=0,ready=0,reads=(1000,),writes=None,ok=True,after=()):
    c=i if c is None else c
    return m.Request(f'r{i:03}',c,seq,t,ready,frozenset(reads),frozenset((c,) if writes is None else writes),ok,tuple(after))
def external_oracle_capacity(ctx,x,k):
    # Independent explicit sets of each root's references + every current
    # cohort, never an approximate global free-count or root max generation.
    retained=set(ctx.currents)
    for f in ctx.floors:retained.update(range(f,ctx.head+1))
    usedl={g%len(x.ledger) for g in retained};usedn={g%len(x.native) for g in retained};n=0
    for g in range(ctx.head+1,ctx.head+1+k):
        i=g%len(x.ledger);j=g%len(x.native)
        if g>m.MAX or i in usedl or j in usedn:break
        usedl.add(i);usedn.add(j);n+=1
    return n,retained
def preserved(ctx,x,y):
    for g in external_oracle_capacity(ctx,x,0)[1]:req(m.at(x,g)==m.at(y,g),'overwrote independently referenced generation')
def scheduler():
    # First ready request starts now even though others are about to become
    # ready; don't use a timer to increase batch size.
    q=[request(0),request(1,t=1,ready=1),request(2,t=1,ready=1),request(3,t=2,ready=2),request(4,t=2,ready=2),request(5,t=4,ready=4)]
    batches=[];done=set();now=0
    # Illustrative existing group takes two ticks; no extra coalescing wait.
    for now in (0,2,4):
        chosen=m.ready_prefix(q,now,done,16);expected=[a for a in q if a.rid not in done and a.arrival<=now and a.ready<=now]
        req(list(chosen)==expected,'ready-at-boundary selection');batches.append(dict(start=now,ids=[a.rid for a in chosen]));done.update(a.rid for a in chosen)
    req(len(batches[0]['ids'])==1 and len(batches[1]['ids'])==4 and len(batches[2]['ids'])==1,'no batching delay')
    a=request(0,writes=(0,555));b=request(1,reads=(555,));c=request(2)
    req(m.ready_prefix((a,b,c),0,set(),16)==(a,),'write/read conflict stops conservative prefix')
    a=request(0,reads=(777,));b=request(1,reads=(777,));req(len(m.ready_prefix((a,b),0,set(),16))==2,'immutable shared read allowed')
    a=request(2,c=0,seq=1,ready=10);b=request(3,c=0,seq=2);z=request(4,c=1)
    req(m.ready_prefix((a,b,z),0,set(),16)==(z,),'same-cohort sequential order')
    a=request(0,ok=False);b=request(1);req(m.ready_prefix((a,b),0,set(),16)==(b,),'prior DATA failure no group member')
    a=request(0);b=request(1,after=(a.rid,));req(m.ready_prefix((a,b),0,set(),16)==(a,),'explicit order dependency')
    blocked(lambda:m.ready_prefix((a,a),0,set(),16),'duplicate request')
    req(m.ready_prefix((a,),0,{a.rid},16)==(),'no repeated resolved request')
    return dict(boundary_batches=batches,conflict_gates=True,ordered_same_cohort=True,late_not_appended=True,failed_data_not_member=True,shared_immutable_reads=True,no_artificial_wait=True)
def make(k,s=None,n=None):
    s=s or 2*k+4;n=n or s
    x,c=m.genesis('test',k,s,n);q=tuple(request(i) for i in range(k));b=reserve(c,x,POL,q,0,set(),1)
    req(b is not None and len(b.members)==k and external_oracle_capacity(c,x,k)[0]==k,'full independent reservation')
    tail=m.native_publish(b,x,POL,[255]*k);o1,f1=m.receipts(b,POL,1);req(m.phase1_ok(b,tail,POL,o1,f1),'full terminal batch')
    final=m.home_publish(b,tail,POL,[255]*k,[255]*k,o1,f1);o2,f2=m.receipts(b,POL,2)
    return x,c,q,b,tail,o1,f1,final,o2,f2
def expected_prefix(mask,k):
    # Independent bit-pattern oracle; not sorted-generation implementation.
    j=0
    while j<k and mask&(1<<j):j+=1
    return j if mask==(1<<j)-1 else None
def native_prefix_exhaust(k):
    x,c,q,b,tail,o1,f1,final,o2,f2=make(k)
    summary=dict(abstract_subset_cases=1<<k,contiguous=0,gap=0,raw_cases=0,raw_gap=0,raw_prefix=0)
    for mask in range(1<<k):
        want=expected_prefix(mask,k);gens=[c.head+1+i for i in range(k) if mask&(1<<i)]
        req(m.prefix_count(gens,c.head)==want,'prefix algebra')
        summary['contiguous' if want is not None else 'gap']+=1
    # Actual wire cases exhaustive through k=8; k=16 all prefixes, single
    # missing/single full, deterministic mixed subsets using distinct states.
    if k<=8:masks=range(1<<k)
    else:
        rng=random.Random(101);masks=sorted(set([0,(1<<k)-1]+[(1<<i)-1 for i in range(k+1)]+[(1<<i) for i in range(k)]+[((1<<k)-1)^(1<<i) for i in range(k)]+[rng.randrange(1<<k) for _ in range(96)]))
    for mask in masks:
        z=m.native_publish(b,x,POL,[255 if mask&(1<<i) else 0 for i in range(k)]);want=expected_prefix(mask,k);v=m.recover(c,z,POL);summary['raw_cases']+=1;preserved(c,x,z)
        if want is None:
            summary['raw_gap']+=1;req(v.status=='BLOCKED_GAP' and m.advance(c,z,POL,True) is None and reserve(c,z,POL,q,1,set(),2) is None,'orphan gap quarantine')
        else:
            summary['raw_prefix']+=1;req(v.status==('OLD' if want==0 else 'REPAIR') and len(v.prefix)==want,'exact raw prefix')
            if want:
                req(m.advance(c,z,POL,True) is None,'repair required')
                done=m.recover(c,v.correct,POL);req(done.status=='NEW' and len(done.prefix)==want,'exact qualified prefix repair')
                head=m.advance(c,v.correct,POL,True);req(head is not None and head.head==c.head+want,'explicit reconciliation certified')
                req(m.advance(c,v.correct,POL,False) is None,'no advance without reconciliation cert')
            else:req(v.correct==x or v.correct==z,'old-state preservation')
        req(not m.ack_set(b,z,POL,o1,f1,o2,f2),'native-only no ACK')
    # Any phase1 write error (even if bytes did persist) freezes all.
    for r in q:
        o,f=m.receipts(b,POL,1,failed=((r.rid,'terminal'),));req(not m.phase1_ok(b,tail,POL,o,f) and not m.ack_set(b,final,POL,o,f,o2,f2),'phase1 error freeze')
        blocked(lambda:m.home_publish(b,tail,POL,[255]*k,[255]*k,o,f),'phase1 error home publish')
    return summary

def receipt_factor(k):
    x,c,q,b,tail,o1,f1,final,o2,f2=make(k);ids=frozenset(a.rid for a in q)
    tested=0;raw=0;sum_ack=0
    # Exhaustive factorized independent scoped local-error subsets. The live
    # ACK gate delegates to phase2_eligible after shared phase1/actual bytes.
    # Test every subset up to 16; raw wire separately to avoid claiming all
    # Cartesian combinations of media cuts and errors were executed.
    for mask in range(1<<k):
        failed=frozenset(q[i].rid for i in range(k) if mask&(1<<i))
        result=frozenset(a.rid for a in q if m.phase2_eligible(b,POL,a,o2,f2,member_errors=failed))
        expected=ids-failed;req(result==expected,'per-member scoped error subset');tested+=1;sum_ack+=len(result)
        if not mask or mask==(1<<k)-1 or mask&(mask-1)==0 or k<=4:
            ops,f=m.receipts(b,POL,2,failed=tuple((a,'home') for a in failed));req(m.ack_set(b,final,POL,o1,f1,ops,f)==expected,'actual receipt ACK subset');raw+=1
    # Actual shared fence can be used only for each own explicit writes in
    # same phase, device, attempt and before the fence issued.
    for a in q:
        own=f'{b.token}/2/{a.rid}/authority'
        miss=replace(f2,covered=frozenset(x for x in f2.covered if x!=own));req(m.ack_set(b,final,POL,o1,f1,o2,miss)==ids-{a.rid},'foreign/shared flush without own coverage')
        late=tuple(replace(x,complete=f2.issue) if x.oid==own else x for x in o2);req(m.ack_set(b,final,POL,o1,f1,late,f2)==ids-{a.rid},'late completion')
        duplicate=o2+(next(x for x in o2 if x.oid==own),);req(m.ack_set(b,final,POL,o1,f1,duplicate,f2)==ids-{a.rid},'duplicate receipt')
        req(m.ack_set(b,final,POL,o1,f1,o2,f2,data_errors=(a.rid,))==ids-{a.rid},'own DATA error')
    for f in (replace(f2,ok=False),replace(f2,unknown_error=True),replace(f2,device='other-device'),replace(f2,phase=1),replace(f2,covered=f2.covered|{'foreign-op'})):
        req(not m.ack_set(b,final,POL,o1,f1,o2,f),'global/foreign fence')
    req(not m.ack_set(b,final,POL,o1,replace(f1,ok=False),o2,f2),'failed tail fence')
    req(not m.ack_set(b,final,POL,o1,replace(f1,unknown_error=True),o2,f2),'unknown tail error')
    again=reserve(c,x,POL,q,0,set(),2);req(again.token!=b.token,'attempt uniqueness')
    # Replayed earlier fence against identical logical requests, same old head
    # and ready time, not this new attempt.
    req(not m.phase1_ok(again,m.native_publish(again,x,POL,[255]*k),POL,o1,f1),'replayed other attempt receipt')
    ticket=books[POL.lease].issue();one=m.reserve(c,x,POL,q,0,set(),ticket);req(one is not None,'fresh one-use ticket')
    blocked(lambda:m.reserve(c,x,POL,q,0,set(),ticket),'reused attempt ticket')
    newlease=replace(POL,lease='new-lease');newbatch=reserve(c,x,newlease,q,0,set(),3);req(newbatch.token!=b.token and not m.phase1_ok(newbatch,m.native_publish(newbatch,x,newlease,[255]*k),newlease,o1,f1),'other lease receipt')
    new,done=m.deliver_once(ids,frozenset());req(new==ids and done==ids,'one completion')
    new,done=m.deliver_once(ids,done);req(not new,'duplicate completion')
    return dict(error_subsets=tested,actual_raw_ack_subset_cases=raw,qualified_member_receipts=sum_ack,false_ack=0,missing_own_coverage_denied=True,late_duplicate_foreign_fence_denied=True,replayed_attempt_denied=True,global_error_poisons_all=True,deliver_once=True)

def sector_proof():
    x,c,q,b,tail,o1,f1,final,o2,f2=make(2)
    memo={};nt={'OLD':0,'REPAIR':0,'BLOCKED_GAP':0}
    # The two native terminal pages vary independently in old/new sectors.
    for i in range(256):
        a=m.cut(x.native[(c.head+1)%len(x.native)],b.natives[0],i)
        for j in range(256):
            z=m.cut(x.native[(c.head+2)%len(x.native)],b.natives[1],j);key=(a,z)
            mask=(a==b.natives[0])*1+(z==b.natives[1])*2;want=expected_prefix(mask,2);kind='BLOCKED_GAP' if want is None else 'OLD' if not want else 'REPAIR'
            if key not in memo:
                raw=m.native_publish(b,x,POL,[i,j]);v=m.recover(c,raw,POL);req(v.status==kind,'raw native sector oracle');memo[key]=kind;preserved(c,x,raw)
                req(not m.ack_set(b,raw,POL,o1,f1,o2,f2),'raw terminal-only false ack')
                if kind=='REPAIR':req(len(m.recover(c,v.correct,POL).prefix)==want,'exact native prefix repair')
            req(memo[key]==kind,'native exact-state dedupe');nt[kind]+=1
    per=[]
    for selected in range(2):
        a=q[selected];g=c.head+1+selected;j=g%len(x.ledger);old=x.ledger[j]
        homes=[m.cut(x.homes[a.cohort],final.homes[a.cohort],i) for i in range(256)];led=[m.cut(old,b.ledgers[selected],j) for j in range(256)];cache={};full=0
        for i,h in enumerate(homes):
            for k,l in enumerate(led):
                tag=(h,l);good=h==final.homes[a.cohort] and l==b.ledgers[selected]
                if tag not in cache:
                    hm=[255,255];lm=[255,255];hm[selected]=i;lm[selected]=k
                    v=m.home_publish(b,tail,POL,hm,lm,o1,f1);want=frozenset(z.rid for ix,z in enumerate(q) if ix!=selected or good)
                    req(m.ack_set(b,v,POL,o1,f1,o2,f2)==want,'independent per-member raw cut ACK')
                    rec=m.recover(c,v,POL);req(rec.correct==final and rec.status==('NEW' if good else 'REPAIR'),'exact full batch repair');preserved(c,x,v);cache[tag]=good
                    if not good:req(m.advance(c,v,POL,True) is None,'no new admission before reconcile')
                req(cache[tag]==good,'home/ledger exact state dedup');full+=good
        per.append(dict(member=selected,mask_cases=65536,unique_raw_states=len(cache),complete_masks=full,partial_masks=65536-full))
    # Joint corners across independent members: incomplete one may be ACKed
    # only if its own bytes complete; both reconstructed exactly.
    import itertools
    joint=0
    for h0,l0,h1,l1 in itertools.product((0,1,128,255),repeat=4):
        v=m.home_publish(b,tail,POL,[h0,h1],[l0,l1],o1,f1);want=frozenset(a.rid for i,a in enumerate(q) if v.homes[a.cohort]==final.homes[a.cohort] and v.ledger[(c.head+1+i)%len(x.ledger)]==b.ledgers[i])
        req(m.ack_set(b,v,POL,o1,f1,o2,f2)==want and m.recover(c,v,POL).correct==final,'joint independent raw corners');joint+=1
    # A home published without any complete terminal violates dependency.
    wrong=replace(x,homes=final.homes);req(m.recover(c,wrong,POL).status=='REFUSE','out-of-order HOME')
    # After phase2 local error, state with exact raw bytes may be reconciled
    # even if original ACK denied. Recovery never sends old completion.
    return dict(native_pair_cut_masks=nt,native_unique_states=len(memo),per_member=per,joint_corners=joint,false_ack=0)

def ring_walk(k,s,n):
    x,c=m.genesis('test',k,s,n);stats=dict(groups=0,members=0,checkpoints=0,ledger_wraps=0,native_wraps=0,partial_batches=0,protected_comparisons=0,full_stops=0)
    initial=c;attempt=0;now=0
    for turn in range(12):
        q=tuple(request(i,c=i,seq=turn+1,t=now,ready=now) for i in range(k));remaining=list(q);done=set()
        while remaining:
            cap,z=external_oracle_capacity(c,x,len(remaining));attempt+=1;b=reserve(c,x,POL,remaining,now,done,attempt)
            if cap==0:
                stats['full_stops']+=1
                req(b is None,'capacity before native');req(m.checkpoint(c,x,POL,True,False,True,True) is None and m.checkpoint(c,x,POL,True,True,False,True) is None,'mixed/missing deps cannot reclaim')
                d=m.checkpoint(c,x,POL,True,True,True,True);req(d is not None,'conditional root retirement');c=d;stats['checkpoints']+=1
                cap,z=external_oracle_capacity(c,x,len(remaining));attempt+=1;b=reserve(c,x,POL,remaining,now,done,attempt)
            req(b is not None and len(b.members)==cap and tuple(remaining[:cap])==b.members,'whole-prefix capacity reservation without starving remainder')
            if cap<len(remaining):stats['partial_batches']+=1
            tail=m.native_publish(b,x,POL,[255]*cap);preserved(c,x,tail);o1,f1=m.receipts(b,POL,1);final=m.home_publish(b,tail,POL,[255]*cap,[255]*cap,o1,f1);preserved(c,x,final);o2,f2=m.receipts(b,POL,2)
            got=m.ack_set(b,final,POL,o1,f1,o2,f2);req(got==frozenset(a.rid for a in b.members),'live group ACK')
            for i,a in enumerate(b.members):g=c.head+1+i;stats['ledger_wraps']+=int(g%s==0);stats['native_wraps']+=int(g%n==0)
            stats['protected_comparisons']+=len(z);stats['groups']+=1;stats['members']+=cap
            old=c;c=m.advance(c,final,POL,True);req(c is not None and c.head==old.head+cap,'stable group anchor');x=final
            done.update(got);remaining=remaining[cap:];now+=1
        req(len(done)==k,'remainder completes instead of indefinite wait')
    if stats['ledger_wraps'] and stats['native_wraps']:req(m.recover(initial,x,POL).status=='REFUSE','stale anchor after wrap')
    return dict(concurrency=k,ledger_slots=s,native_slots=n,**stats,ready_remainders_completed=True)

def cold_and_capacity():
    x,c=m.genesis('test',3,6,6)
    # Repeated active cohort 2, two never rewritten predecessor authorities.
    for turn in range(3):
        q=(request(2,c=2,seq=turn+1),);b=reserve(c,x,POL,q,turn,set(),turn+1);req(b is not None,'active reservation');t=m.native_publish(b,x,POL,[255]);o,f=m.receipts(b,POL,1);x1=m.home_publish(b,t,POL,[255],[255],o,f);preserved(c,x,x1);c=m.advance(c,x1,POL,True);x=x1
    req(c.head==5 and c.currents==(0,1,5),'cold retained generations');d=m.checkpoint(c,x,POL,True,True,True,True);cap,refs=external_oracle_capacity(d,x,1)
    req(cap==0 and len(refs)==3 and reserve(d,x,POL,(request(2,c=2,seq=4),),4,set(),5) is None,'cold cohort modulo deadlock after retirement')
    # Separate native capacity smaller than ledger; only ready prefix fits.
    x,c=m.genesis('test',4,10,6);q=tuple(request(i) for i in range(4));b=reserve(c,x,POL,q,0,set(),1);req(b and len(b.members)==2,'native capacity bottleneck')
    req(reserve(c,x,replace(POL,locks=False),q,0,set(),1) is None,'no locks no reservation')
    req(reserve(c,x,replace(POL,native_provider=False),q,0,set(),1) is None,'no native certificate')
    req(reserve(c,x,replace(POL,device_exclusive=False),q,0,set(),1) is None,'no exclusive device')
    req(reserve(replace(c,epochs=(1,0)),x,POL,q,0,set(),1) is None,'mixed roots')
    blocked(lambda:m.native_publish(b,x,replace(POL,device='wrong'),[255,255]),'wrong device')
    blocked(lambda:m.native_publish(b,x,POL,[255]),'partial reservation plan')
    forged=replace(b,members=(b.members[0],replace(b.members[1],ready=99)))
    blocked(lambda:m.native_publish(forged,x,POL,[255,255]),'late member forged into frozen batch')
    forged=replace(b,members=(b.members[0],replace(b.members[1],writes=b.members[0].writes)))
    blocked(lambda:m.native_publish(forged,x,POL,[255,255]),'conflicting member forged into frozen batch')
    bad=replace(x,checkpoint_banks=(x.checkpoint_banks[0],));req(reserve(c,bad,POL,q,0,set(),1) is None,'checkpoint reserve missing')
    return dict(cold_generations=[0,1,5],physical_slots_without_protection=3,next_slot_pinned=True,checkpoint_cannot_free_cold_authority=True,native_capacity_ready_prefix=2,writer_native_root_reserve_gates=True)
def main():
    out=dict(qualified=True,scope='synthetic group membership/receipt/capacity/crash model; explicit unimplemented native active root and writer exclusion prerequisites',scheduler=scheduler(),prefix=[dict(k=k,**native_prefix_exhaust(k)) for k in (1,2,4,8,16)],receipt=[dict(k=k,**receipt_factor(k)) for k in (1,2,4,8,16)],sector=sector_proof(),wrap=[ring_walk(k,s,n) for k,s,n in ((1,4,4),(2,8,8),(2,8,4),(4,16,16),(8,32,32),(16,64,64))],cold=cold_and_capacity())
    print(json.dumps(out,indent=2,sort_keys=True))
if __name__=='__main__':main()
