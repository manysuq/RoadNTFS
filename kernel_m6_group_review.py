#!/usr/bin/env python3
"""Read-only independent verification of actual adjacent kernel group redo fixtures with 32 physical runs."""
import argparse
import pathlib
import re
import stat
import struct
import hashlib
from kernel_m2_review import B,L,verified,tail,digest_outside_log
from kernel_m3_review import marker_desc,readtext
SIZE=64*1024*1024
def image(root,member):
    p=root/member/"volume.img";s=p.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_size!=SIZE:raise ValueError(f"{member}: not expected private fixture")
    return p.read_bytes()
def pattern(k,a):
    return bytes((i*k+a)%251+1 for i in range(32*B))
OLD=pattern(17,9);FIRST=pattern(29,17);LAST=pattern(37,41)
def locate(seed):
    # The fixture contains one contiguous duplicate of the target data.
    # Exclude it and independently recover the 32 *scattered* logical blocks.
    duplicate=seed.find(OLD)
    assert duplicate>=0 and duplicate%B==0 and seed.find(OLD,duplicate+1)<0
    homes=[]
    for i in range(32):
        block=OLD[i*B:(i+1)*B];offset=0;hits=[]
        while (at:=seed.find(block,offset))>=0:
            if at%B==0 and not duplicate<=at<duplicate+len(OLD):hits.append(at)
            offset=at+1
        assert len(hits)==1,(i,hits);homes.append(hits[0])
    assert len(set(homes))==32 and all(b!=a+B for a,b in zip(homes,homes[1:]))
    return homes
def materialize(seed,homes,want):
    raw=bytearray(seed)
    for i,a in enumerate(homes):raw[a:a+B]=want[i*B:(i+1)*B]
    return raw
def native_ok(root,member,name):
    text=readtext(root,member,name)
    assert "PASS: fresh stock native RO" in text and "GROUP_COMMIT_GUEST=PASS" in text
    assert "PASS: complete exact logical payload" in text and "PASS: EOF exact" in text
    return text
def review(seed_dir,root):
    seed=image(seed_dir,"seed-32")
    homes=locate(seed)
    options=image(root,"options")
    loc=[i for i in range(0,len(options)-B+1,B) if options[i:i+8]==b"RNTFSR02" and verified(options[i:i+B],b"RNTFSR02")]
    assert len(loc)==2 and loc[1]-loc[0]==B;base=loc[0];assert not any(seed[base:base+L])
    same=lambda raw,w:digest_outside_log(raw,base)==digest_outside_log(w,base)
    assert tail(options,base)==(2,0) and same(options,seed)
    log=native_ok(root,"options","options.log")
    for p in ["synchronous redo grouping refused","mutually exclusive redo grouping refused","old batch flags refused in redo mode","same live SB may not switch off grouping","same live SB may not switch group policy","same live SB identical policy allowed"]:
        assert "PASS: "+p in log,p
    print("M6 actual opt-in/mode guard, exact unchanged data and clean native read")
    raw=image(root,"pair-cut");assert tail(raw,base)==(2,0) and same(raw,seed)
    want=materialize(seed,homes,FIRST)
    marker_desc(raw,base,1,homes,want,0,32*B)
    for seq in range(2,9):
        at=base+(2+34*(seq-1)+33)*B
        m=raw[at:at+B]
        assert not verified(m,b"RNTFRC02"),"unexpected additional commit"
    log=readtext(root,"pair-cut","cut.log")
    assert "BOTH_SYNCHRONOUS_PWRITE_SUCCEEDED" in log and "BOTH_REDO_FENCES_AND_OVERLAY_SUCCEEDED" in log
    rec=image(root,"pair-recovered");assert tail(rec,base)[1]==1 and same(rec,want)
    native_ok(root,"pair-recovered","recover-new.log")
    print("M6 actual two adjacent 64KiB callers/fences ACK; one 32-postimage marker on all independent scattered targets; raw home old, native exact new")
    raw=image(root,"pair-fail");assert tail(raw,base)==(2,0) and same(raw,seed)
    m=raw[base+35*B:base+36*B];assert not verified(m,b"RNTFRC02")
    sec=int(re.search(r'sector = "(\d+)"',readtext(root,"pair-fail","fault.conf")).group(1));assert sec*512==base+2*B
    log=readtext(root,"pair-fail","fail.log")
    assert re.search(fr"I/O error, dev vda, sector {sec} op 0x1:\(WRITE\).*phys_seg 33\b",log)
    labels=re.sub(r"\[\s*\d+\.\d+\]\[\s*[CT]\d+\] Buffer I/O error.*?\n","",log)
    assert "PASS: both attempted synchronous writers return EIO" in labels
    assert "PASS: one attempted failed group (not independent fallback)" in labels
    assert "PASS: original write failure latch" in labels
    rec=image(root,"pair-failed-recovered");assert tail(rec,base)[1]==0 and same(rec,seed)
    native_ok(root,"pair-failed-recovered","recover-old.log")
    print("M6 actual group merged 33-segment payload failure: both callers EIO, no marker, old raw exact, native clean recovery")
    controls={"nonadj":(LAST[:len(LAST)//4]+OLD[len(OLD)//4:3*len(OLD)//4]+LAST[3*len(LAST)//4:],4),
              "different":(LAST,4),"solo":(LAST[:len(LAST)//2]+OLD[len(OLD)//2:],2)}
    for kind,(final,commits) in controls.items():
        raw=image(root,kind);assert tail(raw,base)[1]==commits and same(raw,materialize(seed,homes,final))
        log=native_ok(root,kind,kind+".log")
        assert "GROUP_PAIRS=0" in log and "GROUP_COMMITTED=0" in log
        if kind=="solo":assert "ADAPTIVE_DIRECT=2" in log and "GROUP_SOLO=0" in log and "ADAPTIVE_HINT=0" in log
    print("M6 actual nonadjacent, different open FDs, adaptive singleton no groups; exact independent raw final bytes, correct retirement counts")
    print("4/4 M6 actual-kernel grouped evidence groups PASS; reviewer did not mount or mutate anything")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("seed",type=pathlib.Path);p.add_argument("suite",type=pathlib.Path);a=p.parse_args()
    if not a.seed.name.startswith("redo-bench-suite-") or not a.suite.name.startswith("redo-group-suite-"):p.error("expected exact disposable private fixture directories")
    review(a.seed,a.suite)
