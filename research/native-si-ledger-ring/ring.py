#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Abstract retained-root ring. No native LFS bytes, kernel or device I/O."""
import hashlib,json,struct
from dataclasses import dataclass,replace
P=4096;B=512;Q=2;ZERO=bytes(P);MAX=2**64-1
sha=lambda b:hashlib.sha256(b).hexdigest()
def req(x,m):
    if not x:raise ValueError(m)
def enc(x):
    b=json.dumps(x,sort_keys=True,separators=(',',':')).encode();req(len(b)<=P-40,'wire size')
    a=b'RNG1'+struct.pack('<I',len(b))+b+bytes(P-40-len(b))
    return a+bytes.fromhex(sha(a))
def dec(raw):
    req(len(raw)==P and raw[:4]==b'RNG1' and raw[-32:]==bytes.fromhex(sha(raw[:-32])),'wire integrity')
    n=struct.unpack_from('<I',raw,4)[0];req(0<n<=P-40 and raw[8+n:-32]==bytes(P-40-n),'wire bounds/padding')
    x=json.loads(raw[8:8+n]);req(isinstance(x,dict) and enc(x)==raw,'canonical wire');return x
def candidate(raw):
    # Invalid/torn bytes are allowed only at an unreferenced destination.
    if len(raw)==P and raw[-32:]==bytes.fromhex(sha(raw[:-32])):return dec(raw)
    return None
def check(x,kind,bind):req(x['kind']==kind and x['bind']==bind,'kind/owner')
def home(bind,g):
    # Opaque synthetic stand-in for #99 independently qualified postimage.
    out=bytearray(P)
    for i in range(8):
        datum=f'{bind}:home:{i}'+(f':{g}' if i in (0,1,7) else '')
        out[i*B:i*B+32]=bytes.fromhex(sha(datum.encode()))
    return bytes(out)
def decision_id(bind,g,prev,hd):return sha(f'{bind}:{g}:{prev}:{hd}'.encode())
def pair_bytes(bind,g,prev,nl,nn):
    hd=sha(home(bind,g));d=decision_id(bind,g,prev,hd)
    l=enc(dict(kind='ledger',bind=bind,g=g,idx=g%nl,prev=prev,home=hd,decision=d))
    n=enc(dict(kind='native-evidence-ABSTRACT',bind=bind,g=g,idx=g%nn,prev=prev,home=hd,decision=d,ledger=sha(l)))
    return l,n
def cut(a,b,m):return b''.join((b if m&(1<<i) else a)[i*B:(i+1)*B] for i in range(8))
def family(x,a,b):return len(x)==P and all(x[i:i+B] in (a[i:i+B],b[i:i+B]) for i in range(0,P,B))
def overwrite(xs,i,v):return xs[:i]+(v,)+xs[i+1:]
@dataclass(frozen=True)
class Medium:
    bind:str;ledger:tuple;native:tuple;roots:tuple;banks:tuple;home:bytes
@dataclass(frozen=True)
class View:
    state:str;head:int=-1;stable:int=-1;floor:int=-1;epochs:tuple=()
    need:tuple=()
def at(m,g):
    return m.ledger[g%len(m.ledger)],m.native[g%len(m.native)]
def validate_pair(m,g,prev=None):
    a,b=at(m,g);l,n=dec(a),dec(b);check(l,'ledger',m.bind);check(n,'native-evidence-ABSTRACT',m.bind)
    req(0<=g<=MAX and l['g']==n['g']==g and l['idx']==g%len(m.ledger) and n['idx']==g%len(m.native),'generation/index')
    if prev is not None:req(n['prev']==prev,'chain predecessor')
    req(l['prev']==n['prev'] and l['decision']==n['decision']==decision_id(m.bind,g,n['prev'],n['home']) and l['home']==n['home']==sha(home(m.bind,g)) and n['ledger']==sha(a),'native decision binding')
    req((a,b)==pair_bytes(m.bind,g,n['prev'],len(m.ledger),len(m.native)),'exact wire')
    return l,n
def context(m,epoch,anchor,hold):
    req(0<=hold<=anchor<=MAX and 0<=epoch<=MAX,'checkpoint generation')
    a,b=at(m,anchor);c,d=at(m,hold)
    return dict(bind=m.bind,epoch=epoch,anchor=anchor,hold=hold,bank=epoch%2,
                anchor_l=sha(a),anchor_n=sha(b),hold_l=sha(c),hold_n=sha(d))
def bank_bytes(c):return tuple(enc(dict(c,kind='checkpoint-dependency-ABSTRACT',part=j)) for j in range(Q))
def root_bytes(c,k,bank):return enc(dict(c,kind='root-ABSTRACT',copy=k,deps=sha(b''.join(bank))))
def validate_root(m,k):
    r=dec(m.roots[k]);check(r,'root-ABSTRACT',m.bind);req(r['copy']==k and r['bank']==r['epoch']%2 and 0<=r['hold']<=r['anchor']<=MAX,'root identity')
    c=context(m,r['epoch'],r['anchor'],r['hold']);req(r==dict(c,kind='root-ABSTRACT',copy=k,deps=r['deps']),'root context binding')
    validate_pair(m,r['anchor']);validate_pair(m,r['hold'])
    db=m.banks[r['bank']];req(db==bank_bytes(c) and r['deps']==sha(b''.join(db)),'referenced checkpoint dependencies')
    return r
def shape(m):
    req(2<=len(m.ledger)<=128 and 2<=len(m.native)<=128 and len(m.roots)==2 and len(m.banks)==2 and all(len(a)==Q for a in m.banks),'allocated ring/checkpoint reserve shape')
def inspect(m,native_provider=False):
    # The bool stands for an independently qualified native retained-root and
    # tail reader, not an actual implementation. Refuse even a valid synthetic
    # wire if that independently required proof is absent.
    try:
        req(native_provider,'missing independent native certificate')
        shape(m);a,b=(validate_root(m,k) for k in (0,1));ep=(a['epoch'],b['epoch'])
        req(ep[0]==ep[1] or ep[0]==ep[1]+1,'root epoch/order')
        if ep[0]==ep[1]:req({k:v for k,v in a.items() if k!='copy'}=={k:v for k,v in b.items() if k!='copy'},'same epoch mismatch')
        lo=min(a['hold'],b['hold']);minimum=max(a['anchor'],b['anchor']);cap=min(len(m.ledger),len(m.native))
        req(minimum-lo<cap,'root retained range capacity')
        validate_pair(m,lo);h=lo;pending=None
        while h-lo+1<cap:
            g=h+1
            if g>MAX:break
            old_l,_=at(m,h);la,na=at(m,g);lx,nx=candidate(la),candidate(na)
            # Old valid records outside protected floor may be reclaimed;
            # a valid unexpected future record is never an empty destination.
            for x,kind,mod in ((lx,'ledger',len(m.ledger)),(nx,'native-evidence-ABSTRACT',len(m.native))):
                if x:
                    check(x,kind,m.bind);req(0<=x['g']<=MAX and x['idx']==g%mod and x['g']%mod==g%mod and (x['g']<lo or x['g']==g),'stale/future slot identity')
            if not nx or nx['g']<lo:
                req(not lx or lx['g']<lo,'ledger ahead of qualified native decision')
                break
            wanted_l,wanted_n=pair_bytes(m.bind,g,sha(old_l),len(m.ledger),len(m.native))
            req(na==wanted_n,'native predecessor/decision')
            if la!=wanted_l:
                req(not lx or lx['g']<lo,'checksum-valid wrong next authority')
                pending=g;break
            validate_pair(m,g,sha(old_l));h=g
        # A later retained root may not refer to an incomplete successor.
        if pending is None and m.home!=home(m.bind,h):
            req(h>lo and family(m.home,home(m.bind,h-1),home(m.bind,h)),'unqualified home bytes')
            pending=h;h-=1
        # A checksum-valid orphan beyond the independently scanned head is
        # not a reusable stale record. Reject gaps/future generations even if
        # the currently visible home happens to equal the earlier cohort.
        top=h if pending is None else pending
        for seq,kind in ((m.ledger,'ledger'),(m.native,'native-evidence-ABSTRACT')):
            for i,raw in enumerate(seq):
                x=candidate(raw)
                if x is None:continue
                check(x,kind,m.bind);g=x['g']
                req(0<=g<=top and x['idx']==i and g%len(seq)==i,'orphan/future/foreign ring record')
        if pending is not None:
            req(minimum<=h and ep[0]==ep[1] and family(m.home,home(m.bind,h),home(m.bind,pending)),'checkpoint/order/home preimage')
            req(pending==h+1,'one in-flight transaction only')
            return View('REPAIR',pending,h,lo,ep,tuple(range(lo,pending+1)))
        req(h>=minimum and m.home==home(m.bind,h),'head/root/home')
        return View('STABLE' if ep[0]==ep[1] else 'CHECKPOINT_PENDING',h,h,lo,ep,tuple(range(lo,h+1)))
    except (ValueError,TypeError,KeyError,IndexError,struct.error,UnicodeError,OverflowError):return View('REFUSE')
def policy_ok(p):
    # External assumptions only; no real writer exclusion or native provider.
    return p.get('mode')=='linux-opt-in' and p.get('device_exclusive') and p.get('vfs_reserved') and p.get('native_provider') and p.get('fault_unit')==P
@dataclass(frozen=True)
class Reservation:
    snapshot:Medium;g:int;li:int;ni:int;refs:tuple
def reserve(m,p):
    if not policy_ok(p):return None
    v=inspect(m,p['native_provider'])
    if v.state!='STABLE' or v.head==MAX:return None
    g=v.head+1;li=g%len(m.ledger);ni=g%len(m.native)
    if li in {i%len(m.ledger) for i in v.need} or ni in {i%len(m.native) for i in v.need}:return None
    # Both roots currently use one bank, leaving an independent preallocated
    # whole checkpoint bank. No transaction slot can consume that reserve.
    if v.epochs[0]!=v.epochs[1] or v.epochs[0]==MAX:return None
    return Reservation(m,g,li,ni,v.need)
@dataclass(frozen=True)
class Tx:
    r:Reservation;l:bytes;n:bytes;home:bytes
def make_tx(m,r,p):
    req(r is not None and r==reserve(m,p),'reservation stale/unavailable')
    prev,_=at(m,r.g-1);a,b=pair_bytes(m.bind,r.g,sha(prev),len(m.ledger),len(m.native))
    return Tx(r,a,b,home(m.bind,r.g))
def publish_native(m,t,mask,p):
    req(policy_ok(p) and t.r==reserve(m,p) and m==t.r.snapshot,'reservation media changed')
    j=t.r.ni;return replace(m,native=overwrite(m.native,j,cut(m.native[j],t.n,mask)))
def publish_home(m,t,hm,lm,tail_receipt,p):
    req(policy_ok(p) and m.native==overwrite(t.r.snapshot.native,t.r.ni,t.n) and tail_receipt and m.ledger==t.r.snapshot.ledger and m.roots==t.r.snapshot.roots and m.banks==t.r.snapshot.banks and m.home==t.r.snapshot.home,'phase2 without completed tail dependency')
    return replace(m,ledger=overwrite(m.ledger,t.r.li,cut(m.ledger[t.r.li],t.l,lm)),home=cut(m.home,t.home,hm))
def repair(m,p):
    if not policy_ok(p):return None
    v=inspect(m,p['native_provider'])
    if v.state!='REPAIR':return None
    prev,_=at(m,v.stable);l,n=pair_bytes(m.bind,v.head,sha(prev),len(m.ledger),len(m.native))
    req(m.native[v.head%len(m.native)]==n,'independent decision')
    # Home oracle abstracts #99 verified full-cohort reconstruction; not a
    # generic arbitrary-page recovery function.
    return replace(m,ledger=overwrite(m.ledger,v.head%len(m.ledger),l),home=home(m.bind,v.head))
def ack(m,t,receipts,p):
    if not policy_ok(p) or receipts!=63:return False
    v=inspect(m,p['native_provider'])
    return v.state=='STABLE' and v.head==t.r.g and m.ledger[t.r.li]==t.l and m.native[t.r.ni]==t.n and m.home==t.home
@dataclass(frozen=True)
class Checkpoint:
    snapshot:Medium;c:dict;bank:tuple;ra:bytes;rb:bytes
def plan_checkpoint(m,p,pin=None):
    if not policy_ok(p):return None
    v=inspect(m,p['native_provider'])
    if v.state!='STABLE' or v.epochs[0]==MAX:return None
    hold=v.head if pin is None else pin
    if not v.floor<=hold<=v.head:return None
    c=context(m,v.epochs[0]+1,v.head,hold);bk=bank_bytes(c)
    return Checkpoint(m,c,bk,root_bytes(c,0,bk),root_bytes(c,1,bk))
def publish_deps(m,c,masks,p):
    req(policy_ok(p) and plan_checkpoint(m,p,c.c['hold'])==c and m==c.snapshot and len(masks)==Q,'checkpoint reservation stale')
    j=c.c['bank'];b=tuple(cut(m.banks[j][i],c.bank[i],masks[i]) for i in range(Q));return replace(m,banks=overwrite(m.banks,j,b))
def publish_ra(m,c,mask,deps_receipt,p):
    req(policy_ok(p) and deps_receipt and m.banks==overwrite(c.snapshot.banks,c.c['bank'],c.bank) and m.roots==c.snapshot.roots and m.home==c.snapshot.home and m.ledger==c.snapshot.ledger and m.native==c.snapshot.native,'A before checkpoint dependencies')
    return replace(m,roots=overwrite(m.roots,0,cut(m.roots[0],c.ra,mask)))
def publish_rb(m,c,mask,ra_receipt,p):
    req(policy_ok(p) and ra_receipt and m.roots==(c.ra,c.snapshot.roots[1]) and m.banks==overwrite(c.snapshot.banks,c.c['bank'],c.bank) and m.home==c.snapshot.home and m.ledger==c.snapshot.ledger and m.native==c.snapshot.native,'B before checked A')
    return replace(m,roots=overwrite(m.roots,1,cut(m.roots[1],c.rb,mask)))
@dataclass(frozen=True)
class ResumeB:
    snapshot:Medium
    rb:bytes
def resume_b(m,p):
    # After restart with two VALID but different epochs, derive the expected
    # abstract B solely from actual persisted newer A and referenced bank.
    # No volatile previous Checkpoint object needed. Torn root still refuses.
    if not policy_ok(p) or inspect(m,p['native_provider']).state!='CHECKPOINT_PENDING':return None
    a=validate_root(m,0);b=validate_root(m,1)
    req(a['epoch']==b['epoch']+1,'resume epoch')
    c=context(m,a['epoch'],a['anchor'],a['hold']);bk=bank_bytes(c)
    req(m.banks[c['bank']]==bk and m.roots[0]==root_bytes(c,0,bk),'resume exact context')
    return ResumeB(m,root_bytes(c,1,bk))
def publish_resume_b(m,t,mask,checked_a,p):
    req(t is not None and checked_a and t==resume_b(m,p),'resume without checked newer A')
    return replace(m,roots=overwrite(m.roots,1,cut(m.roots[1],t.rb,mask)))
def genesis(bind,nl,nn):
    req(2<=nl<=128 and 2<=nn<=128,'ring dimensions')
    a,b=pair_bytes(bind,0,'0'*64,nl,nn)
    m=Medium(bind,(a,)+(ZERO,)*(nl-1),(b,)+(ZERO,)*(nn-1),(ZERO,ZERO),((ZERO,)*Q,(ZERO,)*Q),home(bind,0))
    c=context(m,0,0,0);bk=bank_bytes(c)
    return replace(m,roots=(root_bytes(c,0,bk),root_bytes(c,1,bk)),banks=(bk,(ZERO,)*Q))
