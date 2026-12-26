#!/usr/bin/env python3
"""Independent raw evidence verifier for actual packed normal and delayed suites.
Only named regular-file synthetic fixtures in the peer's checkout. No mount
or driver actions; no import of the implementation/harness under review.
"""
from pathlib import Path
import hashlib, re, stat, struct, subprocess, sys
B=4096; D=14; POOL=258; J=(2+D+POOL)*B; SIZE=32*B
P=Path.home()/"projects"
Q=P/"rust-ntfs-kernel-packed/tmp"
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
    return raw,base,maps,ids,old,owner(p,"/.rustntfs-journal")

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
    seed,base,maps,ids,old,anchor=f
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

def common(f,b,magic):
    seed,base,_,_,_,anchor=f
    assert b[:8]==magic and num(b,8,'<I')==1 and not any(b[12:16])
    assert tuple(num(b,p) for p in (16,24,32,40,48))==(base,J,num(seed,40)*num(seed,11,"<H"),num(seed,72),anchor[0])
    assert num(b,56,'<H')==anchor[1] and not any(b[58:64]) and struct.unpack_from('<II',b,112)==(D,POOL)
def head(f,raw):
    base=f[1];t=[]
    for i in (0,1):
        b=raw[base+i*B:base+(i+1)*B]
        if sealed(b,b'RNTFPT01'):
            common(f,b,b'RNTFPT01');g,e,m,p=struct.unpack_from('<QQQQ',b,64);assert (g-1)%2==i and g>0 and e<=m<=8*e and m+e<=p<=32*m+2*e and not any(b[96:112]+b[120:B-4]);t.append((g,e,m,p,i))
    assert t;t.sort()
    if len(t)==2:
        a,b=t;assert b[0]==a[0]+1;de=b[1]-a[1];dm=b[2]-a[2];dp=b[3]-a[3]
        if de==0:assert (a[0],b[0],b[1],dm,dp)==(1,2,0,0,0)
        else:assert 1<=de<=D and de<=dm<=8*de and dm+de<=dp<=min(POOL,dm*32+2*de)
    return t[-1]
def marker(base,epoch):return base+(2+(epoch-1)%D)*B
def payload(base,cursor):return base+(2+D+cursor%POOL)*B
def cert_fields(f,raw,slot):
    base=f[1];b=raw[base+(2+slot)*B:base+(3+slot)*B]
    if not sealed(b,b'RNTFPC01'):return None
    common(f,b,b'RNTFPC01');e,first,start,n,data,h,total=struct.unpack_from('<QQQIIII',b,64)
    assert e>0 and (e-1)%D==slot and first>0 and 1<=n<=8 and n<=data<=n*32 and h==(128+40*n+16*data+B-1)//B and h+data==total<=POOL
    assert not any(b[108:112]+b[120:B-4]);return e,first,start,n,data,h,total,num(b,104,'<I')
def cert_payload(f,raw,c):
    base=f[1];e,first,start,n,data,h,total,check=c
    hbytes=b''.join(raw[payload(base,start+i):payload(base,start+i)+B] for i in range(h));assert crc(hbytes)==check;common(f,hbytes,b'RNTFPH01');assert struct.unpack_from('<QQQIIII',hbytes,64)==c[:7] and not any(hbytes[104:112]+hbytes[120:128])
    pos=128+40*n;cursor=start+h;rows=[];seen=set()
    for i in range(n):
        at=128+40*i;ownerid,seq,off,length,count=struct.unpack_from('<QQQQI',hbytes,at);assert 1<=count<=32 and length==count*B and off%B==0 and not any(hbytes[at+36:at+40]);ds=[];d=[]
        for k in range(count):
            target,checksum=struct.unpack_from('<QI',hbytes,pos);assert target not in seen and not any(hbytes[pos+12:pos+16]);seen.add(target);ds.append(target)
            b=raw[payload(base,cursor):payload(base,cursor)+B];assert crc(b)==checksum;d.append(b);pos+=16;cursor+=1
        rows.append((ownerid,seq,off,length,ds,b''.join(d)))
    assert cursor==start+total and not any(hbytes[pos:]);return rows

def expected_member(f,part,step,multi):
    _,base,maps,ids,_,_=f;d={}
    for i in range(8):
        name=NAMES[1] if multi and i>=4 else NAMES[0];off=(i%4)*(SIZE//4) if multi else i*SIZE//8
        d[(ids[name][0],off)]=(ids[name][1],part,maps[name][off//B:off//B+part//B],pattern(i,step,part))
    return d

def pending(f,raw,expected,part=B,multi=False):
    g,t,member,cur,_=head(f,raw);cs=sorted((c for i in range(D) if (c:=cert_fields(f,raw,i)) and c[0]>t))
    assert len(cs)==expected
    for c in cs:
        e,first,start,n,data,h,total,_=c;assert (e,first,start)==(t+1,member+1,cur);assert n==8 and data==8*part//B
        want=expected_member(f,part,(first-1)//8,multi)
        for ownerid,seq,off,length,ds,p in cert_payload(f,raw,c):assert want.pop((ownerid,off))==(seq,length,ds,p)
        assert not want;t=e;member=first+n-1;cur=start+total
    return member

def clean_directory(f,raw,count,part=B,multi=False,control=False,serial=False):
    _,t,m,cur,_=head(f,raw);assert m==count;cs=sorted(c for i in range(D) if (c:=cert_fields(f,raw,i)) is not None)
    assert all(c[0]<=t for c in cs)
    if count==0:assert not cs;return
    assert cs and cs[-1][0]==t and cs[-1][1]+cs[-1][3]-1==m and cs[-1][2]+cs[-1][6]==cur
    # Retired directory slots may reference overwritten payload. Decode only
    # extents still physically retained in last one pool, not stale history.
    checked=0
    for c in cs:
        if c[2]<max(0,cur-POOL):continue
        rows=cert_payload(f,raw,c);checked+=1
        if control:continue
        step=0 if serial else (c[1]-1)//8;want=expected_member(f,part,step,multi)
        for ownerid,seq,off,length,ds,p in rows:assert want.pop((ownerid,off))==(seq,length,ds,p)
    assert checked>0

def case(root,tag,mode=None):return read(root/tag/'volume.img'),(root/tag/((mode or tag)+'.log')).read_text()
def stats(s,count,part,pressure=False):
    h=re.search(r'RNTFS_REDO_EPOCH_QUEUE h1=(\d+) h2=(\d+) h3=(\d+) h4=(\d+) h5=(\d+) h6=(\d+) h7=(\d+) h8=(\d+) fallback=(\d+) terminal=(\d+) max_ready=(\d+) max_active=(\d+) ticket_waits=(\d+)',s);assert h;v=tuple(map(int,h.groups()));hist=v[:8];fall,term,ready,active,wait=v[8:]
    z=re.search(r'RNTFS_REDO_PACKED peak_epochs=(\d+) peak_members=(\d+) peak_payload=(\d+) epochs=(\d+) headers=(\d+) payload=(\d+) retires=(\d+)',s);assert z;pe,pm,pp,ep,headers,pay,retires=map(int,z.groups())
    assert sum((i+1)*x for i,x in enumerate(hist))==count and ep==sum(hist) and pay==headers+count*part//B and pe<=D and pm<=112 and pp<=POOL and not fall and ready<=16 and active<=16 and retires<=ep
    assert term>0 and wait>0 and active==16 if pressure else term==0
    return hist,(pe,pm,pp,ep,headers,pay,retires)
def normal(root,f,m):
    for tag,fix,want,count,part,multi in [('options',f,f[4],0,B,False),('clean',f,desired(f,15),128,B,False),('large',f,desired(f,7,part=4*B),64,4*B,False),('multi-clean',m,desired(m,15,multi=True),128,B,True),('serial',f,desired(f,0,n=1),1,B,False)]:
        raw,s=case(root,tag);assert 'REDO_PACKED_GUEST=PASS' in s;exact(fix,raw,want);clean_directory(fix,raw,count,part,multi,serial=tag=='serial');print(tag,'exact retained directory/payload',stats(s,count,part) if count else '')
    raw,s=case(root,'control');data=get(raw,f[2][NAMES[0]]);old=f[4][NAMES[0]];assert data in (pattern(0,0,B)+old[B:],pattern(1,0,B)+old[B:]);exact(f,raw,{NAMES[0]:data});clean_directory(f,raw,2,control=True);assert stats(s,2,B)[0]==(2,0,0,0,0,0,0,0)
def delayed(root,f,m):
    for tag,fix,multi in [('cut',f,False),('multi-cut',m,True)]:
        raw,s=case(root,tag);assert head(fix,raw)[2]==0 and pending(fix,raw,1,multi=multi)==8 and 'QUEUE_ALL_ACK=8' in s;exact(fix,raw,fix[4]);rec,s=case(root,tag+'-recovery','recover-multi-new' if multi else 'recover-new');assert head(fix,rec)[2]==8 and 'REDO_PACKED_GUEST=PASS' in s;exact(fix,rec,desired(fix,0,multi=multi))
    for label,valid in [('payload',False),('marker',False),('postflush',True),('worker',True),('tail',True),('pressure',False)]:
        tag=label+'-fail' if label!='pressure' else label;raw,s=case(root,tag);assert 'REDO_PACKED_CUT_READY' in s and head(f,raw)[2]==0;assert pending(f,raw,int(valid))==(8 if valid else 0)
        want=desired(f,0);actual={NAMES[0]:get(raw,f[2][NAMES[0]])};changed=0
        for i in range(32):
            a=f[4][NAMES[0]][i*B:(i+1)*B];b=want[NAMES[0]][i*B:(i+1)*B];v=actual[NAMES[0]][i*B:(i+1)*B];assert v in (a,b);changed+=v==b and a!=b
        exact(f,raw,actual)
        if label=='tail':assert changed==8
        elif label=='worker':assert changed==7
        else:assert changed==0
        if label=='pressure':assert 'QUEUE_ALL_EIO=24' in s;stats(s,0,B,True)
        elif label in ('worker','tail'):assert 'QUEUE_ALL_ACK=8' in s
        else:assert 'QUEUE_ALL_EIO=8' in s
        if label!='postflush':
            cfg=(root/tag/'fault.conf').read_text();sec=int(re.search(r'sector\s*=\s*"?(\d+)',cfg).group(1));assert re.search(fr'I/O error, dev vda, sector {sec} op 0x1:\(WRITE\)',s)
        else:
            t=s.split('QUEUE_TRACE_BEGIN',1)[1].split('QUEUE_TRACE_END',1)[0];ff=list(re.finditer(r'block_rq_complete: .*? F\w* .*?\[(-?\d+)\]',t));assert [x.group(1) for x in ff]==['0','-5'];expected=set(range(payload(f[1],0)//512,payload(f[1],0)//512+72));seen=set();certs=0
            for x in re.finditer(r'block_rq_complete: .*? W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t):
                sec,n,err=map(int,x.groups());
                if n==0:assert sec==0 and any(f.start()<x.start() and int(f.group(1))==err for f in ff);continue
                assert err==0
                if sec==marker(f[1],1)//512 and n==8:assert ff[0].start()<x.start()<ff[1].start();certs+=1
                else:r=set(range(sec,sec+n));assert not seen&r and r<=expected and x.start()<ff[0].start();seen|=r
            assert seen==expected and certs==1
        rec,s=case(root,label+'-recovery','recover-new' if valid else 'recover-old');assert 'REDO_PACKED_GUEST=PASS' in s and head(f,rec)[2]==(8 if valid else 0);exact(f,rec,want if valid else f[4]);print(label,'cert',valid,'new raw blocks',changed,'exact native recovery')
if __name__=='__main__':
    assert len(sys.argv)==2;r=Q/sys.argv[1];assert r.parent==Q and r.name.startswith('redo-packed-') and r.is_dir();f,m=fixture(S),fixture(M,True)
    if 'normal-suite-' in r.name:normal(r,f,m)
    else:assert 'delayed-suite-' in r.name;delayed(r,f,m)
    print('Independent packed raw/CRC/cursor/native evidence PASS')
