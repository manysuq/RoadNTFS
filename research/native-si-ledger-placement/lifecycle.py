#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Conditional abstract root-certificate/slot-rotation model; NOT native LFS."""
from dataclasses import dataclass
import hashlib,struct
P=4096;B=512;ZERO=bytes(P)
sha=lambda b:hashlib.sha256(b).digest()
def req(x,m):
    if not x:raise ValueError(m)
def u(a,o,f):return struct.unpack_from('<'+f,a,o)[0]
def blob(tag,binding,g):
    # Synthetic stand-in for an independently qualified native raw home/root/tail,
    # never used as an actual NTFS structure. Change multiple distinct sectors.
    q=bytearray(P)
    for i in range(8):
        if i in (0,1,7):q[i*B:i*B+32]=sha(tag+binding+struct.pack('<QI',g,i))
        else:q[i*B:i*B+32]=sha(tag+binding+struct.pack('<I',i))
    return bytes(q)
def roots(binding,g):return (blob(b'ROOT-A',binding,g),blob(b'ROOT-B',binding,g))
def anchor(binding,g):return b''.join(roots(binding,g))
def slot(binding,g,parent,home,anchor):
    # Dedicated 4K fault-domain unit; 512B opaque authority body for this
    # retirement model. Actual authority semantics separately proved in #99.
    a=bytearray(P)
    struct.pack_into('<8sIIQ',a,0,b'RNTLS001',1,g%2,g)
    a[24:56]=binding;a[56:88]=sha(parent);a[88:120]=sha(home);a[120:152]=sha(anchor)
    payload=blob(b'OPAQUE-AUTHORITY',binding,g)[:B]
    a[B:2*B]=payload;a[-32:]=sha(a[:-32])
    return bytes(a)
def decode(a,binding):
    req(len(a)==P and a[:8]==b'RNTLS001' and u(a,8,'I')==1 and u(a,12,'I')==u(a,16,'Q')%2 and a[24:56]==binding and a[-32:]==sha(a[:-32]),'slot header/authentication')
    req(a[152:B]==bytes(B-152) and a[2*B:-32]==bytes(P-2*B-32),'slot reserved bytes')
    return u(a,16,'Q')
def valid(a,binding):
    try:return decode(a,binding)
    except (ValueError,struct.error):return None
def cut(old,new,mask):
    return b''.join((new if mask&(1<<i) else old)[i*B:(i+1)*B] for i in range(8))
def family(candidate,old,new):
    return len(candidate)==P and all(candidate[i:i+B] in (old[i:i+B],new[i:i+B]) for i in range(0,P,B))
@dataclass(frozen=True)
class Plan:
    binding:bytes
    g:int
    prior:bytes
    active:bytes
    home0:bytes
    home1:bytes
    tail0:bytes
    tail1:bytes
    ra0:bytes
    rb0:bytes
    ra1:bytes
    rb1:bytes
    nextslot:bytes
def build(binding,g,prior,active):
    # This builder is a synthetic oracle for exact planned bytes, not a
    # native restart-area writer or claim that such roots can be produced.
    home0=blob(b'HOME',binding,g);home1=blob(b'HOME',binding,g+1)
    tail0=blob(b'TAIL',binding,g);tail1=blob(b'TAIL',binding,g+1)
    ra0,rb0=roots(binding,g);ra1,rb1=roots(binding,g+1)
    req(active==slot(binding,g,prior,home0,ra0+rb0),'initial active authority')
    return Plan(binding,g,prior,active,home0,home1,tail0,tail1,ra0,rb0,ra1,rb1,slot(binding,g+1,active,home1,ra1+rb1))
@dataclass(frozen=True)
class Medium:
    a:bytes;b:bytes;home:bytes;tail:bytes;r0:bytes;r1:bytes
# Result is a read-only diagnosis; no VFS mount, no native replay.
def classify(plan,m,root_provider):
    g=plan.g;active=(m.a,m.b)[g%2];other=(m.a,m.b)[1-g%2]
    try:
        req(active==plan.active and decode(active,plan.binding)==g,'current authority must survive')
        req(sha(plan.home0)==active[88:120] and sha(plan.ra0+plan.rb0)==active[120:152],'prior anchor binding')
        req(family(m.tail,plan.tail0,plan.tail1),'foreign tail')
        if m.tail!=plan.tail1:
            req(m.home==plan.home0 and sha(other)==active[56:88] and m.r0==plan.ra0 and m.r1==plan.rb0,'predecision change')
            return 'OLD'
        # Terminal independently considered reached, then #99 old->new home
        # proof is abstracted by this exact sector-family check. No real NTFS.
        req(family(m.home,plan.home0,plan.home1),'foreign home')
        # Inactive storage is a replaceable destination ONLY after a
        # qualified native decision and surviving active authority. Do not
        # reconstruct a lost stale full slot from a test oracle. A torn/invalid
        # slot can be replaced, but a checksum-valid foreign/stale mismatch
        # refuses. The independent #99 cohort postimage remains prerequisite.
        if sha(other)!=active[56:88] and other!=plan.nextslot:
            req(len(other)==P and other[-32:]!=sha(other[:-32]),'unplanned checksum-valid inactive slot')
        req(family(m.r0,plan.ra0,plan.ra1) and family(m.r1,plan.rb0,plan.rb1),'foreign root bytes')
        if m.r0==plan.ra0 and m.r1==plan.rb0:
            return 'CHECKPOINT_PENDING' if m.home==plan.home1 and other==plan.nextslot else 'REPAIR'
        req(m.home==plan.home1 and other==plan.nextslot and decode(other,plan.binding)==g+1,'checkpoint before exact durable successor')
        # Root A published and fenced before B can advance. The model requires
        # one whole root always and retains old authority throughout.
        req(m.r1==plan.rb0 or m.r0==plan.ra1,'root ordering')
        req(m.r0 in (plan.ra0,plan.ra1) or m.r1 in (plan.rb0,plan.rb1),'no complete root')
        if m.r0!=plan.ra1 or m.r1!=plan.rb1:return 'CHECKPOINT_PENDING'
        # Provider is a separate required proof of actual complete native
        # checkpoint/reachability/retirement and durable ordering. Here only an
        # abstract exact synthetic digest is used; cannot be satisfied by
        # reading two parsable native headers alone.
        req(root_provider==certificate(plan),'no independent qualified retirement certificate')
        return 'REUSE_READY'
    except (ValueError,struct.error):return 'REFUSE'
def certificate(plan):
    return sha(b'ABSTRACT-NOT-NATIVE-ROOT-CERT\0'+plan.binding+struct.pack('<Q',plan.g+1)+sha(plan.ra1)+sha(plan.rb1)+sha(plan.nextslot)+sha(plan.home1)+sha(plan.tail1))
def medium(pl,home,tail,other,r0,r1):
    slots=(pl.active,other) if pl.g%2==0 else (other,pl.active)
    return Medium(*slots,home,tail,r0,r1)
def ack(pl,m,receipts):
    # Durability receipt is independent of observed current byte equality.
    # Checkpoint retirement need not be on this operation's ACK critical path.
    s=classify(pl,m,None)
    exact=(m.a,m.b)[1-pl.g%2]==pl.nextslot and m.home==pl.home1 and m.tail==pl.tail1
    # Reuse-ready full roots may receive an ACK only if independent cert supplied
    # at call point. In this bounded receipt test before checkpoint, pending is OK.
    return exact and s=='CHECKPOINT_PENDING' and receipts==63
def ready_for_next(pl,m,cert):
    # Recompute after restart; no volatile retired flag/clear of active authority.
    return classify(pl,m,cert)=='REUSE_READY'
