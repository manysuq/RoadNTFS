#!/usr/bin/env python3
"""Independent physical verifier of retained fusion QEMU evidence. Read only."""
import re,struct
from verify_packed_queue import *
ROOT=P/'rust-ntfs-kernel-packed-fusion/tmp';NORMAL=ROOT/'redo-packed-fuse-normal-suite-hoihsn2w';DELAY=ROOT/'redo-packed-fuse-delayed-suite-p0qltgya'

def want(f,step,multi=False,partial=False):
    if not partial:return desired(f,step,multi=multi)
    x=bytearray(f[4][NAMES[0]]);x[17:529]=pattern(0,step,512);return {NAMES[0]:bytes(x)}

def check(f,raw,epoch,step,multi=False,partial=False):
    c=cert_fields(f,raw,(epoch-1)%D)
    if c is None or c[0]!=epoch:return False
    n=1 if partial else 8;stride=n+1;assert c[:7]==(epoch,1+(epoch-1)*n,(epoch-1)*stride,n,n,1,stride)
    if not partial:
        w=expected_member(f,B,step,multi)
        for ownerid,seq,off,length,ds,d in cert_payload(f,raw,c):assert w.pop((ownerid,off))==(seq,length,ds,d)
        assert not w
    else:
        base=f[1];h=raw[payload(base,c[2]):payload(base,c[2])+B];common(f,h,b'RNTFPH01');assert crc(h)==c[7] and struct.unpack_from('<QQQIIII',h,64)==c[:7] and not any(h[104:112]+h[120:128]);ownerid,seq,off,length,count=struct.unpack_from('<QQQQI',h,128);assert (ownerid,seq)==f[3][NAMES[0]] and (off,length,count)==(17,512,1) and not any(h[164:168]);target,checksum=struct.unpack_from('<QI',h,168);assert target==f[2][NAMES[0]][0] and not any(h[180:]);d=raw[payload(base,c[2]+1):payload(base,c[2]+1)+B];assert crc(d)==checksum and d==want(f,step,partial=True)[NAMES[0]][:B]
    return True

def trace(s,f,label,multi=False,partial=False):
    text=s.split('FUSE_TRACE_BEGIN',1)[1].split('FUSE_TRACE_END',1)[0];fs=list(re.finditer(r'block_rq_complete: .*? F\w* .*?\[(-?\d+)\]',text));status=[int(x.group(1)) for x in fs];n=1 if partial else 8;base=f[1];home=set();expected=expected_member(f,B,0,multi) if not partial else {(0,0):(0,0,f[2][NAMES[0]][:1],b'')}
    for _,_,ds,_ in expected.values():
        for p in ds:home.update(range(p//512,p//512+8))
    p=payload(base,n+1)//512;first_expected=home|set(range(p,p+(n+1)*8));p=marker(base,2)//512;second_expected=set(range(base//512,base//512+8))|set(range(p,p+8));first=set();second=set();errors=[]
    for m in re.finditer(r'block_rq_complete: .*? W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',text):
        sec,k,err=map(int,m.groups());
        if k==0:assert sec==0 and any(x.start()<m.start() and int(x.group(1))==err for x in fs);continue
        covered=set(range(sec,sec+k));bucket=first if not fs or m.start()<fs[0].start() else second;allowed=first_expected if bucket is first else second_expected
        assert covered<=allowed and not covered&bucket;bucket|=covered
        if err:errors.append((sec,k,err))
    if label in ('cut','firstflush','secondflush'):
        assert status=={'cut':[0,0],'firstflush':[-5],'secondflush':[0,-5]}[label] and not errors and first==first_expected and second==(set() if label=='firstflush' else second_expected)
    elif label in ('tail','cert'):assert status==[0] and first==first_expected and errors and all(e[2]==-5 for e in errors)
    else:assert errors and all(e[2]==-5 for e in errors)
    print('independent trace',label,len(first),len(second),status,errors)

def main():
    f,m=fixture(S),fixture(M,True)
    raw,s=case(NORMAL,'clean');assert 'REDO_PACKED_GUEST=PASS' in s and re.search(r'PACK_FUSIONS=([1-9]\d*)',s);exact(f,raw,desired(f,31));clean_directory(f,raw,256);print('normal fusion exact final raw and retained certs')
    for tag,fix,multi,partial in [('cut',f,False,False),('multi-cut',m,True,False),('single-cut',f,False,True)]:
        n=1 if partial else 8;raw,s=case(DELAY,tag);assert head(fix,raw)[1:4]==(1,n,n+1);assert check(fix,raw,1,0,multi,partial) and check(fix,raw,2,1,multi,partial);exact(fix,raw,want(fix,0,multi,partial));assert f'FUSE_PRIOR_ACK={n}' in s and f'FUSE_NEW_ACK={n}' in s;trace(s,fix,'cut',multi,partial);rec,r=case(DELAY,tag+'-recover','recover-'+('multi-' if multi else 'single-' if partial else '')+'new');assert 'REDO_PACKED_GUEST=PASS' in r and head(fix,rec)[2]==2*n;exact(fix,rec,want(fix,1,multi,partial))
    prior=want(f,0);new=want(f,1)
    for label in ('home','payload','firstflush','tail','cert','secondflush'):
        tag=label+'-fail';raw,s=case(DELAY,tag);t=head(f,raw);assert t[1:4] in ((0,0,0),(1,8,9)) and check(f,raw,1,0);valid=check(f,raw,2,1);actual={NAMES[0]:get(raw,f[2][NAMES[0]])};changed=0
        for i in range(32):
            prev=f[4][NAMES[0]][i*B:(i+1)*B];a=prior[NAMES[0]][i*B:(i+1)*B];b=actual[NAMES[0]][i*B:(i+1)*B];assert b in (prev,a);changed+=b==a and a!=prev
        exact(f,raw,actual)
        if label in ('home','payload','firstflush'):assert not valid and t[2]==0
        else:assert changed==8
        if label=='cert':assert not valid
        if label=='secondflush':assert valid and t[2]==8
        assert 'FUSE_PRIOR_ACK=8' in s and 'QUEUE_ALL_EIO=8' in s and 'FUSE_NEW_ACK=' not in s;trace(s,f,label)
        rec,r=case(DELAY,label+'-recover','recover-new' if valid else 'recover-prior');assert 'REDO_PACKED_GUEST=PASS' in r and head(f,rec)[2]==(16 if valid else 8);exact(f,rec,new if valid else prior);print(label,'actual tail',t[2],'cert',valid,'prior HOME blocks',changed,'native exact')
    raw,s=case(DELAY,'warm');assert 'REDO_PACKED_GUEST=PASS' in s and head(f,raw)[2]==16;exact(f,raw,new);trace(s,f,'secondflush');t=s.split('WARM_TRACE_BEGIN',1)[1].split('WARM_TRACE_END',1)[0];ff=re.search(r'block_rq_complete: .*? F\w* .*?\[0\]',t);assert ff and all(ff.start()<x.start() for x in re.finditer(r'block_rq_complete: .*? W\w* \(\) (\d+) \+ [1-9]\d* .*?\[(-?\d+)\]',t));print('warm exact independent guard before HOME')
    print('INDEPENDENT_FUSION_RAW_PASS')
if __name__=='__main__':main()
