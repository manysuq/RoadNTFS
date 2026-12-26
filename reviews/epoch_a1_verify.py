#!/usr/bin/env python3
"""Independent read-only A1 actual guest evidence check, exact known fixtures.
No driver operations, mounts, tool imports from peer's harness, or writes.
"""
from pathlib import Path
import argparse, hashlib, re, stat, struct, subprocess

B=4096
P=8*B
J=(2+8*34)*B
HOME=Path.home()/ "projects"
E=HOME/"rust-ntfs-kernel-epoch"
ap=argparse.ArgumentParser()
ap.add_argument("--bundle",action="store_true")
ap.add_argument("--final-a1",action="store_true")
args=ap.parse_args()
assert not (args.bundle and args.final_a1)
R=E/"tmp"/("redo-epoch-bundle-suite-wpv9daah" if args.bundle else
    ("redo-epoch-suite-f8gk05ea" if args.final_a1 else "redo-epoch-suite-ip4b3lp_"))
S=HOME/"rust-ntfs-kernel-redo/tmp/redo-bench-suite-2r3xgr9j/seed-32/volume.img"
assert stat.S_ISREG(S.lstat().st_mode) and S.lstat().st_size==64*1024**2
def runs(path):
    out=subprocess.check_output(["ntfscluster","-F",path,str(S)],text=True)
    return [(int(a),int(b),int(n)) for a,b,n in re.findall(r"^\s*(\d+)\s+(\d+)\s+(\d+)\s*$",out,re.M)]
t=runs("/frag-write.bin");j=runs("/.rustntfs-journal")
assert len(t)==32 and all(a==i and n==1 for i,(a,b,n) in enumerate(t))
assert len(j)==1 and j[0][0]==0 and j[0][2]*B==J
ds=[b*B for a,b,n in t];base=j[0][1]*B
raw_seed=S.read_bytes()
assert hashlib.sha256(raw_seed).hexdigest()=="3ece80993a7f427064e2cad6c4e40665cb492d5afef63316c21302629d648961"
old=bytes((17*i+9)%251+1 for i in range(32*B))
assert b"".join(raw_seed[p:p+B] for p in ds)==old
def pattern(step,part=P):
    a=bytes((i*29+17+step*13)%251+1 for i in range(part))
    b=bytes((i*37+41+step*17)%251+1 for i in range(part))
    return {0:a,32*B-part:b}
def logical(s=0,part=P):
    p=pattern(s,part);return p[0]+old[part:-part]+p[32*B-part]
table=[]
for x in range(256):
    for _ in range(8):x=(x>>1)^(0x82f63b78 if x&1 else 0)
    table.append(x)
def crc(data):
    x=0xffffffff
    for b in data:x=(x>>8)^table[(x^b)&255]
    return x^0xffffffff
def u32(b,p):return struct.unpack_from("<I",b,p)[0]
def u64(b,p):return struct.unpack_from("<Q",b,p)[0]
def sealed(b,magic):return b[:8]==magic and u32(b,B-4)==crc(b[:B-4])
def head(raw):
    ts=[]
    for i in (0,1):
        a=raw[base+i*B:base+(i+1)*B]
        if sealed(a,b"RNTFSR03"):
            assert (u64(a,16),u64(a,24))==(base,J)
            ts.append((u64(a,64),u64(a,72),i))
    assert ts
    return max(ts)
def marker_at(seq):return base+(2+34*((seq-1)%8)+33)*B
def desc_at(seq):return base+(2+34*((seq-1)%8))*B
def group(raw,first,part=P,step=0):
    a=raw[marker_at(first):marker_at(first)+B]
    if not sealed(a,b"RNTFRC03") or u64(a,64)!=first:return False
    assert u32(a,72)==2
    expected=pattern(step,part)
    seen=set()
    for i in (0,1):
        at=desc_at(first+i)
        d=raw[at:at+B]
        assert sealed(d,b"RNTFRD03") and u32(d,B-4)==u32(a,80+4*i)
        assert (u64(d,64),u64(d,72),struct.unpack_from("<H",d,80)[0])==(first+i,36,1)
        off,length,n=struct.unpack_from("<QQI",d,88)
        assert off in expected and off not in seen and length==part and n==part//B
        seen.add(off)
        assert struct.unpack_from("<QHH",d,108)==(first,i,2)
        assert d[120:128]==b"\x00"*8
        payload=expected[off]
        assert raw[at+B:at+B+part]==payload
        for k,pos in enumerate(ds[off//B:off//B+part//B]):
            addr,c=struct.unpack_from("<QI",d,128+16*k)
            assert addr==pos and c==crc(payload[k*B:(k+1)*B])
    assert len(seen)==2
    # Second marker is not independently committed; no later marker
    # anywhere in live first-use ring may falsely attest another group.
    if first==1:
        for seq in range(first+1,first+8):
            other=raw[marker_at(seq):marker_at(seq)+B]
            assert not sealed(other,b"RNTFRC03")
    return True
def read(n):
    p=R/n/"volume.img";assert stat.S_ISREG(p.lstat().st_mode) and p.lstat().st_size==len(raw_seed)
    return p.read_bytes()
def other_exact(raw,content):
    expect=bytearray(raw_seed)
    for i,pos in enumerate(ds):expect[pos:pos+B]=content[i*B:(i+1)*B]
    expect[base:base+J]=raw[base:base+J]
    assert raw==expect
def mixed_raw(raw):
    content=bytearray()
    new=logical(0)
    changed=0
    for i,pos in enumerate(ds):
        b=raw[pos:pos+B];o=old[i*B:(i+1)*B];n=new[i*B:(i+1)*B]
        assert b in (o,n)
        changed+=b==n and n!=o
        content.extend(b)
    other_exact(raw,content)
    return changed
def guest(n,log,needle):
    s=(R/n/log).read_text()
    assert needle in s
    return s
for fail,rec,valid,changed in (
    ("cut","cut-recovery",True,0),
    ("payload-fail","payload-recovery",False,0),
    ("marker-fail","marker-recovery",False,0),
    ("postflush-fail","postflush-recovery",True,0),
    ("worker-fail","worker-recovery",True,15),
    ("tail-fail","tail-recovery",True,16),
):
    raw=read(fail)
    assert head(raw)[1]==0
    assert group(raw,1)==valid
    assert mixed_raw(raw)==changed
    s=guest(fail,fail+".log","REDO_EPOCH_CUT_READY")
    if fail=="cut":
        assert "PAIR_RC_A=32768 errno=0 fsync=0 syncfs=0" in s and "PAIR_RC_B=32768 errno=0 fsync=0 syncfs=0" in s and "PASS: both actual pwrite and durable fences ACK" in s
    else:
        cfg=(R/fail/"fault.conf").read_text()
        if fail!="postflush-fail":
            sector=int(re.search(r'sector\s*=\s*"?(\d+)',cfg).group(1))
            io_errors=[int(x) for x in re.findall(r"sector (\d+).*?op 0x1:\(WRITE\)",s)]
            assert io_errors and any(x==sector for x in io_errors),(fail,sector,io_errors)
    if fail=="postflush-fail":
        # Actual block trace: both descriptor+eight payload blocks
        # complete before first flush, then first member marker and
        # second flush EIO. Confirm sequence by offsets, not just flags.
        trace=s.split("EPOCH_TRACE_BEGIN",1)[1].split("EPOCH_TRACE_END",1)[0]
        seq=[]
        for line in trace.splitlines():
            if "block_rq_complete:" not in line:continue
            if re.search(r"FF .*\[0\]$",line):seq.append(("F",0))
            elif re.search(r"FF .*\[-5\]$",line):seq.append(("F",-5))
            else:
                m=re.search(r"WS \(\) (\d+) \+ (\d+) .*\[(-?\d+)\]$",line)
                if m:seq.append(tuple(map(int,m.groups())))
        if args.bundle:
            def event(kind,sec,n):
                return re.search(fr"block_rq_{kind}: .* WS .* {sec} \+ {n} .*",trace)
            i1=event("issue",desc_at(1)//512,72);i2=event("issue",desc_at(2)//512,72)
            c1=event("complete",desc_at(1)//512,72);c2=event("complete",desc_at(2)//512,72)
            m=event("complete",marker_at(1)//512,8)
            f=list(re.finditer(r"block_rq_complete: .* FF .*\[(-?\d+)\]",trace))
            assert i1 and i2 and c1 and c2 and m and len(f)==2
            assert max(i1.start(),i2.start())<min(c1.start(),c2.start())
            assert c1.group().endswith("[0]") and c2.group().endswith("[0]") and m.group().endswith("[0]")
            assert max(c1.start(),c2.start())<f[0].start()<m.start()<f[1].start()
            assert [x.group(1) for x in f]==["0","-5"]
        else:
            wanted=[(desc_at(1)//512,72,0),(desc_at(2)//512,72,0),("F",0),(marker_at(1)//512,8,0),("F",-5)]
            i=0
            for event in seq:
                if i<len(wanted) and event==wanted[i]:i+=1
            assert i==len(wanted),seq
    after=read(rec)
    assert head(after)[1]==(2 if valid else 0)
    other_exact(after,logical(0) if valid else old)
    guest(rec,("recover-new" if valid else "recover-old")+".log","REDO_EPOCH_GUEST=PASS")
    print(fail,"group valid",valid,"new raw blocks",changed,"whole recovered exact")
tag="clean-counted" if (R/"clean-counted").is_dir() else "clean"
raw=read(tag)
assert head(raw)[1]==32
other_exact(raw,logical(15))
s=guest(tag,"clean.log","REDO_EPOCH_GUEST=PASS")
assert "RNTFS_REDO_EPOCH groups=16 members=32" in s
raw=read("overlap-control")
assert head(raw)[1]==2
content=b"".join(raw[p:p+B] for p in ds)
expected=pattern(0)
assert content in [expected[0]+old[P:],expected[24*B]+old[P:]]
other_exact(raw,content)
guest("overlap-control","overlap-control.log","PASS: overlapping ranges not grouped")
if args.bundle:
    assert "RNTFS_REDO_EPOCH_BUNDLE bundles=16 large=0" in s
    raw=read("large");assert head(raw)[1]==32
    assert group(raw,31,16*B,15)
    other_exact(raw,logical(15,16*B))
    ls=guest("large","large.log","REDO_EPOCH_GUEST=PASS")
    assert "RNTFS_REDO_EPOCH groups=16 members=32" in ls
    assert "RNTFS_REDO_EPOCH_BUNDLE bundles=0 large=16" in ls
print("A1b bundle" if args.bundle else "A1", "independent exact raw, trace, recovery and 16 group wrap PASS")
