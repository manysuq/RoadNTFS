#!/usr/bin/env python3
"""Independent read-only raw evidence, A2 private regular guest fixtures only."""
from pathlib import Path
import argparse, hashlib, re, stat, struct, subprocess
B=4096; P=8*B; SZ=32*B; J=(2+8*34)*B
ap=argparse.ArgumentParser();ap.add_argument("--combined",action="store_true");combined=ap.parse_args().combined
R=Path.home()/("projects/rust-ntfs-kernel-epoch-combined/tmp/redo-multiowner-bundle-suite-1zi5ltiw" if combined else "projects/rust-ntfs-kernel-epoch-multiowner/tmp/redo-multiowner-suite-r2skah6q")
S=R/"seed-32/volume.img"; N=("frag-write.bin","second-write.bin")
IDS=(36,79); SEQ=1

def read(p):
    assert stat.S_ISREG(p.lstat().st_mode) and p.stat().st_size==64*1024**2
    return p.read_bytes()
seed=read(S); assert hashlib.sha256(seed).hexdigest()==("d51308c3c1ba70387da828f2c5022b18a9c3e65d8ec7f514833dd9a7b0f752f4" if combined else "45d9857a8eb72517ad7af3a618ac019e5688a2f2d754b8707c0c29e31203866e")
assert hashlib.sha256(read(R/"seed-1/volume.img")).hexdigest()==("39d71426ca5f45faa09f714b1a89d368827c27556fe536dbff71a14edf2166b1" if combined else "ff28db6a036c3b956ac49aadbb9c4f5739b6a492f33ac113826b8f5ce9d8b027")
def mapfile(name):
    s=subprocess.check_output(["ntfscluster","-F","/"+name,str(S)],text=True)
    runs=[tuple(map(int,m)) for m in re.findall(r"^\s*(\d+)\s+(\d+)\s+(\d+)\s*$",s,re.M)]
    blocks=[];nextv=0
    for v,l,n in runs:
        assert v==nextv and n>0;blocks.extend(range(l*B,(l+n)*B,B));nextv+=n
    return runs,blocks
maps={}
for name,num in zip(N,IDS):
    info=subprocess.check_output(["ntfsinfo","-F","/"+name,str(S)],text=True)
    assert int(re.search(r"Dumping Inode (\d+)",info).group(1))==num
    assert int(re.search(r"MFT Record Seq\. Numb\.:\s*(\d+)",info).group(1))==SEQ
    runs,ds=mapfile(name);assert len(ds)==32==len(set(ds));maps[num]=ds
    assert len(runs)==(32 if num==36 else 1)
assert set(maps[36]).isdisjoint(maps[79])
runs,_=mapfile(".rustntfs-journal");assert len(runs)==1 and runs[0][0]==0 and runs[0][2]*B==J
base=runs[0][1]*B;assert base==8818688 and not any(seed[base:base+J])
old={36:bytes((17*i+9)%251+1 for i in range(SZ)),79:bytes((23*i+89)%251+1 for i in range(SZ))}
for num in IDS:assert b"".join(seed[p:p+B] for p in maps[num])==old[num]
table=[]
for x in range(256):
    for _ in range(8):x=(x>>1)^(0x82f63b78 if x&1 else 0)
    table.append(x)
def crc(b):
    x=0xffffffff
    for y in b:x=(x>>8)^table[(x^y)&255]
    return x^0xffffffff
def u32(b,p):return struct.unpack_from("<I",b,p)[0]
def u64(b,p):return struct.unpack_from("<Q",b,p)[0]
def sealed(b,m):return b[:8]==m and u32(b,B-4)==crc(b[:B-4])
def head(raw):
    h=[]
    for i in (0,1):
        d=raw[base+i*B:base+(i+1)*B]
        if sealed(d,b"RNTFSR03"):
            assert (u64(d,16),u64(d,24))==(base,J);h.append((u64(d,64),u64(d,72),i))
    assert h;return max(h)
def marker(seq):return base+(2+34*((seq-1)%8)+33)*B
def desc(seq):return base+(2+34*((seq-1)%8))*B
def patt(step=0):return {36:bytes((29*i+17+13*step)%251+1 for i in range(P)),79:bytes((37*i+41+17*step)%251+1 for i in range(P))}
def logical(step=0,reverse=False,stress=False):
    p=patt(step);result={}
    for a,b in ((36,79),(79,36)):
        x=old[a][P:]
        if stress:
            extra=bytes(((11*i+19*step+37) if a==36 else (7*i+23*step+59))%251+1 for i in range(P));x=old[a][P:-P]+extra
        result[a]=p[b if reverse else a]+x
    return result
new=logical()
def cert(raw,first,n):
    m=raw[marker(first):marker(first)+B]
    if not sealed(m,b"RNTFRC03") or u64(m,64)!=first:return False
    assert u32(m,72)==n
    seen=set()
    for idx in range(n):
        at=desc(first+idx);d=raw[at:at+B]
        assert sealed(d,b"RNTFRD03") and u32(d,B-4)==u32(m,80+idx*4)
        seq,num=struct.unpack_from("<QQ",d,64);assert seq==first+idx and num in IDS and num not in seen;seen.add(num)
        assert struct.unpack_from("<H",d,80)[0]==SEQ
        assert struct.unpack_from("<QQI",d,88)==(0,P,8)
        assert struct.unpack_from("<QHH",d,108)==(first,idx,n)
        assert d[120:128]==bytes(8)
        payload=patt()[num];assert raw[at+B:at+B+P]==payload
        for k,pos in enumerate(maps[num][:8]):
            addr,c=struct.unpack_from("<QI",d,128+16*k);assert addr==pos and c==crc(payload[k*B:(k+1)*B])
    return seen

def exact(raw,data):
    expected=bytearray(seed)
    for num in IDS:
        for i,p in enumerate(maps[num]):expected[p:p+B]=data[num][i*B:(i+1)*B]
    expected[base:base+J]=raw[base:base+J]
    assert raw==expected

def mixed(raw):
    result={};changed=0
    for num in IDS:
        blocks=[]
        for i,pos in enumerate(maps[num]):
            v=raw[pos:pos+B];o=old[num][i*B:(i+1)*B];n=new[num][i*B:(i+1)*B]
            assert v in (o,n);changed+=v==n and n!=o;blocks.append(v)
        result[num]=b"".join(blocks)
    exact(raw,result);return changed

def image(tag):return read(R/tag/"volume.img")
def guest(tag,log,key):
    s=(R/tag/log).read_text();assert key in s;return s
raw=image("options");exact(raw,old);assert head(raw)[1]==0
for tag,rec,valid,changed in (("cut","cut-recovery",True,0),("payload-fail","payload-recovery",False,0),("marker-fail","marker-recovery",False,0),("postflush-fail","postflush-recovery",True,0),("worker-fail","worker-recovery",True,15),("tail-fail","tail-recovery",True,16)):
    raw=image(tag);assert head(raw)[1]==0 and bool(cert(raw,1,2))==valid
    if valid:assert cert(raw,1,2)==set(IDS)
    assert mixed(raw)==changed
    for seq in range(2,9):assert not sealed(raw[marker(seq):marker(seq)+B],b"RNTFRC03")
    s=guest(tag,tag+".log","REDO_MULTIOWNER_CUT_READY")
    if tag=="cut":assert "PASS: actual distinct-owner epoch same logical range" in s
    elif tag!="postflush-fail":
        cfg=(R/tag/"fault.conf").read_text();sector=int(re.search(r'sector\s*=\s*"?(\d+)',cfg).group(1));assert re.search(fr"I/O error, dev vda, sector {sector} op 0x1:\(WRITE\)",s)
    if tag=="postflush-fail":
        t=s.split("EPOCH_TRACE_BEGIN",1)[1].split("EPOCH_TRACE_END",1)[0]
        events=[]
        for line in t.splitlines():
            if "block_rq_complete:" not in line:continue
            f=re.search(r"FF .*\[(-?\d+)\]$",line);w=re.search(r"WS \(\) (\d+) \+ (\d+) .*\[(-?\d+)\]$",line)
            if f:events.append(("F",int(f.group(1))))
            elif w and int(w.group(2))>0:events.append(tuple(map(int,w.groups())))
        wanted=[(desc(1)//512,72,0),(desc(2)//512,72,0),("F",0),(marker(1)//512,8,0),("F",-5)]
        if combined:
            assert set(events[:2])==set(wanted[:2]) and events[2:]==wanted[2:],events
            def event(kind,sec):return re.search(fr"block_rq_{kind}: .* WS .* {sec} \+ 72 .*",t)
            i1,i2,c1,c2=(event(k,desc(seq)//512) for k,seq in (("issue",1),("issue",2),("complete",1),("complete",2)))
            assert all((i1,i2,c1,c2)) and max(i1.start(),i2.start())<min(c1.start(),c2.start())
        else:assert events==wanted,events
    final=image(rec);assert head(final)[1]==(2 if valid else 0);exact(final,new if valid else old)
    guest(rec,("recover-new" if valid else "recover-old")+".log","REDO_MULTIOWNER_GUEST=PASS")
    print(tag,"cert",valid,"new raw blocks",changed,"whole exact native recovery")
raw=image("clean");assert head(raw)[1]==32;exact(raw,logical(15,True));print("reverse wrap exact")
raw=image("stress");assert head(raw)[1]==32;exact(raw,logical(7,stress=True));print("4-caller stress exact")
raw=image("control");assert head(raw)[1]==2;exact(raw,new);assert cert(raw,1,1)|cert(raw,2,1)==set(IDS);guest("control","control.log","PASS: A1 default distinct owners not grouped")
if combined:
    for tag in ("clean","stress"):
        log=guest(tag,tag+".log","REDO_MULTIOWNER_GUEST=PASS")
        groups,members=map(int,re.search(r"RNTFS_REDO_EPOCH groups=(\d+) members=(\d+)",log).groups())
        bundles,large=map(int,re.search(r"RNTFS_REDO_EPOCH_BUNDLE bundles=(\d+) large=(\d+)",log).groups())
        assert groups==bundles and members==2*groups and large==0
    guest("control","control.log","RNTFS_REDO_EPOCH_BUNDLE bundles=0 large=0")
print("A2 combined bundle" if combined else "A2", "independent read-only raw cert/trace/owner/native gate PASS")
