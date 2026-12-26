#!/usr/bin/env python3
"""Read-only external review of completed actual kernel M5 batched payload evidence."""
from pathlib import Path
import argparse
import re
from kernel_m2_review import B,load,tail,verified,digest_outside_log
from kernel_m3_review import source_mapping,marker_desc,native_ok,readtext
def review(m2,m5):
    source,base,home=source_mapping(m2)
    same=lambda raw,w:digest_outside_log(raw,base)==digest_outside_log(w,base)
    # Independent reference known source logical pattern over the entire 128KiB
    # contiguous target, not trusting addresses from the logged descriptor.
    original=bytearray((i*37+(i>>9)+13)%251 for i in range(32*B))
    original[13:13+2*B]=bytes((i*19+73)%251 for i in range(2*B))
    assert source[home:home+32*B]==original
    raw=load(m5,"max-cut");assert same(raw,source) and tail(raw,base)==(3,1)
    expected=bytearray(source);expected[home:home+32*B]=b"\xd5"*(32*B)
    marker_desc(raw,base,2,[home+i*B for i in range(32)],expected,0,32*B)
    log=readtext(m5,"max-cut","max-cut.log")
    assert log.index("PASS: maximum 32 data blocks + descriptor durable ACK")<log.index("PASS: durable ACK fences")<log.index("PASS: overlay read after maximum batch")<log.index("REDO_M3_POWER_CUT_READY")
    rec=load(m5,"recovered-max");assert same(rec,expected) and tail(rec,base)[1]==2
    native_ok(m5,"recovered-max","recover-max.log")
    print("M5 actual maximum batched payload ACK + fences: all 32 durable postimages and descriptor, raw home untouched before cut, exact native recovery")
    raw=load(m5,"payload-fail");assert same(raw,source) and tail(raw,base)==(3,1)
    desc=base+(2+34)*B
    # Sequence-2 marker must not be published on any payload completion error.
    import struct
    marker=raw[desc+33*B:desc+34*B]
    assert not (verified(marker,b"RNTFRC02") and struct.unpack_from("<Q",marker,64)[0]==2)
    sec=int(re.search(r'sector = "(\d+)"',readtext(m5,"payload-fail","fault.conf")).group(1));assert sec*512==desc
    log=readtext(m5,"payload-fail","payload-fail.log")
    assert re.search(fr"I/O error, dev vda, sector {sec} op 0x1:\(WRITE\).*phys_seg 33\b",log)
    labels=re.sub(r"\[\s*\d+\.\d+\]\[\s*[CT]\d+\] Buffer I/O error.*?\n","",log)
    for part in ["actual merged descriptor/payload error before marker","fsync error latch","read refused after failed batch"]:
        assert "PASS: "+part in labels,part
    assert "REDO_M3_POWER_CUT_READY" in labels
    rec=load(m5,"recovered-old");assert same(rec,source) and tail(rec,base)[1]==1
    # M2 guest old recovery lacks M3 EOF label, but verifies all logical bytes and native RO.
    log=readtext(m5,"recovered-old","recover-old.log")
    assert "PASS: independent NTFS3 reopen" in log and "REDO_M2_GUEST=PASS" in log
    print("M5 real merged WRITE EIO at exact descriptor sector, phys_seg 33: no marker/no home mutation, no new ACK, exact old native recovery")
    print("2/2 M5 actual-kernel evidence groups PASS; reviewer did not mount or mutate anything")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("m2",type=Path);p.add_argument("m5",type=Path);a=p.parse_args()
    if not a.m2.name.startswith("redo-m2-suite-") or not a.m5.name.startswith("redo-m5-suite-"):p.error("expected same-checkout disposable fixtures")
    review(a.m2,a.m5)
