#!/usr/bin/env python3
"""Independent read-only raw and block trace audit of completed private log-BIO guest suite."""
from pathlib import Path
import hashlib,re,stat,struct,subprocess
from kernel_m2_review import B,L,load,tail,verified,digest_outside_log,crc32c
from kernel_m3_review import source_mapping,marker_desc,native_ok,readtext
P=Path.home()/"projects"
M2=P/"rust-ntfs-kernel-redo/tmp/redo-m2-suite-7x_9bf2w"
R=P/"rust-ntfs-kernel-epoch-bio/tmp/redo-log-bio-suite-5fsqre3q"
source,base,home=source_mapping(M2)
assert hashlib.sha256(source).hexdigest()=="446005633ce564120179a7cdbd5a44ec5527ed2cd499c7aadff81ce4d87628b2"
same=lambda raw,w:digest_outside_log(raw,base)==digest_outside_log(w,base)
want=bytearray(source);want[home:home+32*B]=b'\xd5'*(32*B);targets=[home+i*B for i in range(32)]
clean=bytearray(source);clean[home:home+32*B]=b'\x8f'*(32*B);clean[home+255123-17:home+255123]=b'\x55'*17
raw=load(R,'clean');assert same(raw,clean) and tail(raw,base)[1]==42;native_ok(R,'clean','clean.log');s=readtext(R,'clean','clean.log')
for k,v in (('SPANS',41),('BLOCKS',608),('FALLBACK',0),('FAILED',0)):assert re.search(fr'^LOG_BIO_{k}={v}\s*$',s,re.M)
print('clean 41 direct spans/608 blocks fallback0 failed0; exact raw/native')
raw=load(R,'max-cut');assert same(raw,source) and tail(raw,base)==(3,1);marker_desc(raw,base,2,targets,want,0,32*B)
s=readtext(R,'max-cut','max-cut.log');assert 'PASS: actual maximum33-block direct log BIO' in s and 'REDO_M3_POWER_CUT_READY' in s
raw=load(R,'max-recover');assert same(raw,want) and tail(raw,base)[1]==2;native_ok(R,'max-recover','recover-max.log')
print('max ACK, old HOME, exact descriptor/CRC payload, native NEW')
desc=base+(2+34)*B;marker=desc+33*B

def trace(s,stage):
    t=s.split('M10_TRACE_BEGIN',1)[1].split('M10_TRACE_END',1)[0]
    events=[]
    for line in t.splitlines():
        if m:=re.search(r'block_rq_issue: (\d+,\d+) (W\w*) \d+ \(\) (\d+) \+ (\d+)',line):
            if int(m[4])>0:events.append(('i',int(m[3]),int(m[4]),0))
        elif m:=re.search(r'block_rq_complete: (\d+,\d+) (W\w*) \(\) (\d+) \+ (\d+).*?\[(-?\d+)\]',line):
            if int(m[4])>0:events.append(('w',int(m[3]),int(m[4]),int(m[5])))
        elif m:=re.search(r'block_rq_complete: \d+,\d+ F\w* .*\[(-?\d+)\]',line):events.append(('f',0,0,int(m[1])))
    d=desc//512;c=marker//512
    wanted=[('i',d,264,0),('w',d,264,-5)] if stage=='payload' else [('i',d,264,0),('w',d,264,0),('f',0,0,0),('i',c,8,0),('w',c,8,-5 if stage=='marker' else 0)]
    if stage=='postflush':wanted.append(('f',0,0,-5))
    assert events==wanted,(stage,events)
for stage in ('payload','marker','postflush','warm-retry'):
    tag=stage if stage=='warm-retry' else stage+'-fail';raw=load(R,tag);s=readtext(R,tag,tag+'.log')
    assert same(raw,source) and tail(raw,base)==(3,1)
    valid=verified(raw[marker:marker+B],b'RNTFRC02') and struct.unpack_from('<Q',raw,marker+64)[0]==2
    assert valid==(stage in ('postflush','warm-retry'))
    trace(s,'payload' if stage=='warm-retry' else stage)
    cfg=(R/tag/'fault.conf').read_text()
    if stage in ('payload','warm-retry'):assert int(re.search(r'sector\s*=\s*"?(\d+)',cfg).group(1))==(desc+17*B)//512 and 'RNTFS_REDO_LOG_BIO_FAILED' in s
    if stage=='warm-retry':assert 'PASS: actual direct BIO success after failed slot reuse' in s
    if valid:marker_desc(raw,base,2,targets,want,0,32*B)
    rec=stage+'-recover';raw=load(R,rec);assert same(raw,want if valid else source) and tail(raw,base)[1]==(2 if valid else 1)
    if valid:native_ok(R,rec,'recover-max.log')
    else:assert 'PASS: independent NTFS3 reopen' in readtext(R,rec,'recover-old.log')
    print(stage,'exact positive block trace, cert',valid,'native exact')

def read64(p):
    assert stat.S_ISREG(p.lstat().st_mode) and p.stat().st_size==64*1024**2
    return p.read_bytes()
def blocks(p,name):
    t=subprocess.check_output(['ntfscluster','-F','/'+name,str(p)],text=True)
    runs=[tuple(map(int,x)) for x in re.findall(r'^\s*(\d+)\s+(\d+)\s+(\d+)\s*$',t,re.M)];return [q for _,l,n in runs for q in range(l*B,(l+n)*B,B)]
def tail3(raw,b):
    h=[]
    for i in (0,1):
        x=raw[b+i*B:b+(i+1)*B]
        if verified(x,b'RNTFSR03'):
            assert struct.unpack_from('<QQ',x,16)==(b,L);h.append(struct.unpack_from('<QQ',x,64))
    return max(h)
def exact64(raw,seed,b,content):
    x=bytearray(seed)
    for p,d in content.items():x[p:p+B]=d
    x[b:b+L]=raw[b:b+L];assert raw==x
pat=[bytes((29*i+17)%251+1 for i in range(8*B)),bytes((37*i+41)%251+1 for i in range(8*B))]
M=P/'rust-ntfs-kernel-epoch-multiowner/tmp/redo-multiowner-suite-r2skah6q/seed-32/volume.img';seed=read64(M)
assert hashlib.sha256(seed).hexdigest()=='45d9857a8eb72517ad7af3a618ac019e5688a2f2d754b8707c0c29e31203866e'
mb=blocks(M,'.rustntfs-journal')[0];maps={36:blocks(M,'frag-write.bin'),79:blocks(M,'second-write.bin')};assert all(len(x)==32 for x in maps.values())
raw=read64(R/'multi-cut/volume.img');assert tail3(raw,mb)[1]==0;exact64(raw,seed,mb,{})
mark=raw[mb+35*B:mb+36*B];assert verified(mark,b'RNTFRC03') and struct.unpack_from('<QI',mark,64)==(1,2)
seen=set();content={}
for i in range(2):
    at=mb+(2+34*i)*B;d=raw[at:at+B];assert verified(d,b'RNTFRD03') and struct.unpack_from('<I',d,B-4)[0]==struct.unpack_from('<I',mark,80+4*i)[0]
    seq,num,owner_seq=struct.unpack_from('<QQH',d,64);assert seq==i+1 and num in maps and num not in seen and owner_seq==1;seen.add(num)
    assert struct.unpack_from('<QQI',d,88)==(0,8*B,8) and struct.unpack_from('<QHH',d,108)==(1,i,2)
    data=pat[0 if num==36 else 1];assert raw[at+B:at+9*B]==data
    for k,p in enumerate(maps[num][:8]):
        block=data[k*B:(k+1)*B];assert struct.unpack_from('<QI',d,128+16*k)==(p,crc32c(block));content[p]=block
assert seen==set(maps)
assert 'PASS: both actual member direct log BIO completions before one cert' in (R/'multi-cut/multi-cut.log').read_text()
raw=read64(R/'multi-recover/volume.img');assert tail3(raw,mb)[1]==2;exact64(raw,seed,mb,content);assert 'REDO_MULTIOWNER_GUEST=PASS' in (R/'multi-recover/recover-new.log').read_text()
print('cross-owner two direct spans exact ordered cert/postimages, native NEW')
W=P/'rust-ntfs-kernel-epoch/tmp/redo-epoch-suite-f8gk05ea/options/volume.img';seed=read64(W)
assert hashlib.sha256(seed).hexdigest()=='45677ffa6e540a985517eac0c645dab1aa9039c1a1ed9e95bf75090cb496e60b'
wb=blocks(W,'.rustntfs-journal')[0];ds=blocks(W,'frag-write.bin');content={}
for start,data in ((0,pat[0]),(24,pat[1])):
    for i,p in enumerate(ds[start:start+8]):content[p]=data[i*B:(i+1)*B]
raw=read64(R/'warm-epoch/volume.img');assert tail3(raw,wb)[1]==2;exact64(raw,seed,wb,content)
s=(R/'warm-epoch/warm-epoch.log').read_text();assert 'PASS: warm remount succeeded without reboot' in s and 'PASS: both actual direct payload BIO completions before ambiguous cert' in s and 'REPLAY_GUARD_GUEST=PASS' in s
t=s.split('EPOCH_TRACE_BEGIN',1)[1].split('EPOCH_TRACE_END',1)[0];f=re.search(r'block_rq_complete: \d+,\d+ F\w* .*\[0\]',t);w=re.search(r'block_rq_issue: \d+,\d+ W\w* \d+ \(\) \d+ \+ [1-9]\d* ',t);assert f and w and f.start()<w.start()
print('warm v3 ambiguous group recovery persisted verified log before home, native exact')
print('Independent actual direct log BIO raw/cache/trace gate PASS')
