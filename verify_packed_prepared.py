#!/usr/bin/env python3
"""Independent read-only review of prepared async fusion actual evidence."""
from verify_packed_fusion import want,check
from verify_packed_queue import *
ROOT=P/'rust-ntfs-kernel-packed-prepared/tmp';NORMAL=ROOT/'redo-packed-prepared-normal-suite-ui65zg59';DELAY=ROOT/'redo-packed-prepared-delayed-suite-s4cmp89t'
MAX=P/'rust-ntfs-kernel-epoch-bio-queue/tmp/redo-multibio-max-suite-r_lorg_7/prep/volume.img'

def check_stats(log,claims=None,declines=None,minwait=0):
    z={k:int(v) for k,v in re.findall(r'^PREP_(OFFERS|CLAIMS|FUSED|DECLINED|WAITS)=(\d+)$',log,re.M)}
    assert len(z)==5 and z['OFFERS']==z['CLAIMS']+z['DECLINED'] and z['FUSED']<=z['CLAIMS'] and z['WAITS']>=minwait
    if claims is not None:assert z['CLAIMS']==claims
    if declines is not None:assert z['DECLINED']==declines
    return z

def trace(f,s,epochs=2,multi=False,partial=False,error=False):
    t=s.split('PREP_TRACE_BEGIN',1)[1].split('PREP_TRACE_END',1)[0];ff=list(re.finditer(r'block_rq_complete: .*? F\w* .*?\[(-?\d+)\]',t));assert [int(x.group(1)) for x in ff]==[0]*(2*epochs-1)+([-5] if error else [0])
    n=1 if partial else 8;base=f[1];hx=set()
    for ds in ([f[2][NAMES[0]][:1]] if partial else [x[2] for x in expected_member(f,B,0,multi).values()]):
        for p in ds:hx.update(range(p//512,p//512+8))
    expected={('home',0):hx,('tail',0):set(range(base//512,base//512+8))}
    for ep in range(1,epochs+1):
        p=payload(base,(ep-1)*(n+1))//512;c=marker(base,ep)//512;expected['pool',ep]=set(range(p,p+(n+1)*8));expected['cert',ep]=set(range(c,c+8))
    seen={k:set() for k in expected}
    for x in re.finditer(r'block_rq_complete: .*? W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t):
        sec,k,err=map(int,x.groups())
        if k==0:assert sec==0 and any(p.start()<x.start() and int(p.group(1))==err for p in ff);continue
        assert err==0;sp=set(range(sec,sec+k));fits=[i for i,v in expected.items() if sp<=v];assert len(fits)==1;which=fits[0];assert not seen[which]&sp;seen[which]|=sp;typ,ep=which;at=x.start()
        if typ=='home':assert ff[1].start()<at<ff[-2].start()
        elif typ=='tail':assert ff[-2].start()<at<ff[-1].start()
        elif typ=='pool':assert at<ff[2*ep-2].start() and (ep==1 or at>ff[2*ep-3].start())
        else:assert ff[2*ep-2].start()<at<ff[2*ep-1].start()
    assert seen==expected;print('prepared independent exact trace',epochs,'epochs,',sum(map(len,seen.values())),'sectors,',[int(x.group(1)) for x in ff])

def max_fixture():
    r=read(MAX);assert hashlib.sha256(r).hexdigest()=='18964fde36dbcbc01981c2cdeb93c632c1eab07cd871904d6633b27e34870890';jr=runs(MAX,'/.rustntfs-journal');base=jr[0];assert jr==list(range(base,base+J,B)) and not any(r[base:base+J]);maps={n:runs(MAX,n) for n in NAMES};assert all(len(ds)==128 for ds in maps.values()) and len(set(sum(maps.values(),[])))==256;ids={n:owner(MAX,n) for n in NAMES};old={n:bytes((j*(17 if n==NAMES[0] else 23)+(9 if n==NAMES[0] else 89))%251+1 for j in range(128*B)) for n in NAMES};assert all(get(r,maps[n])==v for n,v in old.items());return r,base,maps,ids,old,owner(MAX,'/.rustntfs-journal')
def max_expected(f,step):
    w={};images={n:bytearray(b) for n,b in f[4].items()}
    for i in range(8):
        name=NAMES[i//4];off=i%4*32*B;ds=f[2][name][off//B:off//B+32];d=pattern(i,step,32*B);images[name][off:off+32*B]=d;w[f[3][name][0],off]=(f[3][name][1],32*B,ds,d)
    return w,{n:bytes(b) for n,b in images.items()}
def max_raw(f,r,expected):
    s=bytearray(f[0]);s[f[1]:f[1]+J]=r[f[1]:f[1]+J]
    for n,ds in f[2].items():
        for i,p in enumerate(ds):s[p:p+B]=expected[n][i*B:(i+1)*B]
    assert s==r

def max_cert(f,r,epoch,step):
    c=cert_fields(f,r,(epoch-1)%D);assert c[:7]==(epoch,8*(epoch-1)+1,258*(epoch-1),8,256,2,258);w,_=max_expected(f,step)
    for o,seq,off,len_,ds,b in cert_payload(f,r,c):assert w.pop((o,off))==(seq,len_,ds,b)
    assert not w

def main():
    f,m=fixture(S),fixture(M,True);r,s=case(NORMAL,'clean');assert 'REDO_PACKED_GUEST=PASS' in s;exact(f,r,desired(f,31));clean_directory(f,r,256);print('normal exact',check_stats(s))
    for tag,fix,mu,part,epochs in [('cut',f,False,False,2),('multi-cut',m,True,False,2),('single-cut',f,False,True,2),('suffix-cut',f,False,False,3)]:
        r,s=case(DELAY,tag);n=1 if part else 8;assert head(fix,r)[1:4]==(1,n,n+1);assert all(check(fix,r,ep,ep-1,mu,part) for ep in range(1,epochs+1));exact(fix,r,want(fix,0,mu,part));assert f'PREP_PRIOR_ACK={n}' in s and f'PREP_NEW_ACK={n}' in s
        if epochs==3:assert f'PREP_SUFFIX_ACK={n}' in s
        trace(fix,s,epochs,mu,part);rec,log=case(DELAY,tag+'-recover','recover-'+('multi-new' if mu else 'single-new' if part else 'suffix' if epochs==3 else 'new'));assert 'REDO_PACKED_GUEST=PASS' in log and head(fix,rec)[2]==epochs*n;exact(fix,rec,want(fix,epochs-1,mu,part));print(tag,'exact retained acknowledged suffix/native')
    for tag in ('close','timeout'):
        r,s=case(DELAY,tag);assert 'REDO_PACKED_GUEST=PASS' in s;exact(f,r,want(f,0));clean_directory(f,r,8);print(tag,check_stats(s,0,1))
    r,s=case(DELAY,'secondflush-fail');assert head(f,r)[2]==8 and check(f,r,1,0) and check(f,r,2,1) and 'QUEUE_ALL_EIO=8' in s;exact(f,r,want(f,0));assert check_stats(s,1)['FUSED']==0;trace(f,s,error=True);rec,log=case(DELAY,'secondflush-recover','recover-new');assert 'REDO_PACKED_GUEST=PASS' in log and head(f,rec)[2]==16;exact(f,rec,want(f,1))
    z=max_fixture();r,s=case(DELAY,'full-wait');assert 'REDO_PACKED_GUEST=PASS' in s and head(z,r)[1:4]==(2,16,516);max_cert(z,r,2,1);max_raw(z,r,max_expected(z,1)[1]);print('full maximum wait',check_stats(s,0,minwait=1))
    r,s=case(DELAY,'full-fail');assert head(z,r)[2]==0 and cert_fields(z,r,1) is None and 'QUEUE_ALL_EIO=8' in s;max_cert(z,r,1,0);old=z[4];prior=max_expected(z,0)[1];raw={n:get(r,ds) for n,ds in z[2].items()};nold=0;nnew=0
    for n,b in raw.items():
        for i in range(128):
            v=b[i*B:(i+1)*B];a=old[n][i*B:(i+1)*B];p=prior[n][i*B:(i+1)*B];assert v in (a,p);nold+=v==a and a!=p;nnew+=v==p and a!=p
    max_raw(z,r,raw);t=s.split('PREP_TRACE_BEGIN',1)[1].split('PREP_TRACE_END',1)[0];target=z[2][NAMES[0]][0]//512;assert any(int(x.group(1))<=target<int(x.group(1))+int(x.group(2)) and x.group(3)=='-5' for x in re.finditer(r'block_rq_complete: .*? W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t));assert check_stats(s,0,minwait=1)['FUSED']==0;rec,log=case(DELAY,'full-fail-recover','recover-max-prior');assert 'REDO_PACKED_GUEST=PASS' in log and head(z,rec)[2]==8;max_raw(z,rec,prior);print('max HOME old/new changed',nold,nnew,'native exact')
    print('INDEPENDENT_PREPARED_ASYNC_PASS')
if __name__=='__main__':main()
