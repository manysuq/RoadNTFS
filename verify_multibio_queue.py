#!/usr/bin/env python3
"""Independent raw A3 oracle extended to multi-span direct BIO, including max264.
Only named regular-file synthetic fixtures in the peer's checkout. No mount
or driver actions; no import of the implementation/harness under review.
"""
from pathlib import Path
import hashlib, re, stat, struct, subprocess, sys
B=4096; J=(2+8*34)*B; SIZE=32*B
P=Path.home()/"projects"
Q=P/"rust-ntfs-kernel-epoch-bio-queue/tmp"
S=P/"rust-ntfs-kernel-redo/tmp/redo-bench-suite-2r3xgr9j/seed-32/volume.img"
M=P/"rust-ntfs-kernel-epoch-multiowner/tmp/redo-multiowner-suite-r2skah6q/seed-32/volume.img"
NAMES=("/frag-write.bin","/second-write.bin")

def read(p):
    s=p.lstat();assert stat.S_ISREG(s.st_mode) and s.st_size==64*1024**2
    return p.read_bytes()

def runs(p,name):
    s=subprocess.check_output(["ntfscluster","-F",name,str(p)],text=True)
    t=[tuple(map(int,m)) for m in re.findall(r'^\s*(\d+)\s+(\d+)\s+(\d+)\s*$',s,re.M)]
    assert t
    ds=[]
    for v,l,n in t:
        assert v==len(ds) and l>=0 and n>0
        ds.extend((l+i)*B for i in range(n))
    return ds

def owner(p,name):
    s=subprocess.check_output(["ntfsinfo","-F",name,str(p)],text=True)
    # Native NTFS record and sequence, cross-checked from the same raw fixture.
    num=int(re.search(r'Dumping Inode (\d+)',s).group(1))
    seq=int(re.search(r'MFT Record Seq. Numb.:\s*(\d+)',s,re.I).group(1))
    return num,seq

def fixture(p,multi=False):
    raw=read(p);exp="45d9857a8eb72517ad7af3a618ac019e5688a2f2d754b8707c0c29e31203866e" if multi else "3ece80993a7f427064e2cad6c4e40665cb492d5afef63316c21302629d648961"
    assert hashlib.sha256(raw).hexdigest()==exp
    jr=runs(p,"/.rustntfs-journal");base=jr[0]
    assert jr==list(range(base,base+J,B)) and not any(raw[base:base+J])
    names=NAMES if multi else NAMES[:1];maps={name:runs(p,name) for name in names}
    ids={name:owner(p,name) for name in names}
    assert len(set(ids.values()))==len(names)
    assert len(set(sum(maps.values(),[])))==32*len(names)
    old={name:bytes((i*(17 if name==NAMES[0] else 23)+(9 if name==NAMES[0] else 89))%251+1 for i in range(SIZE)) for name in names}
    for name in names:assert get(raw,maps[name])==old[name]
    return raw,base,maps,ids,old

def get(raw,ds):return b''.join(raw[p:p+B] for p in ds)
def pattern(i,step,part):return bytes((17*j+19*i+13*step+37)%251+1 for j in range(part))
def desired(f,step,n=8,part=B,multi=False):
    data={name:bytearray(b) for name,b in f[4].items()}
    for i in range(n):
        name=NAMES[1] if multi and i>=4 else NAMES[0]
        off=(i%4)*(SIZE//4) if multi else i*(SIZE//8)
        data[name][off:off+part]=pattern(i,step,part)
    return {name:bytes(b) for name,b in data.items()}

def exact(f,raw,contents):
    seed,base,maps,ids,old=f
    exp=bytearray(seed);exp[base:base+J]=raw[base:base+J]
    for name,ds in maps.items():
        b=contents[name];assert len(b)==SIZE
        for i,p in enumerate(ds): exp[p:p+B]=b[i*B:(i+1)*B]
    assert exp==raw

TABLE=[]
for x in range(256):
    for _ in range(8):x=(x>>1)^(0x82f63b78 if x&1 else 0)
    TABLE.append(x)
def crc(b):
    x=0xffffffff
    for y in b:x=(x>>8)^TABLE[(x^y)&255]
    return x^0xffffffff
def num(b,at,fmt='<Q'):return struct.unpack_from(fmt,b,at)[0]
def sealed(b,m):return b[:8]==m and num(b,B-4,'<I')==crc(b[:B-4])
def head(f,raw):
    base=f[1];t=[]
    for i in (0,1):
        b=raw[base+i*B:base+(i+1)*B]
        if sealed(b,b'RNTFSR03'):
            assert (num(b,16),num(b,24))==(base,J)
            t.append((num(b,64),num(b,72),i))
    return max(t)[1] if t else 0

def desc(base,s):return base+(2+34*((s-1)%8))*B
def cert8(f,raw,multi=False):
    _,base,maps,ids,_=f;c=raw[desc(base,1)+33*B:desc(base,1)+34*B]
    for i in range(2,9):assert not sealed(raw[desc(base,i)+33*B:desc(base,i)+34*B],b'RNTFRC03')
    if not sealed(c,b'RNTFRC03'):return False
    assert num(c,64)==1 and num(c,72,'<I')==8
    expected={}
    for i in range(8):
        name=NAMES[1] if multi and i>=4 else NAMES[0];off=(i%4)*(SIZE//4) if multi else i*SIZE//8
        expected[(ids[name][0],off)]=(ids[name][1],maps[name][off//B],pattern(i,0,B))
    for i in range(8):
        d=raw[desc(base,i+1):desc(base,i+1)+B];payload=raw[desc(base,i+1)+B:desc(base,i+1)+2*B]
        assert sealed(d,b'RNTFRD03') and num(d,B-4,'<I')==num(c,80+4*i,'<I') and num(d,64)==i+1
        identity=(num(d,72),num(d,88));seq,pos,p=expected.pop(identity)
        assert num(d,80,'<H')==seq and num(d,96)==B and num(d,104,'<I')==1
        assert struct.unpack_from('<QHH',d,108)==(1,i,8)
        assert struct.unpack_from('<QI',d,128)==(pos,crc(p)) and payload==p
    assert not expected
    return True

def read_case(root,name,mode=None):
    d=root/name;raw=read(d/'volume.img');log=d/((mode or name)+'.log');s=log.read_text()
    return raw,s

def stats(s,n,part,multi=False,pressure=False):
    h=re.search(r'RNTFS_REDO_EPOCH_QUEUE h1=(\d+) h2=(\d+) h3=(\d+) h4=(\d+) h5=(\d+) h6=(\d+) h7=(\d+) h8=(\d+) fallback=(\d+) terminal=(\d+) max_ready=(\d+) max_active=(\d+) ticket_waits=(\d+)',s)
    assert h;v=tuple(map(int,h.groups()));hist=v[:8];fall,term,ready,active,wait=v[8:]
    assert sum((i+1)*x for i,x in enumerate(hist))==n and active<=16 and ready<=16 and fall==0
    groups=sum(hist[1:]);members=sum((i+1)*hist[i] for i in range(1,8))
    assert f'RNTFS_REDO_EPOCH groups={groups} members={members}' in s
    assert f'RNTFS_REDO_MULTI_BIO epochs={groups} spans={members} blocks={members*(1+part//B)} fallback=0 failed={int(pressure)}' in s
    assert 'RNTFS_REDO_EPOCH_BUNDLE bundles=' not in s
    if pressure:assert term>0 and wait>0 and active==16
    else:assert term==0
    if multi:assert 0<int(re.search(r'RNTFS_REDO_EPOCH_MULTIOWNER groups=(\d+)',s).group(1))<=groups
    return hist

def normal(root,f,m):
    for tag,fix,want,count,part,multi in (
        ('options',f,f[4],0,B,False),
        ('clean',f,desired(f,15),128,B,False),
        ('large',f,desired(f,7,part=4*B),64,4*B,False),
        ('multi-clean',m,desired(m,15,multi=True),128,B,True),
        ('serial',f,desired(f,0,n=1),1,B,False),
    ):
        raw,s=read_case(root,tag);assert 'REDO_EPOCH_QUEUE_GUEST=PASS' in s;assert head(fix,raw)==count;exact(fix,raw,want)
        if tag!='options':print(tag,stats(s,count,part,multi), 'full raw exact')
    raw,s=read_case(root,'control');assert 'REDO_EPOCH_QUEUE_GUEST=PASS' in s and head(f,raw)==2
    data=get(raw,f[2][NAMES[0]]);old=f[4][NAMES[0]]
    assert data in (pattern(0,0,B)+old[B:],pattern(1,0,B)+old[B:]);exact(f,raw,{NAMES[0]:data});assert stats(s,2,B)==(2,0,0,0,0,0,0,0)
    print('A3 normal full raw exact')

def delayed(root,f,m):
    for tag,fix,multi in (('cut',f,False),('multi-cut',m,True)):
        raw,s=read_case(root,tag);assert 'QUEUE_ALL_ACK=8' in s and 'REDO_EPOCH_QUEUE_CUT_READY' in s
        assert head(fix,raw)==0 and cert8(fix,raw,multi);exact(fix,raw,fix[4])
        after,a=read_case(root,tag+'-recovery','recover-multi-new' if multi else 'recover-new');assert head(fix,after)==8 and 'REDO_EPOCH_QUEUE_GUEST=PASS' in a;exact(fix,after,desired(fix,0,multi=multi))
    for label,valid in [('payload',False),('marker',False),('postflush',True),('worker',True),('tail',True),('pressure',False)]:
        tag=label+'-fail' if label!='pressure' else label
        raw,s=read_case(root,tag);assert 'REDO_EPOCH_QUEUE_CUT_READY' in s and head(f,raw)==0 and cert8(f,raw)==valid
        want=desired(f,0);actual={NAMES[0]:get(raw,f[2][NAMES[0]])};changed=0
        for i in range(32):
            v=actual[NAMES[0]][i*B:(i+1)*B];a=f[4][NAMES[0]][i*B:(i+1)*B];b=want[NAMES[0]][i*B:(i+1)*B]
            assert v in (a,b);changed+=v==b and a!=b
        exact(f,raw,actual)
        if label=='tail':assert changed==8
        elif label=='worker':assert changed<=7
        else:assert changed==0
        if label in ('worker','tail'):assert 'QUEUE_ALL_ACK=8' in s and 'PASS: background failure after all ACK' in s
        elif label=='pressure':assert 'QUEUE_ALL_EIO=24' in s;stats(s,0,B,pressure=True)
        else:assert 'QUEUE_ALL_EIO=8' in s
        if label!='postflush':
            cfg=(root/tag/'fault.conf').read_text();sec=int(re.search(r'sector\s*=\s*"?(\d+)',cfg).group(1))
            assert re.search(fr'I/O error, dev vda, sector {sec} op 0x1:\(WRITE\)',s)
        else:
            trace=s.split('QUEUE_TRACE_BEGIN',1)[1].split('QUEUE_TRACE_END',1)[0]
            ff=list(re.finditer(r'block_rq_complete: .*? F\w* .*?\[(-?\d+)\]',trace));assert [x.group(1) for x in ff]==['0','-5']
            expected=set();covered=set();marker=(desc(f[1],1)+33*B)//512;markers=0
            for i in range(1,9):p=desc(f[1],i)//512;expected.update(range(p,p+16))
            for x in re.finditer(r'block_rq_complete: .*? W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',trace):
                p,n,err=map(int,x.groups())
                if n==0:assert p==0 and any(y.start()<x.start() and int(y.group(1))==err for y in ff);continue
                assert err==0
                if p==marker and n==8:assert ff[0].start()<x.start()<ff[1].start();markers+=1
                else:
                    r=set(range(p,p+n));assert not covered&r and r<=expected and x.start()<ff[0].start();covered|=r
            assert covered==expected and markers==1
            # Independent line-by-line issue and completion proof. Linux may
            # show zero-length proxy completions, ignore those after checking above.
            issued=set();completed=set();first_completion=False
            for line in trace.splitlines():
                x=re.search(r'block_rq_(issue|complete): .*? W\w* (?:\d+ )?\(\) (\d+) \+ (\d+) ',line)
                if not x:continue
                kind,p,n=x.group(1),int(x.group(2)),int(x.group(3));span=set(range(p,p+n))
                if not span or not span<=expected:continue
                if kind=='issue':assert not first_completion and not issued&span;issued|=span
                else:first_completion=True;assert issued==expected and not completed&span;completed|=span
            assert issued==completed==expected and first_completion
            print('8 exact spans physically in-flight before first completion; all before FF0, cert then FF-5')
        rec,s=read_case(root,label+'-recovery','recover-new' if valid else 'recover-old');assert 'REDO_EPOCH_QUEUE_GUEST=PASS' in s and head(f,rec)==(8 if valid else 0);exact(f,rec,want if valid else f[4])
        print(label,'valid',valid,'new raw blocks',changed,'whole native recovered exact')
    print('A3 delayed exact raw, trace, recovery and pressure PASS')

def max264(root):
    prep=root/'prep/volume.img';seed=read(prep);base=runs(prep,'/.rustntfs-journal')[0]
    maps={name:runs(prep,name) for name in NAMES};ids={name:owner(prep,name) for name in NAMES};sz=128*B;part=32*B
    assert len(set(ids.values()))==2 and all(len(ds)==128 for ds in maps.values()) and len(set(sum(maps.values(),[])))==256
    assert runs(prep,'/.rustntfs-journal')==list(range(base,base+J,B)) and not any(seed[base:base+J])
    old={name:bytes((i*(17 if name==NAMES[0] else 23)+(9 if name==NAMES[0] else 89))%251+1 for i in range(sz)) for name in NAMES}
    for name in NAMES:assert get(seed,maps[name])==old[name]
    raw,s=read_case(root,'cut');assert 'QUEUE_ALL_ACK=8' in s and 'RNTFS_REDO_MULTI_BIO_COMPLETED spans=8 blocks=264' in s
    want={name:bytearray(old[name]) for name in NAMES};expected={};f=(seed,base,maps,ids,old)
    for i in range(8):
        name=NAMES[i//4];off=(i%4)*part;v=pattern(i,0,part);want[name][off:off+part]=v
        expected[(ids[name][0],off)]=(ids[name][1],maps[name][off//B:(off+part)//B],v)
    assert head(f,raw)==0;cert=raw[desc(base,1)+33*B:desc(base,1)+34*B]
    assert sealed(cert,b'RNTFRC03') and (num(cert,64),num(cert,72,'<I'))==(1,8)
    for i in range(8):
        at=desc(base,i+1);d=raw[at:at+B]
        assert sealed(d,b'RNTFRD03') and num(d,B-4,'<I')==num(cert,80+4*i,'<I') and num(d,64)==i+1
        seq,plan,payload=expected.pop((num(d,72),num(d,88)))
        assert num(d,80,'<H')==seq and num(d,96)==part and num(d,104,'<I')==32 and struct.unpack_from('<QHH',d,108)==(1,i,8)
        assert raw[at+B:at+B+part]==payload
        for k,pos in enumerate(plan):assert struct.unpack_from('<QI',d,128+16*k)==(pos,crc(payload[k*B:(k+1)*B]))
    assert not expected
    for i in range(2,9):assert not sealed(raw[desc(base,i)+33*B:desc(base,i)+34*B],b'RNTFRC03')
    orig=bytearray(seed);orig[base:base+J]=raw[base:base+J];assert orig==raw
    rec,s=read_case(root,'recovery','recover');assert head(f,rec)==8 and 'REDO_EPOCH_QUEUE_GUEST=PASS' in s
    orig[base:base+J]=rec[base:base+J]
    for name,ds in maps.items():
        for i,p in enumerate(ds):orig[p:p+B]=want[name][i*B:(i+1)*B]
    assert orig==rec
    print('max264: exact 8 descriptors /256 postimages and 8 ACK old HOME; exact native recovery')

if __name__=='__main__':
    assert len(sys.argv)==2
    r=Q/sys.argv[1];assert r.parent==Q and r.name.startswith('redo-multibio-') and r.is_dir()
    if 'max-suite-' in r.name:max264(r)
    else:
        f,m=fixture(S),fixture(M,True)
        if 'normal-suite-' in r.name:normal(r,f,m)
        else:assert 'delayed-suite-' in r.name;delayed(r,f,m)
