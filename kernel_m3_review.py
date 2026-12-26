#!/usr/bin/env python3
"""Independent read-only verification of completed actual kernel M3 disposable QEMU evidence."""
import argparse
from pathlib import Path
import re
import struct
from kernel_m2_review import B,L,load,verified,crc32c,tail,digest_outside_log

def readtext(root,member,name):
    return (root/member/name).read_text()
def marker_desc(raw,base,seq,targets,expected_bytes,logical_off,logical_len):
    slot=(seq-1)%8
    at=base+(2+34*slot)*B
    desc=raw[at:at+B];marker=raw[at+33*B:at+34*B]
    assert verified(desc,b"RNTFRD02") and verified(marker,b"RNTFRC02")
    ds,owner,owner_seq=struct.unpack_from("<QQH",desc,64)
    assert ds==seq and owner>=16 and owner_seq>0
    assert struct.unpack_from("<QQI",desc,88)==(logical_off,logical_len,len(targets))
    assert struct.unpack_from("<QII",marker,64)==(seq,len(targets),struct.unpack_from("<I",desc,B-4)[0])
    assert desc[16:58]==marker[16:58]
    for i,physical in enumerate(targets):
        p,c=struct.unpack_from("<QI",desc,128+16*i)
        assert p==physical and p%B==0
        data=raw[at+(i+1)*B:at+(i+2)*B]
        assert crc32c(data)==c and data==expected_bytes[p:p+B],(seq,i,p)
    return owner,owner_seq
def native_ok(root,member,name):
    log=readtext(root,member,name)
    assert "PASS: independent NTFS3 reopen" in log and "REDO_M3_GUEST=PASS" in log
    assert "PASS: entire ordinary payload correct" in log and "PASS: EOF preserved" in log
def source_mapping(m2):
    # Recover independently observed home from a validated M2 seed+init;
    # there are two duplicate initialized patterns. Only one was patched.
    seed=load(m2,"seed");source=load(m2,"init")
    old=bytes((i*37+(i>>9)+13)%251 for i in range(3*B))
    patch=bytes((i*19+73)%251 for i in range(2*B))
    choices=[];off=0
    while (idx:=seed.find(old,off))>=0:
        if idx%B==0 and source[idx+13:idx+13+2*B]==patch:choices.append(idx)
        off=idx+1
    assert len(choices)==1;home=choices[0]
    headers=[i for i in range(0,len(source)-B+1,B) if source[i:i+8]==b"RNTFSR02" and verified(source[i:i+B],b"RNTFSR02")]
    assert len(headers)==2 and headers[1]-headers[0]==B;base=headers[0]
    assert tail(source,base)==(3,1)
    return source,base,home
def review(m2,m3):
    source,base,home=source_mapping(m2)
    same=lambda raw,w:digest_outside_log(raw,base)==digest_outside_log(w,base)
    # First successful write crosses into the third block; second overwrites a
    # subset of middle block. Prove both persisted postimages against our
    # separate byte-array oracle, not simply presence of marker magic.
    raw=load(m3,"success-cut")
    assert same(raw,source) and tail(raw,base)==(3,1),"not an early-ACK snapshot"
    expected=bytearray(source)
    expected[home+B-7:home+2*B+10]=b"\xa1"*(B+17)
    a=marker_desc(raw,base,2,[home,home+B,home+2*B],expected,B-7,B+17)
    expected[home+B+3:home+B+22]=b"\xb2"*19
    b=marker_desc(raw,base,3,[home+B],expected,B+3,19);assert a==b
    log=readtext(m3,"success-cut","success-cut.log")
    assert log.count("PASS: durable async redo write ACK")==2
    assert "PASS: overlapping partial RMW exact pre-checkpoint" in log and "REDO_M3_POWER_CUT_READY" in log
    rec=load(m3,"recovered-success");assert same(rec,expected) and tail(rec,base)[1]==3
    native_ok(m3,"recovered-success","recover-success.log")
    print("M3 actual early ACK: 2 successful requests; durable exact overlapping seq2/3 postimages, raw home untouched before cut; recovery/native exact")
    # Background write EIO must be genuinely after an acknowledged commit,
    # and belong to exact intended home location rather than marker/flush.
    raw=load(m3,"worker-fail");expected=bytearray(source);expected[home:home+3*B]=b"\xc3"*(3*B)
    marker_desc(raw,base,2,[home,home+B,home+2*B],expected,0,3*B)
    assert tail(raw,base)==(3,1)
    cfg=readtext(m3,"worker-fail","fault.conf")
    sec=int(re.search(r'sector = "(\d+)"',cfg).group(1));assert sec*512==home
    log=readtext(m3,"worker-fail","worker-fail.log")
    io=re.search(fr"I/O error, dev vda, sector {sec} op 0x1:\(WRITE\)",log)
    assert io and log.index("PASS: durable async redo write ACK")<io.start()
    assert "redo checkpoint failed (-5)" in log
    # printk can interleave with a userspace console line. Preserve actual
    # EIO evidence above; remove only known inserted worker-failure line
    # for the userspace PASS label check.
    labels=re.sub(r"\[\s*\d+\.\d+\]\[\s*[CT]\d+\] (?:rustntfs: redo checkpoint failed|Buffer I/O error).*?\n","",log)
    for part in ["worker failure surfaced by fsync","syncfs reports checkpoint failure","postfailure read refused","postfailure write refused"]:
        assert "PASS: "+part in labels,part
    prior=bytearray(raw)
    for i in range(3):
        at=home+i*B;assert raw[at:at+B] in (source[at:at+B],expected[at:at+B]);prior[at:at+B]=source[at:at+B]
    assert same(prior,source)
    rec=load(m3,"recovered-worker");assert same(rec,expected) and tail(rec,base)[1]==2
    native_ok(m3,"recovered-worker","recover-worker.log")
    print("M3 actual post-ACK worker WRITE EIO: exact intended sector, correct fence/read/write error latch, complete new recovery")
    # Sustained wrap and clean shutdown. Re-apply each independently expected
    # logical partial write to a copy of the exact source image.
    expected=bytearray(source)
    for i in range(24):
        off=home+B-13+(i%4)*19;expected[off:off+B+27]=bytes([0x40+i])*(B+27)
    raw=load(m3,"clean");assert same(raw,expected) and tail(raw,base)[1]==25
    log=readtext(m3,"clean","clean.log");assert log.count("PASS: durable async redo write ACK")==24
    for part in ["async freeze refused","shared sync/async mode mismatch refused","matching async shared reference","resident read preserved","mmap refused","clean async unmount drains worker","sync redo sees async clean image"]:
        assert "PASS: "+part in log
    native_ok(m3,"clean","clean.log")
    print("M3 clean 24 logical overwrites: exact whole outside-log digest, retirement 25, mode/freeze/read guards, sync and native clean reopen")
    print("3/3 M3 actual-kernel evidence groups PASS; reviewer did not mount or mutate anything")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("m2",type=Path);p.add_argument("m3",type=Path);a=p.parse_args()
    if not a.m2.name.startswith("redo-m2-suite-") or not a.m3.name.startswith("redo-m3-suite-"):p.error("expected same-checkout disposable fixtures")
    review(a.m2,a.m3)
