#!/usr/bin/env python3
"""Independent read-only raw and block trace proof of pool-batch prototype."""
from verify_packed_queue import *
from verify_packed_prepared import max_fixture,max_raw,max_expected
R=P/'rust-ntfs-kernel-packed-payload-batch/tmp';N=R/'redo-packed-pool-normal-suite-8ffxg7s9';DLY=R/'redo-packed-pool-delayed-suite-n2e8mit5'
def want(f,step,geom):
    if geom=='max':return max_expected(f,step)
    n=8 if geom=='wide' else 1;part=32*B//n;exp={};data=bytearray(f[4][NAMES[0]])
    for i in range(n):
        off=i*part;b=pattern(i,step,part);data[off:off+part]=b;exp[(f[3][NAMES[0]][0],off)]=(f[3][NAMES[0]][1],part,f[2][NAMES[0]][off//B:(off+part)//B],b)
    return exp,{NAMES[0]:bytes(data)}
def cert(f,r,ep,step,geom):
    c=cert_fields(f,r,(ep-1)%D);n=1 if geom=='serial' else 8;data=256 if geom=='max' else 32;h=2 if geom=='max' else 1
    if c is None or c[0]!=ep:return False
    assert c[:7]==(ep,1+(ep-1)*n,(ep-1)*(data+h),n,data,h,data+h);w,_=want(f,step,geom)
    for o,seq,off,l,ds,b in cert_payload(f,r,c):assert w.pop((o,off))==(seq,l,ds,b)
    assert not w;return True
def trace(f,s,ep,total,kind,sector=None):
    t=s.split('POOL_TRACE_BEGIN',1)[1].split('POOL_TRACE_END',1)[0];ff=list(re.finditer(r'block_rq_complete: .*? F\w* .*?\[(-?\d+)\]',t));expected=set()
    for i in range(total):p=payload(f[1],(ep-1)*total+i)//512;expected.update(range(p,p+8))
    p=marker(f[1],ep)//512;mk=set(range(p,p+8));st=[int(x.group(1)) for x in ff];assert st==([] if kind=='fail' else [0,-5] if kind=='postflush' else [0,0]);one=set();two=set();errors=[];first=None
    for x in re.finditer(r'block_rq_complete: .*? W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t):
        p,n,e=map(int,x.groups())
        if n==0:assert p==0 and any(q.start()<x.start() and int(q.group(1))==e for q in ff);continue
        if first is None:first=x.start()
        q=set(range(p,p+n));target=one if not ff or x.start()<ff[0].start() else two;assert not target&q and q<=(expected if target is one else mk);target|=q
        if e:errors.append((p,n,e))
    assert one==expected and two==(set() if kind=='fail' else mk)
    if kind=='fail':assert any(p<=sector<p+n and e==-5 for p,n,e in errors)
    else:assert not errors
    issued=set();before=set()
    for x in re.finditer(r'block_rq_issue: .*? W\w* \d+ \(\) (\d+) \+ (\d+) ',t):
        p,n=map(int,x.groups());q=set(range(p,p+n))
        if q<=expected:issued|=q;before|=q if x.start()<first else set()
    assert issued==expected
    if kind!='fail':assert before==expected
    print('pool',ep,total,'sectors before first completion',len(before),'flush',st,'errors',errors)
def main():
    f=fixture(S);z=max_fixture();r,s=case(N,'normal');assert head(f,r)[2]==18 and cert(f,r,18,17,'serial') and 'POOL_CALLS=18' in s and 'POOL_WRAPS=2' in s;exact(f,r,want(f,17,'serial')[1])
    for geom,fix,total in [('wide',f,33),('max',z,258)]:
        r,s=case(DLY,geom+'-cut');assert head(fix,r)[2]==0 and cert(fix,r,1,0,geom) and 'POOL_ACK=8' in s;(max_raw if geom=='max' else exact)(fix,r,fix[4]);trace(fix,s,1,total,'cut');r,s=case(DLY,geom+'-recover','recover-'+geom+'-new');assert head(fix,r)[2]==8 and 'REDO_PACKED_GUEST=PASS' in s;(max_raw if geom=='max' else exact)(fix,r,want(fix,0,geom)[1])
    r,s=case(DLY,'max-fail');assert head(z,r)[2]==0 and not cert(z,r,1,0,'max') and 'QUEUE_ALL_EIO=8' in s;max_raw(z,r,z[4]);trace(z,s,1,258,'fail',payload(z[1],128)//512);r,s=case(DLY,'max-fail-recover','recover-max-old');assert head(z,r)[2]==0;max_raw(z,r,z[4]);prior=want(f,6,'serial')[1];new=want(f,7,'serial')[1]
    for tag,kind,valid in [('wrap-cut','cut',True),('wrap-fail','fail',False),('wrap-postflush','postflush',True)]:
        r,s=case(DLY,tag);assert head(f,r)[1:4]==(7,7,231) and cert(f,r,8,7,'serial')==valid;exact(f,r,prior);trace(f,s,8,33,kind,payload(f[1],258)//512);rec='wrap-recover-control' if tag=='wrap-cut' else tag+'-recover';r,s=case(DLY,rec,'recover-wrap-'+('new' if valid else 'prior'));assert head(f,r)[2]==(8 if valid else 7) and 'REDO_PACKED_GUEST=PASS' in s;exact(f,r,new if valid else prior)
    assert hashlib.sha256((DLY/'wrap-recover-control/root/rust_ntfs.ko').read_bytes()).hexdigest()=='231d05cebe07f0052ae1c02e9077b1e90750b4859749e3350cb2ced63c044632';print('INDEPENDENT_POOL_BATCH_PASS')
if __name__=='__main__':main()
