#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Abstract group-commit, NOT native NTFS layout/replay or actual I/O."""
import hashlib,json,struct
from dataclasses import dataclass,replace
P=4096;B=512;ZERO=bytes(P);MAX=2**64-1
sha=lambda b:hashlib.sha256(b).hexdigest()
def req(v,m):
    if not v:raise ValueError(m)
def enc(x):
    q=json.dumps(x,sort_keys=True,separators=(',',':')).encode();req(len(q)<=P-40,'wire size')
    a=b'GC01'+struct.pack('<I',len(q))+q+bytes(P-40-len(q));return a+bytes.fromhex(sha(a))
def dec(a):
    req(len(a)==P and a[:4]==b'GC01' and a[-32:]==bytes.fromhex(sha(a[:-32])),'wire integrity')
    sz=struct.unpack_from('<I',a,4)[0];req(0<sz<=P-40 and a[8+sz:-32]==bytes(P-40-sz),'wire bounds')
    q=json.loads(a[8:8+sz]);req(isinstance(q,dict) and enc(q)==a,'canonical record');return q
def valid(a):
    if len(a)==P and a[-32:]==bytes.fromhex(sha(a[:-32])):return dec(a)
    return None
def cut(a,b,m):return b''.join((b if m&(1<<i) else a)[i*B:(i+1)*B] for i in range(8))
def family(x,a,b):return len(x)==P and all(x[i:i+B] in (a[i:i+B],b[i:i+B]) for i in range(0,P,B))
def overwrite(t,i,x):return t[:i]+(x,)+t[i+1:]
def home(owner,c,g):
    # Opaque exact home family; #99 provides the separate actual bounded
    # predecessor-authority proof. This function is not real FILE recovery.
    a=bytearray(P)
    for i in range(8):
        x=f'{owner}/{c}/{i}'+(f'/{g}' if i in (0,1,7) else '')
        a[i*B:i*B+32]=bytes.fromhex(sha(x.encode()))
    return bytes(a)
@dataclass(frozen=True)
class Request:
    rid:str;cohort:int;sequence:int;arrival:int;ready:int;reads:frozenset;writes:frozenset
    data_ok:bool=True;after:tuple=()
def disjoint(a,b):
    return a.cohort!=b.cohort and not (a.writes&(b.writes|b.reads) or b.writes&(a.writes|a.reads))
def ready_prefix(queue,now,finished,limit):
    # No intentional delay, no adding late arrivals once membership frozen.
    ordered=sorted(queue,key=lambda q:(q.arrival,q.rid));ready=[]
    req(len({q.rid for q in ordered})==len(ordered) and len({(q.cohort,q.sequence) for q in ordered})==len(ordered),'duplicate request/sequence')
    for i,q in enumerate(ordered):
        if q.rid in finished or q.arrival>now or q.ready>now or not q.data_ok or any(k not in finished for k in q.after):continue
        # Earlier unresolved same-cohort fsync cannot be overtaken even if it
        # hasn't completed its own DATA/preflight; explicit dependencies also.
        if any(z.cohort==q.cohort and z.sequence<q.sequence and z.rid not in finished for z in ordered):continue
        ready.append(q)
    picked=[]
    for q in ready:
        if len(picked)>=limit or any(not disjoint(q,z) for z in picked):break
        picked.append(q)
    return tuple(picked)
@dataclass(frozen=True)
class Media:
    owner:str;ledger:tuple;native:tuple;homes:tuple;checkpoint_banks:tuple
@dataclass(frozen=True)
class Context:
    # Facts from a separately trusted/qualified persisted anchor provider.
    # NO full old HOME arrays. Actual native cert / writer exclusion missing.
    owner:str;head:int;currents:tuple;floors:tuple;epochs:tuple;protected:tuple
    checkpoint_banks:tuple
@dataclass(frozen=True)
class Policy:
    owner:str;device:str;native_provider:bool;device_exclusive:bool;vfs_reserved:bool;locks:bool;fault_unit:int=4096;lease:str='lease-test'

def policy(p,m):return p.owner==m.owner and p.native_provider and p.device_exclusive and p.vfs_reserved and p.locks and p.fault_unit==P

def refs(head,currents,floors):
    # Current authorities of COLD cohorts are protected independently of any
    # root retirement. No skipping/rebinding a live pin by arithmetic alone.
    return tuple(sorted(set(currents)|set(range(min(floors),head+1))))
def at(m,g):return m.ledger[g%len(m.ledger)],m.native[g%len(m.native)]
def hashes(m,g):return tuple(sha(a) for a in at(m,g))
def make_pair(m,g,c,prev,oldhash,token,ordinal,count,rid):
    hd=sha(home(m.owner,c,g));d=sha(f'{m.owner}/{g}/{c}/{prev}/{oldhash}/{hd}/{token}/{ordinal}/{count}'.encode())
    a=enc(dict(kind='ledger',owner=m.owner,g=g,c=c,idx=g%len(m.ledger),prev=prev,old=oldhash,home=hd,decision=d))
    n=enc(dict(kind='native-evidence-ABSTRACT',owner=m.owner,g=g,c=c,idx=g%len(m.native),prev=prev,old=oldhash,home=hd,decision=d,ledger=sha(a),batch=token,ordinal=ordinal,count=count,rid=rid))
    return a,n

def create_context(m,head,currents,floors,epochs):
    z=refs(head,currents,floors)
    req(len({g%len(m.ledger) for g in z})==len(z) and len({g%len(m.native) for g in z})==len(z),'retained allocation alias')
    return Context(m.owner,head,tuple(currents),tuple(floors),tuple(epochs),tuple((g,*hashes(m,g)) for g in z),m.checkpoint_banks)
def validate_anchor(ctx,m,p):
    req(policy(p,m) and ctx.owner==m.owner and ctx.epochs[0]==ctx.epochs[1] and ctx.checkpoint_banks==m.checkpoint_banks,'missing provider/ownership/stable root bank')
    req(len(m.checkpoint_banks)==2 and all(len(b)==2 for b in m.checkpoint_banks),'checkpoint emergency reserve')
    expected=refs(ctx.head,ctx.currents,ctx.floors)
    req(tuple(g for g,l,n in ctx.protected)==expected and len({g%len(m.ledger) for g in expected})==len(expected) and len({g%len(m.native) for g in expected})==len(expected),'protected set/alias')
    for g,l,n in ctx.protected:
        z=at(m,g);req(tuple(map(sha,z))==(l,n),'protected evidence corrupted')
        a,b=map(dec,z);req(a['kind']=='ledger' and b['kind']=='native-evidence-ABSTRACT' and a['owner']==b['owner']==m.owner and a['g']==b['g']==g and b['ledger']==l,'protected wire identity')
    for c,g in enumerate(ctx.currents):
        a=dec(at(m,g)[0]);req(a['c']==c and a['home']==sha(home(m.owner,c,g)),'current authority/correct cohort')
    return expected

def capacity(ctx,m,k):
    z=list(refs(ctx.head,ctx.currents,ctx.floors));free=0
    for g in range(ctx.head+1,min(MAX,ctx.head+k)+1):
        if g%len(m.ledger) in {x%len(m.ledger) for x in z} or g%len(m.native) in {x%len(m.native) for x in z}:break
        z.append(g);free+=1
    return free
@dataclass(frozen=True)
class Recovery:
    status:str;prefix:tuple=();correct:object=None

def prefix_count(gens,head):
    # Complete native evidence beyond a gap is never a certified decision.
    return len(gens) if all(g==head+1+i for i,g in enumerate(gens)) else None
def recover(ctx,m,p):
    # No volatile batch plan supplied. Decode available synthetic terminal
    # prefix and verify all current/retained authority from anchor provider.
    # Actual native gap/tail reader and anchor provider are unimplemented.
    try:
        z=validate_anchor(ctx,m,p);lf=[];nf=[]
        for seq,kind,found in ((m.ledger,'ledger',lf),(m.native,'native-evidence-ABSTRACT',nf)):
            for i,raw in enumerate(seq):
                d=valid(raw)
                if d is None:continue
                req(d['kind']==kind and d['owner']==m.owner and d['idx']==i and 0<=d['g']<=MAX and d['g']%len(seq)==i,'foreign/generation slot')
                if d['g']>ctx.head:found.append((d['g'],d,raw))
        nf.sort();lf.sort();prefix=[];correct=m;cohorts=set();token=None;count=None
        # A complete later terminal without the contiguous predecessor is
        # not a qualified decision: retain everything and stop. No truncate.
        if prefix_count([g for g,d,raw in nf],ctx.head) is None:return Recovery('BLOCKED_GAP')
        for i,(g,d,raw) in enumerate(nf):
            c=d['c'];req(0<=c<len(ctx.currents) and c not in cohorts,'overlapping cohort in native batch');cohorts.add(c)
            if i==0:token=d['batch'];count=d['count'];req(1<=count<=16 and capacity(ctx,m,count)==count,'reserved batch capacity')
            req(d['batch']==token and d['count']==count and d['ordinal']==i and i<count,'batch gap/identity')
            prev=ctx.currents[c];old=sha(at(m,prev)[0]);a,n=make_pair(m,g,c,prev,old,token,i,count,d['rid'])
            req(raw==n,'qualified decision binding');actual_l=m.ledger[g%len(m.ledger)];actual_h=m.homes[c]
            v=valid(actual_l)
            if v and v['g']>ctx.head:req(actual_l==a,'wrong new authority')
            elif v:req(v['g'] not in z,'overwrote live authority')
            req(family(actual_h,home(m.owner,c,prev),home(m.owner,c,g)),'unqualified home family')
            # Exact postimage is a stand-in for #99 independent recovery.
            correct=replace(correct,ledger=overwrite(correct.ledger,g%len(m.ledger),a),homes=overwrite(correct.homes,c,home(m.owner,c,g)))
            prefix.append((g,c,d['rid']))
        req(all(g in {j for j,c,rid in prefix} for g,d,raw in lf),'authority ahead of native decision')
        for c,prev in enumerate(ctx.currents):
            if c not in cohorts:req(m.homes[c]==home(m.owner,c,prev),'unqualified home mutation')
        if not prefix:return Recovery('OLD',(),m)
        return Recovery('NEW' if correct==m else 'REPAIR',tuple(prefix),correct)
    except (ValueError,TypeError,KeyError,IndexError,struct.error,UnicodeError,OverflowError):return Recovery('REFUSE')
@dataclass(frozen=True)
class Batch:
    anchor:Context;snapshot:Media;queue:tuple;finished:frozenset;limit:int;members:tuple;now:int;attempt:int;lease:str;device:str;token:str;ledgers:tuple;natives:tuple

class Ticket:
    def __init__(self,lease,number):self.lease=lease;self.number=number;self.used=False
    def spend(self,lease):
        req(not self.used and self.lease==lease,'reused or foreign attempt ticket');self.used=True;return self.number
class AttemptIssuer:
    # One issuer per exclusive coordinator lease. Lease identity must be
    # independently unique across coordinator restart; no completed old
    # receipts are replayed into a new lease. This is a model prerequisite.
    def __init__(self,lease):self.lease=lease;self.n=0
    def issue(self):
        req(self.n<MAX,'attempt counter overflow');self.n+=1;return Ticket(self.lease,self.n)
def reserve(ctx,m,p,queue,now,finished,attempt,limit=16):
    req(isinstance(attempt,Ticket),'coordinator ticket required');serial=attempt.spend(p.lease)
    # Require the anchored medium be fully reconciled, no pending decision
    # or mixed checkpoint. Exclusion/lock certificates model prerequisites.
    v=recover(ctx,m,p)
    if v.status!='OLD':return None
    n=capacity(ctx,m,min(limit,16));picked=ready_prefix(queue,now,finished,n)
    if not picked:return None
    req(all(0<=q.cohort<len(ctx.currents) and q.cohort in q.writes for q in picked),'cohort whole-write lock')
    token=sha(repr((m.owner,p.device,p.lease,ctx.head,now,serial,[(q.rid,q.sequence,q.cohort) for q in picked])).encode())
    a=[];b=[]
    for i,q in enumerate(picked):
        g=ctx.head+1+i;prev=ctx.currents[q.cohort];l,n=make_pair(m,g,q.cohort,prev,sha(at(m,prev)[0]),token,i,len(picked),q.rid);a.append(l);b.append(n)
    return Batch(ctx,m,tuple(queue),frozenset(finished),limit,picked,now,serial,p.lease,p.device,token,tuple(a),tuple(b))
def validate_batch(b,p):
    m=b.snapshot;c=b.anchor
    req(policy(p,m) and p.device==b.device and p.lease==b.lease and recover(c,m,p).status=='OLD','anchor/lease')
    n=capacity(c,m,min(b.limit,16));req(b.members and b.members==ready_prefix(b.queue,b.now,b.finished,n),'frozen ready prefix')
    expected=sha(repr((m.owner,p.device,p.lease,c.head,b.now,b.attempt,[(q.rid,q.sequence,q.cohort) for q in b.members])).encode())
    req(expected==b.token and len(b.ledgers)==len(b.natives)==len(b.members),'batch identity/capacity')
    for i,q in enumerate(b.members):
        req(q.cohort in q.writes and 0<=q.cohort<len(c.currents),'whole cohort lock')
        g=c.head+1+i;prev=c.currents[q.cohort]
        req((b.ledgers[i],b.natives[i])==make_pair(m,g,q.cohort,prev,sha(at(m,prev)[0]),b.token,i,len(b.members),q.rid),'reserved successor bytes')
    return True
def native_publish(b,m,p,masks):
    req(validate_batch(b,p) and m==b.snapshot and policy(p,m) and p.device==b.device and p.lease==b.lease and len(masks)==len(b.members),'lost snapshot/exclusion/reservation')
    req(capacity(b.anchor,m,len(b.members))==len(b.members),'capacity changed')
    for i,ma in enumerate(masks):
        g=b.anchor.head+1+i;j=g%len(m.native);m=replace(m,native=overwrite(m.native,j,cut(m.native[j],b.natives[i],ma)))
    return m
@dataclass(frozen=True)
class Op:
    oid:str;member:str;batch:str;phase:int;device:str;submit:int;complete:int;ok:bool
@dataclass(frozen=True)
class Fence:
    batch:str;phase:int;device:str;issue:int;covered:frozenset;ok:bool;unknown_error:bool=False

def receipts(b,p,phase,failed=(),fence_ok=True,unknown_error=False):
    kinds=('terminal',) if phase==1 else ('home','authority')
    ops=tuple(Op(f'{b.token}/{phase}/{q.rid}/{k}',q.rid,b.token,phase,p.device,2*i,2*i+1,(q.rid,k) not in failed) for i,(q,k) in enumerate((q,k) for q in b.members for k in kinds))
    f=Fence(b.token,phase,p.device,2*len(ops)+1,frozenset(x.oid for x in ops),fence_ok,unknown_error)
    return ops,f

def member_receipt(b,p,q,phase,ops,f):
    kinds=('terminal',) if phase==1 else ('home','authority')
    allowed={f'{b.token}/{phase}/{z.rid}/{k}' for z in b.members for k in kinds}
    if not f.covered<=allowed:return False
    if not(p.device==b.device and p.lease==b.lease and f.batch==b.token and f.phase==phase and f.device==p.device and f.ok and not f.unknown_error):return False
    for k in kinds:
        oid=f'{b.token}/{phase}/{q.rid}/{k}';a=[x for x in ops if x.oid==oid]
        if len(a)!=1:return False
        x=a[0]
        if not(x.batch==b.token and x.phase==phase and x.device==p.device and x.member==q.rid and x.ok and x.submit<=x.complete<f.issue and oid in f.covered):return False
    return True

def phase1_ok(b,m,p,ops,f):
    try:validate_batch(b,p)
    except (ValueError,TypeError,KeyError,IndexError):return False
    v=recover(b.anchor,m,p)
    return len(v.prefix)==len(b.members) and tuple(rid for g,c,rid in v.prefix)==tuple(q.rid for q in b.members) and all(member_receipt(b,p,q,1,ops,f) for q in b.members)
def home_publish(b,m,p,hm,lm,ops,f):
    req(phase1_ok(b,m,p,ops,f) and len(hm)==len(lm)==len(b.members) and m.ledger==b.snapshot.ledger and m.homes==b.snapshot.homes,'HOME before complete verified batch tail')
    for i,q in enumerate(b.members):
        g=b.anchor.head+1+i;j=g%len(m.ledger);c=q.cohort
        m=replace(m,ledger=overwrite(m.ledger,j,cut(m.ledger[j],b.ledgers[i],lm[i])),homes=overwrite(m.homes,c,cut(m.homes[c],home(m.owner,c,g),hm[i])))
    return m

def phase2_eligible(b,p,q,ops,f,member_errors=(),data_errors=()):
    return q.rid not in member_errors and q.rid not in data_errors and q.data_ok and member_receipt(b,p,q,2,ops,f)

def ack_set(b,m,p,ops1,f1,ops2,f2,member_errors=(),data_errors=()):
    v=recover(b.anchor,m,p)
    if not phase1_ok(b,m,p,ops1,f1) or v.status not in ('NEW','REPAIR'):return frozenset()
    return frozenset(q.rid for i,q in enumerate(b.members) if phase2_eligible(b,p,q,ops2,f2,member_errors,data_errors) and m.ledger[(b.anchor.head+1+i)%len(m.ledger)]==b.ledgers[i] and m.homes[q.cohort]==home(m.owner,q.cohort,b.anchor.head+1+i))

def deliver_once(eligible,delivered):
    # Live completion only. Restart repair never calls this to synthesize ACK.
    newly=eligible-delivered;return newly,delivered|newly

def advance(ctx,m,p,reconciled_cert):
    # Actual certificate would have to prove complete native reconciliation;
    # never manufacture old ACKs or discard orphaned evidence.
    v=recover(ctx,m,p)
    if not reconciled_cert or v.status not in ('OLD','NEW'):return None
    curr=list(ctx.currents);h=ctx.head
    for g,c,rid in v.prefix:curr[c]=g;h=g
    return create_context(m,h,curr,ctx.floors,ctx.epochs)
def checkpoint(ctx,m,p,root_a,root_b,deps_checked,exclusive_cert):
    # Abstract independent native root retirement provider. No genuine roots
    # created here. Both complete certified roots and dependencies required.
    if recover(ctx,m,p).status!='OLD' or not(root_a and root_b and deps_checked and exclusive_cert):return None
    e=ctx.epochs[0]+1
    if e>MAX:return None
    return create_context(m,ctx.head,ctx.currents,(ctx.head,ctx.head),(e,e))
def genesis(owner,cohorts,s,n):
    req(1<=cohorts<min(s,n),'initial pinned current authorities')
    m=Media(owner,(ZERO,)*s,(ZERO,)*n,tuple(home(owner,c,c) for c in range(cohorts)),((ZERO,ZERO),(ZERO,ZERO)))
    for c in range(cohorts):
        a,b=make_pair(m,c,c,c,'0'*64,'genesis',c,cohorts,f'initial{c}');m=replace(m,ledger=overwrite(m.ledger,c,a),native=overwrite(m.native,c,b))
    ctx=create_context(m,cohorts-1,tuple(range(cohorts)),(cohorts-1,)*2,(0,0));return m,ctx
