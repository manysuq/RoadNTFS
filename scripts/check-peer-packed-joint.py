#!/usr/bin/env python3
"""Independent read-only raw gate for peer's final joint full→partial fusion."""
import importlib.util, pathlib, re, struct

def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
f=load('redo-packed-fusion-test');pck=f.pck;q=f.q;a=q.a;m2=q.m2;B=4096
root=pathlib.Path.home()/'projects/rust-ntfs-kernel-packed-final/tmp/redo-packed-joint-delayed-suite-isp14ed4'

def expected(info,multi):
    vals={k:bytearray(v) for k,v in info[4].items()}
    for i in range(8):
        name,off=q.location(i,multi);vals[name][off:off+3*B]=q.payload(i,0,3*B)
    prior={k:bytes(v) for k,v in vals.items()}
    for i in range(8):
        name,off=q.location(i,multi);vals[name][off+B-7:off+2*B+10]=q.payload(i,1,B+17)
        assert vals[name][off:off+B-7]==prior[name][off:off+B-7] and vals[name][off+2*B+10:off+3*B]==prior[name][off+2*B+10:off+3*B]
    return prior,{k:bytes(v) for k,v in vals.items()}

def cert(info,raw,ep,multi,want):
    base,owners=info[2],info[3];at=pck.marker(base,ep);c=raw[at:at+B]
    if not m2.sealed(c,b'RNTFPC01') or pck.u64(c,64)!=ep:return False
    pck.common(c,b'RNTFPC01',base);fields=(ep,1+(ep-1)*8,(ep-1)*25,8,24,1,25);assert struct.unpack_from('<QQQIIII',c,64)==fields
    h_at=pck.payload(base,fields[2]);h=raw[h_at:h_at+B];assert m2.crc32c(h)==pck.u32(c,104);pck.common(h,b'RNTFPH01',base);assert struct.unpack_from('<QQQIIII',h,64)==fields
    targets={}
    for i in range(8):
        name,off=q.location(i,multi);num,seq,ds,_=owners[name];targets[(num,off+(B-7 if ep==2 else 0))]=(seq,ds[off//B:off//B+3],want[name][off:off+3*B])
    curr=fields[2]+1;item=128+8*40;seen=set()
    for i in range(8):
        owner,seq,off,length,count=struct.unpack_from('<QQQQI',h,128+40*i);assert length==(3*B if ep==1 else B+17) and count==3;seq0,plan,data=targets.pop((owner,off));assert seq==seq0
        for k in range(3):
            target,crc=struct.unpack_from('<QI',h,item);p=pck.payload(base,curr);d=raw[p:p+B];assert target==plan[k] and target not in seen and d==data[k*B:(k+1)*B] and m2.crc32c(d)==crc;seen.add(target);item+=16;curr+=1
    assert not targets and len(seen)==24 and not any(h[item:]);return True

def trace(info,s,label,multi=False):
    t,fs,ws=f.trace_parts(s);base,owners=info[2:4];home=set()
    for i in range(8):
        name,off=q.location(i,multi)
        for p in owners[name][2][off//B:off//B+3]:home.update(range(p//512,p//512+8))
    p=pck.payload(base,25)//512;pl=set(range(p,p+25*8));m=pck.marker(base,2)//512;tail=base//512;pub=set(range(m,m+8))|set(range(tail,tail+8));st=[int(x.group(1)) for x in fs];assert st==({'cut':[0,0],'firstflush':[-5],'secondflush':[0,-5]}[label]);first=set();second=set()
    for at,sec,n,err in ws:
        v=set(range(sec,sec+n));assert err==0
        if at<fs[0].start():assert not first&v and v<=home|pl;first|=v
        else:assert len(fs)==2 and at<fs[1].start() and not second&v and v<=pub;second|=v
    assert first==home|pl and second==(set() if label=='firstflush' else pub);return len(first),len(second)

for tag,cut,rec,multi in [('cut','cut','cut-recover',False),('multi','multi-cut','multi-cut-recover',True),('home','home-fail','home-recover',False),('payload','payload-fail','payload-recover',False),('firstflush','firstflush-fail','firstflush-recover',False),('tail','tail-fail','tail-recover',False),('cert','cert-fail','cert-recover',False),('secondflush','secondflush-fail','secondflush-recover',False)]:
    info=q.source_info(multi);src,seed,base,owners,old=info;prior,new=expected(info,multi);raw=(root/cut/'volume.img').read_bytes();tail=pck.tail(raw,base)[2];assert tail in (0,8) and cert(info,raw,1,multi,prior);valid=cert(info,raw,2,multi,new)
    if tag in ('cut','multi','secondflush'):assert tail==8 and valid
    elif tag in ('home','payload','firstflush'):assert tail==0 and not valid
    elif tag=='tail':assert tail==0 and valid
    elif tag=='cert':assert tail==8 and not valid
    data={name:a.raw_data(raw,o) for name,o in owners.items()};changed=0
    for name,val in data.items():
        for i in range(32):
            x=val[i*B:(i+1)*B];o=old[name][i*B:(i+1)*B];p=prior[name][i*B:(i+1)*B];assert x in (o,p);changed+=x==p and p!=o
    a.exact_data(seed,raw,base,owners,data)
    if tag in ('home','payload','firstflush'):assert 0<=changed<=24
    else:assert changed==24
    log=next((root/cut).glob('*.log')).read_text();assert 'FUSE_PRIOR_ACK=8' in log
    if tag in ('cut','multi','firstflush','secondflush'):print('trace',tag,trace(info,log,'cut' if tag in ('cut','multi') else tag,multi),flush=True)
    recpath=root/rec/'volume.img';recovered=recpath.read_bytes();a.exact_data(seed,recovered,base,owners,new if valid else prior);assert pck.tail(recovered,base)[2]==(16 if valid else 8)
    for name,o in owners.items():assert a.owner(recpath,name)==o
    assert any('REDO_PACKED_GUEST=PASS' in z.read_text() and 'native' in z.read_text() for z in (root/rec).glob('*.log'));print(tag,'tail',tail,'cert',valid,'prior HOME blocks',changed,'exact native',flush=True)
info=q.source_info();prior,new=expected(info,False);raw=(root/'warm'/'volume.img').read_bytes();a.exact_data(info[1],raw,info[2],info[3],new);assert pck.tail(raw,info[2])[2]==16;log=next((root/'warm').glob('*.log')).read_text();t,fs,ws=f.trace_parts(log,'WARM_TRACE');assert fs and int(fs[0].group(1))==0 and all(fs[0].start()<at for at,_,_,_ in ws);print('warm exact selected frontier FF before HOME',flush=True);print('INDEPENDENT_PEER_PACKED_JOINT=PASS')
