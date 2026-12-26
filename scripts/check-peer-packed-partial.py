#!/usr/bin/env python3
"""Independent read-only raw check of peer's ordinary packed partial fixtures.
Does not import the peer harness, operate on devices or modify any fixture.
"""
import importlib.util, pathlib, re, struct

def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
pck=load('redo-packed-test');q=pck.q;a=q.a;m2=q.m2;B=4096
root=pathlib.Path.home()/'projects/rust-ntfs-kernel-packed-partial-adaptive/tmp/redo-packed-partial-delayed-suite-shqn4oti'

def desired(info,multi):
    old=info[4];out={k:bytearray(v) for k,v in old.items()}
    for i in range(8):
        name,off=q.location(i,multi);off+=B-7;out[name][off:off+B+17]=bytes((17*j+19*i+37)%251+1 for j in range(B+17))
    return {k:bytes(v) for k,v in out.items()}

def decode(info,raw,multi,want):
    base,owners=info[2],info[3];at=pck.marker(base,1);c=raw[at:at+B]
    for ep in range(2,15):
        t=pck.marker(base,ep);assert not m2.sealed(raw[t:t+B],b'RNTFPC01')
    if not m2.sealed(c,b'RNTFPC01'):return False
    pck.common(c,b'RNTFPC01',base);assert struct.unpack_from('<QQQIIII',c,64)==(1,1,0,8,24,1,25)
    t=pck.payload(base,0);h=raw[t:t+B];assert m2.crc32c(h)==pck.u32(c,104);pck.common(h,b'RNTFPH01',base)
    assert struct.unpack_from('<QQQIIII',h,64)==(1,1,0,8,24,1,25)
    expected={}
    for i in range(8):
        name,off=q.location(i,multi);off+=B-7;start=off//B;num,seq,ds,_=owners[name];expected[(num,off)]=(seq,ds[start:start+3],want[name][start*B:(start+3)*B]);
    cursor=1;seen=set();item=128+8*40
    for i in range(8):
        owner,seq,off,length,count=struct.unpack_from('<QQQQI',h,128+40*i);assert length==B+17 and count==3
        seq0,plan,data=expected.pop((owner,off));assert seq==seq0
        for k,physical in enumerate(plan):
            target,crc=struct.unpack_from('<QI',h,item);p=pck.payload(base,cursor);d=raw[p:p+B];assert target==physical and target not in seen and d==data[k*B:(k+1)*B] and m2.crc32c(d)==crc;seen.add(target);item+=16;cursor+=1
    assert not expected and len(seen)==24 and cursor==25 and not any(h[item:]);return True

for label,cut,rec,multi,valid in [('cut','cut','cut-recovery',False,True),('multi','multi-cut','multi-cut-recovery',True,True),('payload','payload-fail','payload-recovery',False,False),('marker','marker-fail','marker-recovery',False,False),('postflush','postflush-fail','postflush-recovery',False,True),('worker','worker-fail','worker-recovery',False,True),('tail','tail-fail','tail-recovery',False,True)]:
    info=q.source_info(multi);src,seed,base,owners,old=info;want=desired(info,multi);raw=(root/cut/'volume.img').read_bytes();assert pck.tail(raw,base)[2]==0 and decode(info,raw,multi,want)==valid
    data={name:a.raw_data(raw,owner) for name,owner in owners.items()};changed=0
    for name,val in data.items():
        for i in range(32):
            x=val[i*B:(i+1)*B];o=old[name][i*B:(i+1)*B];n=want[name][i*B:(i+1)*B];assert x in (o,n);changed+=x==n and n!=o
    a.exact_data(seed,raw,base,owners,data)
    if label=='worker':assert 0<=changed<24
    elif label=='tail':assert changed==24
    else:assert changed==0
    if label=='postflush':
        log=next((root/cut).glob('*.log')).read_text();tr=log.split('QUEUE_TRACE_BEGIN',1)[1].split('QUEUE_TRACE_END',1)[0];fs=list(re.finditer(r'block_rq_complete: \d+,\d+ F\w* \(\) \d+ \+ 0 .*?\[(-?\d+)\]',tr));assert [x.group(1) for x in fs]==['0','-5'];m=pck.marker(base,1)//512;positive=[]
        for w in re.finditer(r'block_rq_complete: \d+,\d+ W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',tr):
            sec,n,err=map(int,w.groups());
            if n:assert err==0;positive.append((w.start(),sec,n))
        assert sum(n for at,sec,n in positive if at<fs[0].start())==25*8 and [(sec,n) for at,sec,n in positive if at>fs[0].start()]==[(m,8)]
    recpath=root/rec/'volume.img';recovered=recpath.read_bytes();a.exact_data(seed,recovered,base,owners,want if valid else old);assert pck.tail(recovered,base)[2]==(8 if valid else 0)
    for name,owner in owners.items():assert a.owner(recpath,name)==owner
    logs=list((root/rec).glob('*.log'));assert any('REDO_EPOCH_QUEUE_GUEST=PASS' in z.read_text() and 'native' in z.read_text() for z in logs)
    print(label,'cert',valid,'pre-replay home changed',changed,'exact native/raw PASS',flush=True)
print('INDEPENDENT_PEER_PACKED_PARTIAL=PASS')
