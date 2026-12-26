#!/usr/bin/env python3
"""Read-only independent evidence for test-only delayed actual kernel full-ring liveness; not a benchmark."""
import argparse
from pathlib import Path
import re
from kernel_m2_review import B,L,verified,tail,digest_outside_log
from kernel_m3_review import readtext
from kernel_m6_group_review import image,locate,materialize
from kernel_m7_review import history,native,verify_pending
def review(seed_dir,root):
    seed=image(seed_dir,"seed-32");homes=locate(seed)
    same=lambda raw,w,b:digest_outside_log(raw,b)==digest_outside_log(w,b)
    clean=image(root,"pressure")
    loc=[i for i in range(0,len(clean)-B+1,B) if clean[i:i+8]==b"RNTFSR02" and verified(clean[i:i+B],b"RNTFSR02")]
    assert len(loc)==2 and loc[1]-loc[0]==B;base=loc[0];assert not any(seed[base:base+L])
    hist,_=history(80)
    assert same(clean,materialize(seed,homes,hist[-1]),base) and tail(clean,base)[1]==80
    text=native(root,"pressure","pressure.log")
    waits=int(re.search(r"^OVERLAP_WAITS=(\d+)\s*$",text,re.M).group(1))
    assert waits>0 and "M7_TEST_ONLY_PREFIX_CAPTURED" in text and "PASS: actual bounded ring wait/wakeup under ordinary write pressure" in text
    print(f"Test-only delayed worker: actual ring pressure {waits} recorded waits, 80 ACKs exact full raw/native drain")
    raw=image(root,"pressure-fail");hist,ops=history(8);assert tail(raw,base)==(2,0)
    verify_pending(seed,homes,raw,base,8,0,hist,ops)
    log=readtext(root,"pressure-fail","pressure-fail.log")
    acks=[int(n) for n in re.findall(r"^M7_ACK=(\d+)\s*$",log,re.M)];assert acks==list(range(1,9))
    sec=int(re.search(r'sector = "(\d+)"',readtext(root,"pressure-fail","fault.conf")).group(1));assert sec*512==homes[0]
    io=re.search(fr"I/O error, dev vda, sector {sec} op 0x1:\(WRITE\)",log)
    assert io and log.index("M7_ACK=8")<io.start() and "redo checkpoint failed (-5)" in log
    labels=re.sub(r"\[\s*\d+\.\d+\]\[\s*[CT]\d+\] (?:rustntfs: redo checkpoint failed|Buffer I/O error).*?\n","",log)
    for part in ["full-ring waiting caller wakes with worker EIO","actual full-ring waiter entered","all durability fences latched","read latch"]:
        assert "PASS: "+part in labels,part
    assert "M7_TEST_ONLY_PREFIX_CAPTURED" in labels
    rec=image(root,"pressure-recovery")
    assert same(rec,materialize(seed,homes,hist[-1]),base) and tail(rec,base)[1]==8
    native(root,"pressure-recovery","recover.log")
    print("Test-only full ring: 8 exact persistent ACKs and old tail; ninth demonstrably waited then returned worker EIO, no ninth marker or data; exact recovery/native")
    print("2/2 pressure correctness groups PASS. No performance inference, artificially delayed worker binary.")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("seed",type=Path);p.add_argument("suite",type=Path);a=p.parse_args()
    if not a.seed.name.startswith("redo-bench-suite-") or not a.suite.name.startswith("redo-overlap-suite-"): p.error("expected exact disposable private fixture directories")
    review(a.seed,a.suite)
