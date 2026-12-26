#!/usr/bin/env python3
"""Read-only independent evidence review of actual concurrent immutable-checkpoint kernel M7 fixtures."""
import argparse
from pathlib import Path
import re
from kernel_m2_review import B,L,verified,tail,digest_outside_log
from kernel_m3_review import marker_desc,readtext
from kernel_m6_group_review import image,locate,OLD,materialize
N=32*B
def history(n,coalesce=False):
    """Apply each logical byte-range write independently; no access to logged plan."""
    data=bytearray(OLD);out=[bytes(data)];ops={}
    for i in range(1,n+1):
        if (i-1)%8<4:
            off,length=((((i-1)%4)*(N//4)),N//4) if coalesce else (0,N)
        else:
            off,length=(i%32)*B,B
        patch=bytes((i*53+j*19+(j>>8)*7)%251+1 for j in range(length))
        data[off:off+length]=patch;out.append(bytes(data));ops[i]=(off,length)
    return out,ops
def native(root,member,name):
    text=readtext(root,member,name)
    assert "PASS: independent native RO after redo drain" in text and "REDO_OVERLAP_GUEST=PASS" in text
    assert "PASS: complete exact logical overlay/native payload" in text and "PASS: EOF exact" in text
    return text
def verify_pending(seed,homes,raw,base,n,retired,hist,ops):
    assert 0<=retired<n<=80 and n-retired<=8
    for seq in range(retired+1,n+1):
        off,length=ops[seq]
        want=materialize(seed,homes,hist[seq]);part=homes[off//B:(off+length)//B]
        marker_desc(raw,base,seq,part,want,off,length)
    # Stronger retirement witness: once tail is durable, every raw home
    # block is at least the version from that retired state, or an exact
    # whole-block value of a later acknowledged prefix. No arbitrary older
    # version before the retired transaction may reappear.
    normalized=bytearray(raw)
    for i,physical in enumerate(homes):
        part=raw[physical:physical+B]
        allowed={version[i*B:(i+1)*B] for version in hist[retired:n+1]}
        assert part in allowed,(i,retired,n,"home older than retired/no known whole version")
        normalized[physical:physical+B]=seed[physical:physical+B]
    assert digest_outside_log(normalized,base)==digest_outside_log(seed,base)
def review(seed_dir,root):
    seed=image(seed_dir,"seed-32");homes=locate(seed)
    same=lambda raw,w,b:digest_outside_log(raw,b)==digest_outside_log(w,b)
    clean=image(root,"clean")
    loc=[i for i in range(0,len(clean)-B+1,B) if clean[i:i+8]==b"RNTFSR02" and verified(clean[i:i+B],b"RNTFSR02")]
    assert len(loc)==2 and loc[1]-loc[0]==B;base=loc[0];assert not any(seed[base:base+L])
    for kind in ("clean","coalesce"):
        raw=image(root,kind);hist,_=history(80,kind=="coalesce")
        assert same(raw,materialize(seed,homes,hist[-1]),base) and tail(raw,base)[1]==80
        text=native(root,kind,kind+".log")
        assert "M7_80_DURABLE_ACKS_AND_OVERLAY" in text and "PASS: full clean snapshot+suffix drain" in text
        names=("APPENDS","HOME_ACKS","PREFIXES","SUFFIX","WAITS")
        app,ack,pre,suffix,waits=[int(re.search(fr"^OVERLAP_{k}=(\d+)\s*$",text,re.M).group(1)) for k in names]
        assert pre>0 and app>=ack>=0
        if kind=="clean":assert ack>0 and suffix>0
        print(f"M7 clean actual {kind}: 80 ACK exact raw/native, home-phase concurrent ACK {ack}, suffix sum {suffix}, prefixes {pre}, waits {waits}")
    log=readtext(root,"cut","cut.log")
    acks=[int(n) for n in re.findall(r"^M7_ACK=(\d+)\s*$",log,re.M)]
    assert acks==list(range(1,len(acks)+1)) and "M7_ACTUAL_OVERLAP_BEFORE_CUT" in log
    n=len(acks);raw=image(root,"cut");r=tail(raw,base)[1];hist,ops=history(n)
    verify_pending(seed,homes,raw,base,n,r,hist,ops)
    rec=image(root,"cut-recovery");assert same(rec,materialize(seed,homes,hist[-1]),base) and tail(rec,base)[1]==n
    native(root,"cut-recovery","recover.log")
    print(f"M7 concurrent cut: {n} ACK, durable prefix {r}, retained suffix {n-r}; each pending postimage exact, every raw home at least retired version; full native recovery")
    raw=image(root,"worker-fail");hist,ops=history(1);assert tail(raw,base)[1]==0
    verify_pending(seed,homes,raw,base,1,0,hist,ops)
    sec=int(re.search(r'sector = "(\d+)"',readtext(root,"worker-fail","fault.conf")).group(1));assert sec*512==homes[0]
    log=readtext(root,"worker-fail","worker-fail.log");io=re.search(fr"I/O error, dev vda, sector {sec} op 0x1:\(WRITE\)",log)
    assert io and log.index("M7_ACK=1")<io.start() and "redo checkpoint failed (-5)" in log
    labels=re.sub(r"\[\s*\d+\.\d+\]\[\s*[CT]\d+\] (?:rustntfs: redo checkpoint failed|Buffer I/O error).*?\n","",log)
    for part in ["snapshot worker WRITE failure surfaced by fsync after ACK","syncfs error latch","read latch","write latch"]:
        assert "PASS: "+part in labels,part
    rec=image(root,"worker-recovery");assert same(rec,materialize(seed,homes,hist[-1]),base) and tail(rec,base)[1]==1
    native(root,"worker-recovery","recover.log")
    print("M7 actual post-ACK snapshot worker WRITE EIO exact sector, fence/read/write errors, old tail and exact complete new recovery")
    print("3/3 M7 actual-kernel evidence groups PASS; no mount or mutation by reviewer")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("seed",type=Path);p.add_argument("suite",type=Path);a=p.parse_args()
    if not a.seed.name.startswith("redo-bench-suite-") or not a.suite.name.startswith("redo-overlap-suite-"): p.error("expected exact disposable private fixture directories")
    review(a.seed,a.suite)
