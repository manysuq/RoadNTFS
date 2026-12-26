#!/usr/bin/env python3
"""Read-only external review of completed actual kernel M4 fence/coalescing fixtures."""
from pathlib import Path
import argparse
import re
from kernel_m2_review import B,load,tail,digest_outside_log
from kernel_m3_review import source_mapping,marker_desc,native_ok,readtext
def review(m2,m4):
    source,base,home=source_mapping(m2)
    same=lambda raw,w:digest_outside_log(raw,base)==digest_outside_log(w,base)
    raw=load(m4,"fence-cut")
    assert same(raw,source) and tail(raw,base)==(3,1)
    expected=bytearray(source)
    expected[home+B-7:home+2*B+10]=b"\xa1"*(B+17)
    a=marker_desc(raw,base,2,[home,home+B,home+2*B],expected,B-7,B+17)
    expected[home+B+3:home+B+22]=b"\xb2"*19
    assert a==marker_desc(raw,base,3,[home+B],expected,B+3,19)
    log=readtext(m4,"fence-cut","fence-cut.log")
    ack=[m.start() for m in re.finditer("PASS: durable async redo write ACK",log)]
    assert len(ack)==2
    assert ack[1]<log.index("PASS: already durable ACK fsync fence")<log.index("PASS: already durable ACK syncfs fence")<log.index("REDO_M3_POWER_CUT_READY")
    rec=load(m4,"recovered-fence");assert same(rec,expected) and tail(rec,base)[1]==3
    native_ok(m4,"recovered-fence","recover-success.log")
    print("M4 two actual durable pwrite+fsync+syncfs before home: complete persistent postimages, unchanged raw home, exact recovery/native")
    raw=load(m4,"worker-fail");expected=bytearray(source);expected[home:home+3*B]=b"\xc3"*(3*B)
    marker_desc(raw,base,2,[home,home+B,home+2*B],expected,0,3*B)
    assert tail(raw,base)==(3,1)
    sec=int(re.search(r'sector = "(\d+)"',readtext(m4,"worker-fail","fault.conf")).group(1));assert sec*512==home
    log=readtext(m4,"worker-fail","worker-fail.log")
    io=re.search(fr"I/O error, dev vda, sector {sec} op 0x1:\(WRITE\)",log)
    assert io and log.index("PASS: durable async redo write ACK")<io.start() and "redo checkpoint failed (-5)" in log
    labels=re.sub(r"\[\s*\d+\.\d+\]\[\s*[CT]\d+\] (?:rustntfs: redo checkpoint failed|Buffer I/O error).*?\n","",log)
    for part in ["worker failure surfaced by fsync","syncfs reports checkpoint failure","postfailure read refused","postfailure write refused"]:
        assert "PASS: "+part in labels,part
    prior=bytearray(raw)
    for i in range(3):
        at=home+i*B;assert raw[at:at+B] in (source[at:at+B],expected[at:at+B]);prior[at:at+B]=source[at:at+B]
    assert same(prior,source)
    rec=load(m4,"recovered-worker");assert same(rec,expected) and tail(rec,base)[1]==2
    native_ok(m4,"recovered-worker","recover-worker.log")
    print("M4 optimized fence still surfaces actual post-ACK worker EIO at exact sector; complete recoverable new data")
    expected=bytearray(source)
    for i in range(24):
        off=home+B-13+(i%4)*19;expected[off:off+B+27]=bytes([0x40+i])*(B+27)
    for i in range(16):expected[home:home+128*1024]=bytes([0x80+i])*(128*1024)
    raw=load(m4,"clean");assert same(raw,expected) and tail(raw,base)[1]==41
    log=readtext(m4,"clean","clean.log")
    assert log.count("PASS: durable async redo write ACK")==24
    assert log.count("PASS: full repeated 128KiB ACK")==16 and log.count("PASS: repeated durable fences")==16
    skipped=int(re.search(r"REDO_COALESCED_RECORDS=(\d+)",log).group(1))
    # Information-level kernel printk is not echoed to this guest console
    # at its current log level. The verified guest reader obtains it via
    # /dev/kmsg and prints REDO_COALESCED_RECORDS; check that exact witness.
    assert 0<skipped<40 and "PASS: read worker diagnostics" in log
    for part in ["actual whole superseded home records skipped","shared checkpoint/fence mismatch refused","standalone coalesce refused","standalone fence refused","clean async unmount drains worker","sync redo sees async clean image"]:
        assert "PASS: "+part in log
    native_ok(m4,"clean","clean.log")
    print(f"M4 40 actual writes, exactly final raw image and retirement=41; diagnostic verified {skipped} wholly superseded records skipped")
    print("3/3 M4 actual-kernel evidence groups PASS; reviewer did not mount or mutate anything")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("m2",type=Path);p.add_argument("m4",type=Path);a=p.parse_args()
    if not a.m2.name.startswith("redo-m2-suite-") or not a.m4.name.startswith("redo-m4-suite-"):p.error("expected same-checkout disposable fixtures")
    review(a.m2,a.m4)
