#!/usr/bin/env python3
"""Independent exact post-hardening joint partial/fusion and max no-fit proof.
Read only named regular synthetic guest images and pinned seed; no peer harness imports.
"""
from verify_packed_queue import *
from verify_packed_prepared import max_fixture,max_raw,max_expected
ROOT=P/'rust-ntfs-kernel-packed-final/tmp'
def suite(log,key):
    s=(ROOT/log).read_text();p=Path(re.search(r'^'+key+r' (\S+)',s,re.M).group(1));assert p.parent==ROOT;return p

def expected(f,step,multi=False,maxi=False):
    z={n:bytearray(b) for n,b in f[4].items()};want={};n=32 if maxi else 3
    for k in range(step+1):
        for i in range(8):
            name=NAMES[i//4] if multi else NAMES[0];lane=(i%4 if multi else i)*(32*B if maxi else SIZE//(4 if multi else 8));a=0 if k==0 else 7 if maxi else B-7;length=n*B if k==0 else n*B-17 if maxi else B+17;off=lane+a;z[name][off:off+length]=pattern(i,k,length);want[f[3][name][0],off]=(f[3][name][1],length,f[2][name][lane//B:lane//B+n],bytes(z[name][lane:lane+n*B]))
        if k<step:want={}
    return want,{n:bytes(b) for n,b in z.items()}
def partial_cert(f,raw,ep,step,multi=False,maxi=False):
    c=cert_fields(f,raw,(ep-1)%D)
    if c is None or c[0]!=ep:return False
    n=32 if maxi else 3;headers=2 if maxi else 1;total=n*8+headers;assert c[:7]==(ep,1+(ep-1)*8,(ep-1)*total,8,n*8,headers,total);base=f[1];h=b''.join(raw[payload(base,c[2]+j):payload(base,c[2]+j)+B] for j in range(headers));common(f,h,b'RNTFPH01');assert crc(h)==c[7] and struct.unpack_from('<QQQIIII',h,64)==c[:7] and not any(h[104:112]+h[120:128]);w,_=expected(f,step,multi,maxi);pos=128+8*40;cur=c[2]+headers;used=set()
    for i in range(8):
        at=128+i*40;own,seq,off,sz,blocks=struct.unpack_from('<QQQQI',h,at);assert blocks==n and not any(h[at+36:at+40]);s,length,ds,data=w.pop((own,off));assert (seq,sz)==(s,length) and (off+sz+B-1)//B-off//B==n
        for j,p in enumerate(ds):
            disk,chk=struct.unpack_from('<QI',h,pos);assert disk==p and p not in used and not any(h[pos+12:pos+16]);used.add(p);q=payload(base,cur);b=raw[q:q+B];assert b==data[j*B:(j+1)*B] and crc(b)==chk;cur+=1;pos+=16
    assert not w and not any(h[pos:]) and cur==c[2]+total;return True

def trace(f,s,expected_sets,status,label='FUSE_TRACE'):
    t=s.split(label+'_BEGIN',1)[1].split(label+'_END',1)[0];ff=list(re.finditer(r'block_rq_complete: .*? F\w* .*?\[(-?\d+)\]',t));assert [int(x.group(1)) for x in ff]==status;seen=[set() for _ in expected_sets]
    for x in re.finditer(r'block_rq_complete: .*? W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t):
        p,n,e=map(int,x.groups());
        if n==0:assert p==0 and any(q.start()<x.start() and int(q.group(1))==e for q in ff);continue
        phase=sum(q.start()<x.start() for q in ff);assert phase<len(seen) and e==0;ds=set(range(p,p+n));assert ds<=expected_sets[phase] and not seen[phase]&ds;seen[phase]|=ds
    assert seen==expected_sets;print('independent phase sectors',list(map(len,seen)),status)

def phase(f,multi=False,maxi=False):
    w,_=expected(f,0,multi,maxi);home=set()
    for _,_,ds,_ in w.values():
        for p in ds:home.update(range(p//512,p//512+8))
    base=f[1];total=258 if maxi else 25;p=payload(base,total)//512;pl=set(range(p,p+total*8));p=marker(base,2)//512;c=set(range(p,p+8));tail=set(range(base//512,base//512+8));return home,pl,tail,c

def main():
    r=suite('hardened-joint-delayed.log','FUSION_SUITE_DIR');mx=suite('hardened-joint-max.log','JOINT_MAX_ROOT');f,m=fixture(S),fixture(M,True)
    states=set()
    for tag in ('cut','multi-cut','home-fail','payload-fail','firstflush-fail','tail-fail','cert-fail','secondflush-fail'):
        mu=tag=='multi-cut';fix=m if mu else f;raw,s=case(r,tag);tail=head(fix,raw);assert tail[1:4] in ((0,0,0),(1,8,25)) and partial_cert(fix,raw,1,0,mu);valid=partial_cert(fix,raw,2,1,mu);_,prior=expected(fix,0,mu);_,new=expected(fix,1,mu);actual={n:get(raw,ds) for n,ds in fix[2].items()};changed=0
        for name,val in actual.items():
            for i in range(32):
                b=val[i*B:(i+1)*B];a=fix[4][name][i*B:(i+1)*B];v=prior[name][i*B:(i+1)*B];assert b in (a,v);changed+=b==v and a!=v
        exact(fix,raw,actual)
        if tag in ('cut','multi-cut'):assert valid and tail[2]==8 and changed==24 and 'FUSE_NEW_ACK=8' in s
        else:assert 'QUEUE_ALL_EIO=8' in s and 'FUSE_NEW_ACK=' not in s
        if tag in ('home-fail','payload-fail','firstflush-fail'):assert not valid and tail[2]==0
        else:assert changed==24
        if tag=='cert-fail':assert not valid
        if tag=='secondflush-fail':assert valid and tail[2]==8
        assert 'FUSE_PRIOR_ACK=8' in s;states.add((tail[2],valid));home,pl,th,c=phase(fix,mu)
        if tag in ('cut','multi-cut'):trace(fix,s,[home|pl,th|c],[0,0])
        elif tag=='firstflush-fail':trace(fix,s,[home|pl],[-5])
        elif tag=='secondflush-fail':trace(fix,s,[home|pl,th|c],[0,-5])
        else:
            cfg=(r/tag/'fault.conf').read_text();target=int(re.search(r'sector\s*=\s*"?(\d+)',cfg).group(1));t=s.split('FUSE_TRACE_BEGIN',1)[1].split('FUSE_TRACE_END',1)[0];assert any(int(x.group(1))<=target<int(x.group(1))+int(x.group(2)) and x.group(3)=='-5' for x in re.finditer(r'block_rq_complete: .*? W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t))
        rec,log=case(r,tag.removesuffix('-fail')+'-recover','recover-'+('multi-new' if mu else 'new' if valid else 'prior'));assert 'REDO_PACKED_GUEST=PASS' in log and head(fix,rec)[2]==(16 if valid else 8);exact(fix,rec,new if valid else prior);print(tag,'tail',tail[2],'new cert',valid,'prior HOME blocks',changed,'native exact')
    assert states=={(0,False),(8,False),(0,True),(8,True)};raw,s=case(r,'warm');_,new=expected(f,1);exact(f,raw,new);assert head(f,raw)[2]==16;warm=s.split('WARM_TRACE_BEGIN',1)[1].split('WARM_TRACE_END',1)[0];ff=re.search(r'block_rq_complete: .*? F\w* .*?\[0\]',warm);assert ff and all(ff.start()<x.start() for x in re.finditer(r'block_rq_complete: .*? W\w* \(\) (\d+) \+ [1-9]\d* .*?\[(-?\d+)\]',warm));print('warm selected frontier stable before home')
    z=max_fixture();raw,s=case(mx,'cut');assert head(z,raw)[1:4]==(1,8,258) and partial_cert(z,raw,2,1,True,True) and 'MAX_NO_FIT_ACK=8' in s and 'FUSE_PRIOR_ACK=8' in s and 'RNTFS_REDO_PACKED_FUSED_FIRST_RETIRE' not in s;_,prior=expected(z,0,True,True);_,new=expected(z,1,True,True);max_raw(z,raw,prior);home,pl,th,c=phase(z,True,True);trace(z,s,[home,th,pl,c],[0,0,0,0]);rec,log=case(mx,'recover');assert 'REDO_PACKED_GUEST=PASS' in log and head(z,rec)[1:4]==(2,16,516);max_raw(z,rec,new);print('max nofit exact full256 partial postimages and 4 ordered barriers/native')
    print('INDEPENDENT_HARDENED_JOINT_MAX_PASS')
if __name__=='__main__':main()
