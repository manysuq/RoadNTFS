#!/usr/bin/env python3
"""Read-only independent evidence check of companion's *completed disposable M2* fixture.
No mount, kernel command, image mutation, new image, fault injection, or raw device.
Only ordinary non-symlink suite images of exact fixture size are accepted.
"""
import argparse
import hashlib
import pathlib
import re
import stat
import struct
B=4096
L=(2+8*34)*B
SIZE=32*1024*1024
def load(root,member):
    p=root/member/"volume.img"
    s=p.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_size!=SIZE:raise ValueError(f"{member}: not expected private fixture")
    return p.read_bytes()
def crc32c(data):
    c=0xffffffff
    for v in data:
        c^=v
        for _ in range(8):
            c=(c>>1)^(0x82f63b78 if c&1 else 0)
    return c^0xffffffff
def verified(b,magic):
    return len(b)==B and b[:8]==magic and struct.unpack_from("<I",b,B-4)[0]==crc32c(b[:-4])
def tail(raw,base):
    t=[]
    for i in range(2):
        b=raw[base+i*B:base+(i+1)*B]
        if verified(b,b"RNTFSR02"):
            assert struct.unpack_from("<QQ",b,16)==(base,L)
            t.append(struct.unpack_from("<QQ",b,64))
    assert t
    return max(t)
def digest_outside_log(raw,base):
    h=hashlib.sha256();h.update(raw[:base]);h.update(raw[base+L:]);return h.hexdigest()
def fail_sector(root,phase):
    cfg=(root/(phase+"-failure")/"fault.conf").read_text()
    n=int(re.search(r'sector = "(\d+)"',cfg).group(1))
    log=(root/(phase+"-failure")/"fail.log").read_text()
    hits=[int(x) for x in re.findall(r"I/O error, dev vda, sector (\d+) op 0x1:\(WRITE\)",log)]
    assert n in hits,(phase,n,hits)
    assert "PASS: failed redo commit returns EIO" in log
    return n*512

def verify(root):
    seed=load(root,"seed")
    initial=load(root,"init")
    # Locate independently from known ordinary data, not via the peer's
    # runlist/mapping helper or journal parser.
    first_three=bytes((i*37+(i>>9)+13)%251 for i in range(3*B))
    offsets=[]; off=0
    while (found:=seed.find(first_three,off))>=0:
        if found%B==0: offsets.append(found)
        off=found+1
    # The fixture has two identical initialized data streams. The actual
    # guest path verification plus a unique matching initial patch selects
    # one candidate, and the complete outside-log digest verifies that the
    # identical untouched candidate was not modified.
    initial_patch=bytes((i*19+73)%251 for i in range(2*B))
    changed=[i for i in offsets if initial[i+13:i+13+2*B]==initial_patch]
    assert len(changed)==1
    home=changed[0]
    # The two verified alternating headers are exactly adjacent.
    locations=[]
    start=0
    while True:
        off=initial.find(b"RNTFSR02",start)
        if off<0:break
        if off%B==0 and verified(initial[off:off+B],b"RNTFSR02"):locations.append(off)
        start=off+1
    assert len(locations)==2 and locations[1]-locations[0]==B
    base=locations[0];assert tail(initial,base)==(3,1)
    assert not any(seed[base:base+L])
    expected=bytearray(seed)
    expected[home+13:home+13+2*B]=bytes((i*19+73)%251 for i in range(2*B))
    h0=digest_outside_log(expected,base)
    assert digest_outside_log(initial,base)==h0
    expected[home:home+3*B]=b"\xe7"*(3*B);h1=digest_outside_log(expected,base)
    print("M2 kernel disposable fixture independently checked via ordinary data patterns and CRC headers.")
    print("init partial raw exact, retired=1")
    intended={"payload":base+(3+34)*B,"marker":base+(2+34+33)*B,"home":home,"tail":base+B}
    for phase in ("payload","marker","home","tail"):
        raw=load(root,phase+"-failure")
        cut=fail_sector(root,phase)
        assert cut==intended[phase],(phase,cut,intended[phase])
        is_new=phase in ("home","tail")
        marker_at=base+(2+34+33)*B
        marker=raw[marker_at:marker_at+B]
        commit=verified(marker,b"RNTFRC02") and struct.unpack_from("<Q",marker,64)[0]==2
        g,r=tail(raw,base)
        assert (commit or r>=2)==is_new
        if is_new:
            # At the failed checkpoint any whole subset of three target blocks
            # was allowed; replace just those with old bytes and compare *all other* raw bytes.
            part=bytearray(raw)
            for i in range(3):
                x=home+i*B
                assert raw[x:x+B] in (initial[x:x+B],expected[x:x+B])
                part[x:x+B]=initial[x:x+B]
            assert digest_outside_log(part,base)==h0
        else: assert digest_outside_log(raw,base)==h0
        recovered=load(root,phase+"-recovered")
        assert digest_outside_log(recovered,base)==(h1 if is_new else h0)
        assert tail(recovered,base)[1]==(2 if is_new else 1)
        # The guest result name is exactly one of recover-old/new.log.
        text=(root/(phase+"-recovered")/("recover-new.log" if is_new else "recover-old.log")).read_text()
        assert "PASS: independent NTFS3 reopen" in text and "REDO_M2_GUEST=PASS" in text
        print(f"{phase}: exact write EIO sector and phase; complete {'new' if is_new else 'old'} durable state, native clean reopen PASS")
    print("4/4 phase checks PASS; no mount or mutation by this reviewer")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("suite",type=pathlib.Path);a=p.parse_args()
    if not a.suite.name.startswith("redo-m2-suite-"): p.error("expected a disposable M2 fixture directory")
    verify(a.suite)
