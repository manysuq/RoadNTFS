#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Independent generation-set and exact persisted-mask oracle for abstract ring."""
import json,hashlib
from dataclasses import replace
import ring as r
P=r.P
POL=dict(mode='linux-opt-in',device_exclusive=True,vfs_reserved=True,native_provider=True,fault_unit=P)
def req(x,m):
    if not x:raise ValueError(m)
def view(m):return r.inspect(m,True)
def blocked(f,name):
    try:f()
    except ValueError:return
    raise ValueError('illegal operation accepted: '+name)
def independent(h,holds,nl,nn):
    # Explicit set union, unlike the model's contiguous min floor traversal.
    refs=set().union(*(set(range(k,h+1)) for k in holds))
    forbidden_l={x%nl for x in refs};forbidden_n={x%nn for x in refs}
    can=(h+1)%nl not in forbidden_l and (h+1)%nn not in forbidden_n
    return tuple(sorted(refs)),can
def oracle(m,h,holds,stable=True):
    refs,can=independent(h,holds,len(m.ledger),len(m.native));v=view(m)
    req(v.need==refs and v.head==h and v.stable==h and v.state==('STABLE' if stable else 'CHECKPOINT_PENDING'),'independent roots/ledger scan')
    q=r.reserve(m,POL)
    req(bool(q)==(can and stable),'independent capacity/reservation')
    if q:req(q.g==h+1 and q.refs==refs and q.li==(h+1)%len(m.ledger) and q.ni==(h+1)%len(m.native),'exact reservation')
    return q
def preserved(before,after,refs):
    for g in refs:
        req(r.at(before,g)==r.at(after,g),'root-referenced evidence overwritten')
def checkpoint(m,hold,h,old_holds,stats):
    req(h>=hold>=min(old_holds),'oracle checkpoint pin')
    q=r.plan_checkpoint(m,POL,hold);req(q is not None,'reserved checkpoint bank unavailable')
    deps=r.publish_deps(m,q,[255]*r.Q,POL)
    req(deps.ledger==m.ledger and deps.native==m.native and deps.banks[1-q.c['bank']]==m.banks[1-q.c['bank']],'checkpoint consumes transaction evidence or active bank')
    a=r.publish_ra(deps,q,255,True,POL)
    oracle(a,h,(hold,old_holds[1]),False)
    b=r.publish_rb(a,q,255,True,POL);oracle(b,h,(hold,hold))
    req(b.ledger==m.ledger and b.native==m.native,'checkpoint overwrote evidence')
    stats['checkpoints']+=1
    return b,(hold,hold)
def walk(nl,nn):
    bind=hashlib.sha256(f'abstract ring {nl}/{nn}'.encode()).hexdigest();m=r.genesis(bind,nl,nn)
    h=0;holds=(0,0);stats=dict(acknowledged=0,checkpoints=0,full_stops=0,ledger_wraps=0,native_wraps=0,pinned_checkpoints=0,pin_still_full=0,old_live_refs_preserved=0,stale_rejections=0)
    old_root=m.roots[0];wrap_source=None;full_source=None
    for _ in range(3*max(nl,nn)+5):
        q=oracle(m,h,holds)
        if q is None:
            stats['full_stops']+=1
            if h>=max(nl,nn) and full_source is None:full_source=(m,h,holds)
            blocked(lambda:r.make_tx(m,None,POL),'full reserve')
            if stats['pinned_checkpoints']==0 and h>0:
                # A valid root pin retains the previous generation. In a ring
                # of capacity two this stays full; do not treat root epoch as
                # permission to release historical references.
                m,holds=checkpoint(m,h-1,h,holds,stats);stats['pinned_checkpoints']+=1
                q=oracle(m,h,holds)
                if q is None:stats['pin_still_full']+=1
            if q is None:
                m,holds=checkpoint(m,h,h,holds,stats);q=oracle(m,h,holds)
        req(q is not None,'checkpoint did not free capacity under no pin')
        refs,_=independent(h,holds,nl,nn)
        if h+1>=max(nl,nn) and wrap_source is None:wrap_source=(m,h,holds,q)
        t=r.make_tx(m,q,POL);tail=r.publish_native(m,t,255,POL)
        preserved(m,tail,refs);req(view(tail).state=='REPAIR' and r.reserve(tail,POL) is None,'pending decision admission')
        full=r.publish_home(tail,t,255,255,True,POL)
        preserved(m,full,refs);h+=1;oracle(full,h,holds)
        req(r.ack(full,t,63,POL) and all(not r.ack(full,t,i,POL) for i in (0,31,62,64,127)),'receipt gate')
        req(r.repair(tail,POL)==full,'exact pending terminal repair')
        if h%nl==0:stats['ledger_wraps']+=1
        if h%nn==0:stats['native_wraps']+=1
        stats['acknowledged']+=1;stats['old_live_refs_preserved']+=len(refs)
        m=full
    req(wrap_source is not None and full_source is not None,'must exercise stale wrap and full')
    # Gen0 root still checksum-valid but referenced generations and dependency
    # bank have been reclaimed. Never trust a stale root or the larger one.
    stale=replace(m,roots=(old_root,m.roots[1]));req(view(stale).state=='REFUSE' and r.reserve(stale,POL) is None,'stale root after wrap')
    stats['stale_rejections']+=1
    return stats,wrap_source,full_source
def transaction_cuts(source):
    m,h,holds,q=source;nl=len(m.ledger);nn=len(m.native);refs,_=independent(h,holds,nl,nn)
    t=r.make_tx(m,q,POL);fulltail=r.publish_native(m,t,255,POL);final=r.publish_home(fulltail,t,255,255,True,POL)
    tails={'OLD_OR_TORN':0,'DECIDED_REPAIR':0};ph2={'REPAIR':0,'NEW':0};memo={};ack_count=0;tested_receipts=0;repeat_checks=0
    for i in range(256):
        z=r.publish_native(m,t,i,POL);actual=z.native[q.ni]
        expected='REPAIR' if actual==t.n else 'STABLE';v=view(z)
        req(v.state==expected and v.head==(h+1 if expected=='REPAIR' else h),'independent tail cut')
        req(not r.ack(z,t,63,POL),'tail-only false ACK');preserved(m,z,refs)
        if expected=='REPAIR':tails['DECIDED_REPAIR']+=1;req(r.repair(z,POL)==final and r.reserve(z,POL) is None,'pending repair')
        else:tails['OLD_OR_TORN']+=1;req(bool(r.reserve(z,POL)),'safe retry only on independently qualified old head')
    # Deduplicate exact raw persisted pages, not hash equivalence. All mask
    # multiplicities counted independently.
    homes=[r.cut(m.home,t.home,i) for i in range(256)]
    ledgers=[r.cut(m.ledger[q.li],t.l,i) for i in range(256)]
    for i,home in enumerate(homes):
        for j,ledger in enumerate(ledgers):
            k=(home,ledger);want='NEW' if home==t.home and ledger==t.l else 'REPAIR'
            if k not in memo:
                z=r.publish_home(fulltail,t,i,j,True,POL);v=view(z)
                req(v.state==('STABLE' if want=='NEW' else 'REPAIR') and v.head==h+1,'phase2 raw oracle')
                preserved(m,z,refs)
                if want=='REPAIR':
                    req(r.reserve(z,POL) is None and r.repair(z,POL)==final,'partial home/ledger recovery')
                else:req(r.repair(z,POL) is None,'stable not repair')
                for bits in range(128):
                    req(r.ack(z,t,bits,POL)==(want=='NEW' and bits==63),'false receipt ACK')
                    tested_receipts+=1
                memo[k]=want
            req(memo[k]==want,'dedup oracle')
            ph2[want]+=1
            if want=='NEW':ack_count+=1
    # Repeated repair interruptions: OR of old/new sector masks, since only
    # already-derived exact successor is recopied. Verify every unique
    # old/new raw pair's classification and exact repair again. Pairwise
    # OR closure of each dimension is explicitly enumerated independently.
    hm_or={i|j for i in range(256) for j in range(256)}
    lm_or={i|j for i in range(256) for j in range(256)}
    req(hm_or==lm_or==set(range(256)),'repeat mask closure')
    for home,ledger in memo:
        z=replace(fulltail,home=home,ledger=r.overwrite(fulltail.ledger,q.li,ledger))
        if memo[(home,ledger)]=='REPAIR':req(r.repair(z,POL)==final,'repeated exact repair');repeat_checks+=1
    blocked(lambda:r.publish_home(m,t,255,255,True,POL),'home before native decision')
    blocked(lambda:r.publish_home(fulltail,t,255,255,False,POL),'home before checked terminal')
    blocked(lambda:r.publish_native(m,t,255,POL|{'device_exclusive':False}),'expired writer exclusion')
    req(r.reserve(fulltail,POL|{'native_provider':False}) is None and r.repair(fulltail,POL|{'native_provider':False}) is None,'missing native provider')
    stale=replace(m,ledger=r.overwrite(m.ledger,q.li,t.l));req(view(stale).state=='REFUSE','ledger published without terminal')
    # Exact raw future valid generation in a slot whose logical index matches
    # but is not next. A max-generation scan would incorrectly choose it.
    _,future=r.pair_bytes(m.bind,h+1+nn,r.sha(r.at(m,h)[0]),nl,nn)
    corrupt=replace(m,native=r.overwrite(m.native,q.ni,future))
    req(view(corrupt).state=='REFUSE','unexpected future native evidence')
    foreign=bytearray(final.home);foreign[800]^=1
    req(view(replace(final,home=bytes(foreign))).state=='REFUSE','home outside verified cohort family')
    bad=r.overwrite(m.ledger,min(holds)%nl,bytes(P));req(view(replace(m,ledger=bad)).state=='REFUSE','missing retained root authority')
    bad=r.overwrite(m.ledger,h%nl,bytes(P));lost=replace(m,ledger=bad);decision=view(lost)
    if decision.state=='REPAIR':req(r.repair(lost,POL)==m and r.reserve(lost,POL) is None,'retained predecessor reconstructs missing newest authority without admission')
    else:req(decision.state=='REFUSE','missing latest authority must repair/refuse')
    req(r.reserve(m,POL|{'vfs_reserved':False}) is None and r.reserve(m,POL|{'fault_unit':8192}) is None,'external ownership requirement')
    return dict(tail_masks=tails,home_ledger_masks=ph2,receipt_mask_combinations=65536*128,unique_receipt_evaluations=tested_receipts,qualifying_ack_mask_combinations=ack_count,false_ack=0,
                repeat_each_dimension_pairwise_or_masks=65536,repeat_unique_repairs=repeat_checks,no_referenced_overwrite=True)
def checkpoint_cuts(source):
    m,h,holds=source;nl=len(m.ledger);nn=len(m.native);refs,_=independent(h,holds,nl,nn)
    req(r.reserve(m,POL) is None,'full before reserved checkpoint')
    c=r.plan_checkpoint(m,POL);req(c is not None,'checkpoint emergency reserve available even full')
    bank=c.c['bank'];d0=m.banks[bank];new=c.bank;memo={};dep_total=0
    # Independent byte mask oracle. Any partially written inactive bank is
    # unreferenced until its separate checked persistence receipt completes.
    xs=[r.cut(d0[0],new[0],i) for i in range(256)]
    ys=[r.cut(d0[1],new[1],j) for j in range(256)]
    for i,x in enumerate(xs):
        for j,y in enumerate(ys):
            k=(x,y)
            if k not in memo:
                z=r.publish_deps(m,c,(i,j),POL);oracle(z,h,holds);req(r.reserve(z,POL) is None and z.banks[1-bank]==m.banks[1-bank],'inactive dependency cut changed retained root or used transaction space')
                preserved(m,z,refs);memo[k]=True
            dep_total+=1
    deps=r.publish_deps(m,c,(255,255),POL);full_a=r.publish_ra(deps,c,255,True,POL)
    root_a={'OLD':0,'MIXED':0,'REFUSE':0};root_b={'MIXED':0,'RETIRED':0,'REFUSE':0}
    for i in range(256):
        z=r.publish_ra(deps,c,i,True,POL);val=z.roots[0]
        if val==m.roots[0]:oracle(z,h,holds);root_a['OLD']+=1
        elif val==c.ra:
            oracle(z,h,(h,holds[1]),False);root_a['MIXED']+=1
            resume=r.resume_b(z,POL);req(resume is not None,'derive checkpoint resume from persisted A')
            rebuilt=r.publish_resume_b(z,resume,255,True,POL);req(rebuilt==r.publish_rb(z,c,255,True,POL),'exact persisted-state resume B')
        else:req(view(z).state=='REFUSE' and r.resume_b(z,POL) is None,'torn root A');root_a['REFUSE']+=1
        req(r.reserve(z,POL) is None,'premature reuse A');preserved(m,z,refs)
    for i in range(256):
        z=r.publish_rb(full_a,c,i,True,POL);val=z.roots[1]
        if val==m.roots[1]:oracle(z,h,(h,holds[1]),False);root_b['MIXED']+=1;req(r.reserve(z,POL) is None,'premature reuse B')
        elif val==c.rb:
            oracle(z,h,(h,h));root_b['RETIRED']+=1;req(r.reserve(z,POL) and r.reserve(z,POL|{'native_provider':False}) is None,'retirement certificate mandatory')
        else:req(view(z).state=='REFUSE' and r.reserve(z,POL) is None and r.resume_b(z,POL) is None,'torn root B');root_b['REFUSE']+=1
        preserved(m,z,refs)
    stale_bank=replace(full_a,banks=r.overwrite(full_a.banks,bank,d0))
    req(view(stale_bank).state=='REFUSE' and r.reserve(stale_bank,POL) is None,'referenced new bank lost')
    wrong_copy=replace(full_a,roots=(c.ra,c.ra));req(view(wrong_copy).state=='REFUSE','distinct copies')
    reversed_roots=replace(deps,roots=(m.roots[0],c.rb));req(view(reversed_roots).state=='REFUSE','root B published before A')
    req(view(replace(m,banks=(m.banks[0],))).state=='REFUSE','no checkpoint reserve')
    blocked(lambda:r.publish_ra(m,c,255,True,POL),'A before deps')
    blocked(lambda:r.publish_ra(deps,c,255,False,POL),'A before deps receipt')
    blocked(lambda:r.publish_rb(deps,c,255,True,POL),'B before A')
    blocked(lambda:r.publish_rb(full_a,c,255,False,POL),'B before A receipt')
    resume=r.resume_b(full_a,POL);req(resume is not None and r.resume_b(full_a,POL|{'native_provider':False}) is None,'resume independent proof')
    blocked(lambda:r.publish_resume_b(full_a,resume,255,False,POL),'resume B without checked A')
    # Same checkpoint epoch plan must not be used after actual state changes.
    blocked(lambda:r.publish_deps(m,c,(255,255),POL|{'device_exclusive':False}),'checkpoint exclusion revoked')
    return dict(dependency_bank_cut_masks=dep_total,unique_dependency_states=len(memo),root_a_masks=root_a,root_b_masks=root_b,
                premature_reuse=0,missing_provider_refused=True,full_ring_checkpoint_reserve_preserved=True,torn_root_refusal_is_not_recovery=True,valid_mixed_root_resume_cases=root_a['MIXED'])
def boundaries():
    m=r.genesis('boundary',8,8);req(r.inspect(m).state=='REFUSE','native certificate required by default')
    req(r.plan_checkpoint(m,POL,pin=-1) is None,'unqualified dependency pin')
    q=r.reserve(m,POL);t=r.make_tx(m,q,POL);ta=r.publish_native(m,t,255,POL);stable=r.publish_home(ta,t,255,255,True,POL)
    c=r.plan_checkpoint(stable,POL);deps=r.publish_deps(stable,c,(255,255),POL);a=r.publish_ra(deps,c,255,True,POL)
    # Capacity exists under the old floor; checkpoint serialization, not
    # fullness, blocks new mutations while the roots have different epochs.
    refs,free=independent(1,(1,0),8,8);req(free and r.reserve(a,POL) is None,'mixed epoch nonfull no reuse')
    blocked(lambda:r.make_tx(stable,q,POL),'stale reservation snapshot')
    _,future=r.pair_bytes(m.bind,2,r.sha(r.at(m,0)[0]),8,8)
    gap=replace(m,native=r.overwrite(m.native,2,future));req(view(gap).state=='REFUSE' and r.reserve(gap,POL) is None,'orphan beyond first gap')
    # Slot modulo wrap is authorized only for monotone non-wrapping generation.
    g=r.MAX;a,b=r.pair_bytes(m.bind,g,'0'*64,8,8)
    maxm=replace(m,ledger=r.overwrite((r.ZERO,)*8,g%8,a),native=r.overwrite((r.ZERO,)*8,g%8,b),home=r.home(m.bind,g))
    c=r.context(maxm,r.MAX,g,g);bk=r.bank_bytes(c);maxm=replace(maxm,banks=r.overwrite(maxm.banks,c['bank'],bk),roots=(r.root_bytes(c,0,bk),r.root_bytes(c,1,bk)))
    req(view(maxm).state=='STABLE' and view(maxm).head==g and r.reserve(maxm,POL) is None and r.plan_checkpoint(maxm,POL) is None,'generation/epoch overflow stop')
    return dict(native_provider_default_refusal=True,orphan_after_gap_refusal=True,mixed_nonfull_no_admission=True,old_reservation_refused=True,unqualified_pin_refused=True,monotone_u64_generation_and_epoch_overflow_refused=True)
def main():
    runs=[];tests=[]
    for nl,nn in ((2,2),(4,4),(8,4),(4,8),(8,8),(16,8),(16,16)):
        stats,ws,fs=walk(nl,nn);runs.append(dict(ledger_slots=nl,native_slots=nn,**stats))
        if (nl,nn) in ((2,2),(8,4),(4,8)):
            tests.append(dict(ledger_slots=nl,native_slots=nn,wrap_head=ws[1],checkpoint_head=fs[1],transaction=transaction_cuts(ws),checkpoint=checkpoint_cuts(fs)))
    print(json.dumps(dict(qualified=True,scope='abstract ledger and native-evidence rings, explicit native-provider and external ownership prerequisites, not native restart records or hardware cuts',runs=runs,cut_tests=tests,boundaries=boundaries()),indent=2,sort_keys=True))
if __name__=='__main__':main()
