#!/usr/bin/env python3
"""Independent literal parser for actual packed shadow v2 regular synthetic evidence.
Only raw bytes/native seed metadata, no peer harness or driver imports. This
verifies actual encoded selected tails, required certificate fingerprints,
absolute live chain, exact owner/sequence/rounded plans and each postimage CRC.
"""
from verify_packed_queue import *
from verify_packed_prepared import max_fixture,max_raw,max_expected
D=14;POOL=258

def common2(f,b,magic):
    seed,base,_,_,_,anchor=f
    assert b[:8]==magic and num(b,8,'<I')==2 and not any(b[12:16])
    assert tuple(num(b,p) for p in (16,24,32,40,48))==(base,J,num(seed,40)*num(seed,11,'<H'),num(seed,72),anchor[0])
    assert num(b,56,'<H')==anchor[1] and not any(b[58:64]) and struct.unpack_from('<II',b,112)==(D,POOL)
def isseal(b):return len(b)==B and crc(b[:B-4])==num(b,B-4,'<I')
def movement(old,new,maxe=D):
    e,m,p=(b-a for a,b in zip(old,new));assert 1<=e<=maxe and e<=m<=8*e and m+e<=p<=min(POOL,32*m+2*e);return e,m,p

def scan_tails(f,raw):
    base=f[1];ts=[]
    for i in (0,1):
        b=raw[base+i*B:base+(i+1)*B]
        if not isseal(b):continue
        common2(f,b,b'RNTFPT02');g,e,m,p=struct.unpack_from('<QQQQ',b,64);re_,rm,rp=struct.unpack_from('<QQQ',b,120);fps=struct.unpack_from('<14I',b,144);assert (g-1)%2==i and g>0 and e<=m<=8*e and m+e<=p<=32*m+2*e and not any(b[96:112]+b[200:B-4])
        if re_==0:assert rm==rp==0 and not any(fps);n=0
        else:
            assert e>0;n,_,_=movement((e,m,p),(re_,rm,rp),D-1);assert not any(fps[n:])
        ts.append((g,e,m,p,i,(re_,rm,rp),fps[:n]))
    assert ts;ts.sort();new=ts[-1];old=ts[0] if len(ts)==2 else None
    if old:
        assert new[0]==old[0]+1
        if new[1]==old[1]:assert (old[0],new[0],new[1:4],old[1:4],old[5],new[5])==(1,2,(0,0,0),(0,0,0),(0,0,0),(0,0,0))
        else:movement(old[1:4],new[1:4]);
        if new[5][0]:movement(old[1:4],new[5])
        if old[5][0]>new[1]:
            assert new[5][0]>=old[5][0];drop=new[1]-old[1];remain=old[5][0]-new[1];assert new[6][:remain]==old[6][drop:]
            if new[5][0]==old[5][0]:assert new[5]==old[5]
    return new,old

def cert2(f,raw,slot):
    base=f[1];b=raw[base+(2+slot)*B:base+(3+slot)*B]
    if not isseal(b):return None
    common2(f,b,b'RNTFPC02');e,first,start,n,d,h,total=struct.unpack_from('<QQQIIII',b,64);assert e>0 and (e-1)%D==slot and first>0 and 1<=n<=8 and n<=d<=32*n and h==(128+40*n+16*d+B-1)//B and h+d==total<=POOL and not any(b[108:112]+b[120:B-4]);return e,first,start,n,d,h,total,num(b,104,'<I'),num(b,B-4,'<I')
def cert_data2(f,raw,c):
    base=f[1];e,first,start,n,d,h,total,hcrc,seal=c;hbytes=b''.join(raw[payload(base,start+i):payload(base,start+i)+B] for i in range(h));assert crc(hbytes)==hcrc;common2(f,hbytes,b'RNTFPH02');assert struct.unpack_from('<QQQIIII',hbytes,64)==c[:7] and not any(hbytes[104:112]+hbytes[120:128]);pos=128+40*n;cursor=start+h;rows=[];seen=set();byid={o:(name,seq) for name,(o,seq) in f[3].items()}
    for i in range(n):
        at=128+40*i;o,seq,off,l,count=struct.unpack_from('<QQQQI',hbytes,at);name,expected_seq=byid[o];assert seq==expected_seq and 0<l<=32*B and 1<=count<=32 and off+l<=len(f[2][name])*B and (off+l+B-1)//B-off//B==count and not any(hbytes[at+36:at+40]);ds=[];data=[];plan=f[2][name][off//B:off//B+count];assert len(plan)==count
        for target in plan:
            p,checksum=struct.unpack_from('<QI',hbytes,pos);assert p==target and p not in seen and not any(hbytes[pos+12:pos+16]);seen.add(p);ds.append(p);b=raw[payload(base,cursor):payload(base,cursor)+B];assert crc(b)==checksum;data.append(b);pos+=16;cursor+=1
        rows.append((o,seq,off,l,ds,b''.join(data)))
    assert cursor==start+total and not any(hbytes[pos:]);return rows

def chain(f,raw):
    t,old=scan_tails(f,raw);certs=sorted(c for i in range(D) if (c:=cert2(f,raw,i)) is not None);pending=[];e,m,p=t[1:4]
    for c in certs:
        if c[0]==e:assert c[1]+c[3]-1==m and c[2]+c[6]==p
        elif c[0]<e:assert c[1]+c[3]-1<m and c[2]+c[6]<p
        else:pending.append(c)
    ee,mm,pp=e,m,p;out=[]
    for c in pending:
        assert c[:3]==(ee+1,mm+1,pp) and c[0]<=e+D and c[2]+c[6]<=p+POOL;ee=c[0];mm=c[1]+c[3]-1;pp=c[2]+c[6]
        if c[0]<=t[5][0]:assert c[8]==t[6][c[0]-e-1]
        if c[0]==t[5][0]:assert (mm,pp)==t[5][1:]
        if old and c[0]==old[5][0] and c[0]>e:assert (mm,pp)==old[5][1:]
        out.append((c,cert_data2(f,raw,c)))
    assert ee>=t[5][0]
    return t,(ee,mm,pp),out

def geometry(i,step,partial=False,multi=False,wide=False,disjoint=False):
    n=NAMES[1] if multi and i>=4 else NAMES[0];lane=(i%4)*(SIZE//4) if multi else i*(SIZE//8)
    if disjoint:lane=(step*8+i)*B
    if partial:return n,lane+(0 if step<2 else B-7),3*B if step<2 else B+17
    return n,lane,4*B if wide else B

def want(f,steps,partial=False,multi=False,wide=False,disjoint=False):
    data={n:bytearray(b) for n,b in f[4].items()}
    for step in range(steps):
        for i in range(8):
            n,off,l=geometry(i,step,partial,multi,wide,disjoint);data[n][off:off+l]=pattern(i,step,l)
    return {n:bytes(b) for n,b in data.items()}
def expected_cert(f,raw,ep,step,partial=False,multi=False,wide=False):
    c=cert2(f,raw,(ep-1)%D)
    if c is None or c[0]!=ep:return False
    n=24 if partial else 32 if wide else 8;stride=n+1;assert c[:7]==(ep,1+(ep-1)*8,(ep-1)*stride,8,n,1,stride)
    desired=want(f,step+1,partial,multi,wide);expected={}
    for i in range(8):
        name,off,l=geometry(i,step,partial,multi,wide);o,seq=f[3][name];lo=off//B;count=(off+l+B-1)//B-lo;ds=f[2][name][lo:lo+count];expected[o,off]=(seq,l,ds,desired[name][lo*B:(lo+count)*B])
    for o,seq,off,l,ds,data in cert_data2(f,raw,c):assert expected.pop((o,off))==(seq,l,ds,data)
    assert not expected;return True

def recovered(f,r,s,steps,partial=False,multi=False,wide=False,disjoint=False):
    t,h,pending=chain(f,r);assert not pending and t[5]==(0,0,0) and t[2]==steps*8 and 'REDO_PACKED_GUEST=PASS' in s;exact(f,r,want(f,steps,partial,multi,wide,disjoint));return t

def sectors(p,n=1):return set(range(p//512,p//512+n*8))
def phase_exact(s,label,sets,flushes,error=None):
    t=s.split(label+'_BEGIN',1)[1].split(label+'_END',1)[0];ff=list(re.finditer(r'block_rq_complete: .*? F\w* .*?\[(-?\d+)\]',t));assert [int(x.group(1)) for x in ff]==flushes;seen=[set() for _ in sets];errors=[]
    for x in re.finditer(r'block_rq_complete: .*? W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t):
        sec,n,e=map(int,x.groups())
        if n==0:assert sec==0 and any(q.start()<x.start() and int(q.group(1))==e for q in ff);continue
        i=sum(q.start()<x.start() for q in ff);assert i<len(seen);sp=set(range(sec,sec+n));assert not seen[i]&sp and sp<=sets[i];seen[i]|=sp
        if e:errors.append((sec,n,e))
    assert seen==sets
    if error is None:assert not errors
    else:assert any(sec<=error<sec+n and e==-5 for sec,n,e in errors)
    print('independent trace',label,list(map(len,seen)),flushes,errors)
def no_positive_writes(s,label):
    t=s.split(label+'_BEGIN',1)[1].split(label+'_END',1)[0];assert not re.search(r'block_rq_complete: .*? W\w* \(\) \d+ \+ [1-9]\d*',t)
def warm(s):
    t=s.split('WARM_TRACE_BEGIN',1)[1].split('WARM_TRACE_END',1)[0];ff=re.search(r'block_rq_complete: .*? F\w* .*?\[0\]',t);writes=list(re.finditer(r'block_rq_complete: .*? W\w* \(\) \d+ \+ [1-9]\d*',t));assert ff and writes and all(ff.start()<x.start() for x in writes)

def normal(root):
    f=fixture(S)
    for tag,part,wide in [('options',False,False),('clean',False,False),('clean-fused',False,True),('clean-wide',False,True),('clean-partial',True,False)]:
        r,s=case(root,tag);t=recovered(f,r,s,0 if tag=='options' else 32,part,wide=wide);stats=re.search(r'SHADOW_RETIRES=(\d+)\s+SHADOW_BLOCKS=(\d+)\s+SHADOW_FUSIONS=(\d+)',s);assert stats;retires,blocks,fuses=map(int,stats.groups());assert 0<=fuses<=retires
        if tag=='options':assert retires==blocks==fuses==0
        else:assert retires>0 and blocks>0 and (fuses>0 if tag=='clean-fused' else fuses==0)
        print(tag,t,stats.groups())
    v1=P/'rust-ntfs-kernel-packed-payload-batch/tmp/redo-packed-pool-normal-suite-8ffxg7s9/options/volume.img';r,s=case(root,'v1-refused-by-v2','reject-v1');assert r==read(v1);no_positive_writes(s,'REFUSE_TRACE');r,s=case(root,'v2-refused-by-v1','reject-v2');assert r==read(root/'options/volume.img');no_positive_writes(s,'REFUSE_TRACE');print('INDEPENDENT_SHADOW_NORMAL_V2_PASS')

def delayed(root):
    f,m=fixture(S),fixture(M,True);base=f[1];tp=sectors(base);pl2=sectors(payload(base,9),9);c2=sectors(marker(base,2));pl3=sectors(payload(base,18),9);c3=sectors(marker(base,3))
    r,s=case(root,'stand-cut');t,h,pending=chain(f,r);assert t[1:4]==(1,8,9) and t[5]==(2,16,18) and h==(2,16,18) and len(pending)==1 and 'SHADOW_SECOND_ACK=8' in s and expected_cert(f,r,1,0) and expected_cert(f,r,2,1);exact(f,r,f[4]);phase_exact(s,'SHADOW_TRACE',[pl2,c2,tp],[0,0,0]);rec,log=case(root,'stand-recover','recover-two');recovered(f,rec,log,2)
    for name,p in [('cert',marker(base,2)),('header',payload(base,9)),('data',payload(base,10))]:
        broken,s=case(root,'required-'+name,'reject-required');expected=bytearray(r);expected[p]^=1;assert broken==expected;no_positive_writes(s,'REFUSE_TRACE');
        try:chain(f,broken)
        except AssertionError:pass
        else:raise AssertionError('required '+name+' not refused by literal parser')
        print('required '+name+' raw exact refusal before writes')
    for name in ('stand-tail-fail','stand-flush-fail'):
        raw,s=case(root,name);t,h,pending=chain(f,raw);assert t[1:4] in ((0,0,0),(1,8,9)) and t[5] in ((0,0,0),(2,16,18)) and h==(2,16,18) and expected_cert(f,raw,1,0) and expected_cert(f,raw,2,1) and 'SHADOW_WRITE_ACK=8' in s;exact(f,raw,f[4]);phase_exact(s,'SHADOW_TRACE',[pl2,c2,tp],[0,0] if name=='stand-tail-fail' else [0,0,-5],base//512 if name=='stand-tail-fail' else None);rec,log=case(root,name+'-recover','recover-two');recovered(f,rec,log,2)
    raw,s=case(root,'stand-warm');recovered(f,raw,s,2);phase_exact(s,'SHADOW_TRACE',[pl2,c2,tp],[0,0,-5]);warm(s)
    for tag,fix,mu,part in [('fused-cut',f,False,False),('fused-multi-cut',m,True,False),('fused-partial-cut',f,False,True),('fused-multi-partial-cut',m,True,True)]:
        raw,s=case(root,tag);t,h,pending=chain(fix,raw);b=fix[1];stride=25 if part else 9;assert t[1:4]==(1,8,stride) and t[5]==(2,16,2*stride) and h==(3,24,3*stride) and len(pending)==2 and 'SHADOW_THIRD_ACK=8' in s and all(expected_cert(fix,raw,i+1,i,part,mu) for i in range(3));exact(fix,raw,fix[4]);phase_exact(s,'SHADOW_TRACE',[sectors(payload(b,2*stride),stride),sectors(b)|sectors(marker(b,3))],[0,0]);mode='recover-'+('multi-' if mu else '')+('partial-' if part else '')+'three';rec,log=case(root,tag+'-recover',mode);recovered(fix,rec,log,3,part,mu)
    outcomes=set()
    for label in ('payload','firstflush','tail','cert','secondflush'):
        name='fused-'+label+'-fail';raw,s=case(root,name);t,h,pending=chain(f,raw);assert t[1:4] in ((0,0,0),(1,8,9)) and t[5] in ((0,0,0),(2,16,18)) and expected_cert(f,raw,1,0) and expected_cert(f,raw,2,1);valid=expected_cert(f,raw,3,2);assert h==(3,24,27) if valid else h==(2,16,18);assert 'QUEUE_ALL_EIO=8' in s and 'SHADOW_THIRD_ACK=' not in s;exact(f,raw,f[4]);outcomes.add((t[2],valid))
        if label=='payload':assert not valid and t[1]==0;phase_exact(s,'SHADOW_TRACE',[pl3],[],payload(base,18)//512)
        elif label=='firstflush':assert not valid and t[1]==0;phase_exact(s,'SHADOW_TRACE',[pl3],[-5])
        elif label in ('tail','cert'):phase_exact(s,'SHADOW_TRACE',[pl3,tp|c3],[0],base//512 if label=='tail' else marker(base,3)//512)
        else:assert valid and t[1]==1;phase_exact(s,'SHADOW_TRACE',[pl3,tp|c3],[0,-5])
        rec,log=case(root,name+'-recover','recover-three' if valid else 'recover-two');recovered(f,rec,log,3 if valid else 2);print(name,'tail',t[2],'valid new cert',valid,'native exact')
    print('actual four-state observed',outcomes)
    raw,s=case(root,'fused-warm');recovered(f,raw,s,3);phase_exact(s,'SHADOW_TRACE',[pl3,tp|c3],[0,-5]);warm(s)
    raw,s=case(root,'disjoint');recovered(f,raw,s,4,disjoint=True);assert 'SHADOW_RETIRES=0' in s;home=set()
    for p in f[2][NAMES[0]][:16]:home|=sectors(p)
    phase_exact(s,'DISJOINT_TRACE',[pl2,c2,home,tp],[0,0,0,0]);
    raw,s=case(root,'wrap');t,h,pending=chain(f,raw);assert t[1:4]==(38,304,342) and t[5]==(39,312,351) and h==(40,320,360) and len(pending)==2 and expected_cert(f,raw,39,38) and expected_cert(f,raw,40,39) and 'SHADOW_WRAP_ACK=320' in s;exact(f,raw,f[4]);rec,log=case(root,'wrap-recover','recover-wrap');recovered(f,rec,log,40);print('INDEPENDENT_SHADOW_DELAYED_V2_PASS')

def max_case(root):
    # Independent exact 256 postimages, including partial edges after
    # a full old epoch; shadow cannot free it because draft isn't durable.
    f=max_fixture();base=f[1]
    raw,s=case(root,'options');t,h,pending=chain(f,raw);assert h==(0,0,0) and not pending;max_raw(f,raw,f[4])
    prior=max_expected(f,0)[1]
    desired={n:bytearray(b) for n,b in prior.items()};expected={}
    for i in range(8):
        name=NAMES[i//4];lane=i%4*32*B;off=lane+7;length=32*B-17
        desired[name][off:off+length]=pattern(i,1,length)
        o,seq=f[3][name];expected[o,off]=(seq,length,f[2][name][lane//B:lane//B+32],bytes(desired[name][lane:lane+32*B]))
    desired={n:bytes(b) for n,b in desired.items()}
    raw,s=case(root,'cut');t,h,pending=chain(f,raw)
    assert t[1:4]==(1,8,258) and t[5]==(0,0,0) and h==(2,16,516) and len(pending)==1
    assert 'FUSE_PRIOR_ACK=8' in s and 'MAX_NO_FIT_ACK=8' in s
    assert not any(x in s for x in ('RNTFS_REDO_PACKED_FUSED_FIRST_RETIRE','RNTFS_REDO_PACKED_SHADOW_FIRST_RETIRE','RNTFS_REDO_PACKED_SHADOW_FUSED_FIRST_RETIRE'))
    c,rows=pending[0];assert c[:7]==(2,9,258,8,256,2,258)
    for o,seq,off,l,ds,data in rows:assert expected.pop((o,off))==(seq,l,ds,data)
    assert not expected;max_raw(f,raw,prior)
    home=set()
    for ds in f[2].values():
        for p in ds:home|=sectors(p)
    # This guest uses the joint max trace, not the standalone shadow trace.
    label='FUSE_TRACE' if 'FUSE_TRACE_BEGIN' in s else 'MAX_TRACE' if 'MAX_TRACE_BEGIN' in s else 'SHADOW_TRACE'
    phase_exact(s,label,[home,sectors(base),sectors(payload(base,258),258),sectors(marker(base,2))],[0]*4)
    raw,s=case(root,'recover');t,h,pending=chain(f,raw);assert t[1:4]==(2,16,516) and t[5]==(0,0,0) and not pending and 'REDO_PACKED_GUEST=PASS' in s
    max_raw(f,raw,desired)
    print('INDEPENDENT_SHADOW_MAX_NO_FIT_PASS',root)

def module_sha(p):
    info=p.lstat();assert stat.S_ISREG(info.st_mode) and info.st_nlink==1
    return hashlib.sha256(p.read_bytes()).hexdigest()

def crc_compat(root,cpu_root,new_sha,old_sha='3c794739fef7e72d330a7bd9f5e585ea35c12e95e3424d282d11ff58c7f04e82'):
    f=fixture(S)
    for tag,sha in [('old-cut-new-recover',new_sha),('new-cut-old-recover',old_sha)]:
        raw,s=case(root,tag,'recover');recovered(f,raw,s,3,True)
        assert module_sha(root/tag/'root'/'rust_ntfs.ko')==sha
        # Recovery guest doesn't dump kmsg; exact loaded module bytes are
        # the evidence here. CPU cut below does emit the actual flag.
        assert (b'RNTFS_PACKED_NATIVE_CRC32C' in (root/tag/'root'/'rust_ntfs.ko').read_bytes())==(tag=='old-cut-new-recover')
    raw,s=case(cpu_root,'accelerated-cut','cut');t,h,pending=chain(f,raw)
    assert 'RNTFS_PACKED_NATIVE_CRC32C flags=4 optimized=1' in s and t[1:4]==(1,8,25) and t[5]==(2,16,50) and h==(3,24,75)
    assert all(expected_cert(f,raw,i+1,i,True) for i in range(3));exact(f,raw,f[4])
    phase_exact(s,'SHADOW_TRACE',[sectors(payload(f[1],50),25),sectors(f[1])|sectors(marker(f[1],3))],[0,0])
    raw,s=case(cpu_root,'software-recover','recover');recovered(f,raw,s,3,True)
    assert module_sha(cpu_root/'software-recover'/'root'/'rust_ntfs.ko')==old_sha
    assert 'RNTFS_PACKED_NATIVE_CRC32C' not in s
    print('INDEPENDENT_SHADOW_NATIVE_CRC_WIRE_AND_DISPATCH_PASS',root,cpu_root)

def async_shadow(normal_root,delayed_root):
    # Independent literal raw proof (no peer harness imports).
    f=fixture(S);base=f[1]
    raw,s=case(normal_root,'options','async-options');recovered(f,raw,s,0)
    for tag,part,wide in [('async-clean',False,False),('async-clean-wide',False,True),('async-clean-partial',True,False)]:
        raw,s=case(normal_root,tag);recovered(f,raw,s,32,part,wide=wide)
        m=re.search(r'ASYNC_CAPTURES=(\d+)\s+ASYNC_RETIRES=(\d+)\s+ASYNC_FALLBACKS=(\d+)\s+ASYNC_PROOF_ACKS=(\d+)',s);assert m
        cap,ret,fall,ack=map(int,m.groups());assert cap==ret+fall;print(tag,cap,ret,fall,ack)
    sets=[sectors(payload(base,9),9),sectors(marker(base,2)),sectors(payload(base,18),9),sectors(marker(base,3)),sectors(base)]
    def overlap(s):
        assert 'SHADOW_ASYNC_THIRD_ACK=8' in s and 'KMSG: RNTFS_REDO_PACKED_SHADOW_ASYNC_FIRST_ACK' in s and 'KMSG: RNTFS_TEST_PACKED_SHADOW_ASYNC_CAPTURE' in s
    raw,s=case(delayed_root,'cut','async-cut');overlap(s);t,h,pending=chain(f,raw)
    assert t[1:4]==(1,8,9) and t[5]==(2,16,18) and h==(3,24,27) and len(pending)==2
    assert all(expected_cert(f,raw,i+1,i) for i in range(3));exact(f,raw,f[4]);phase_exact(s,'ASYNC_TRACE',sets,[0]*5)
    rec,log=case(delayed_root,'cut-recover','recover-three');recovered(f,rec,log,3)
    raw,s=case(delayed_root,'tail-fail','async-tail-fail');overlap(s);t,h,pending=chain(f,raw)
    assert t[1:4]==(0,0,0) and t[5]==(0,0,0) and h==(3,24,27) and len(pending)==3
    assert all(expected_cert(f,raw,i+1,i) for i in range(3));exact(f,raw,f[4]);phase_exact(s,'ASYNC_TRACE',sets,[0]*4,base//512)
    rec,log=case(delayed_root,'tail-fail-recover','recover-three');recovered(f,rec,log,3)
    raw,s=case(delayed_root,'warm','async-warm');overlap(s);recovered(f,raw,s,3);phase_exact(s,'ASYNC_TRACE',sets,[0,0,0,0,-5]);warm(s)
    raw,s=case(delayed_root,'disjoint','async-disjoint');recovered(f,raw,s,4,disjoint=True)
    assert 'SHADOW_RETIRES=0' in s
    home=set()
    for p in f[2][NAMES[0]][:16]:home|=sectors(p)
    phase_exact(s,'DISJOINT_TRACE',sets[:2]+[home,sectors(base)],[0]*4)
    print('INDEPENDENT_OFFLOCK_SHADOW_ALL_PASS',normal_root,delayed_root)

if __name__=='__main__':
    assert len(sys.argv)==2;root=P/'rust-ntfs-kernel-packed-shadow/tmp'/sys.argv[1];assert root.parent==P/'rust-ntfs-kernel-packed-shadow/tmp' and root.name.startswith('redo-packed-shadow-')
    if 'normal-suite-' in root.name:normal(root)
    else:assert 'delayed-suite-' in root.name;delayed(root)
