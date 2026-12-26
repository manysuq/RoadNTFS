#!/usr/bin/env python3
"""Actual bounded multi-span direct BIO queue; private regular synthetic QEMU images only."""
import argparse, importlib.util, os, pathlib, re, struct, tempfile
import run as vm

def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
e=load('redo-epoch-test');a=load('redo-epoch-multiowner-test');m2=e.m2;frag=e.frag
B=4096;SIZE=32*B;USERS=8;PRESSURE=24
SINGLE=e.SEED;SINGLE_SHA=e.SEED_SHA
MULTI=pathlib.Path.home()/"projects/rust-ntfs-kernel-epoch-multiowner/tmp/redo-multiowner-suite-r2skah6q/seed-32/volume.img"
MULTI_SHA="45d9857a8eb72517ad7af3a618ac019e5688a2f2d754b8707c0c29e31203866e"
MODES=('options','clean','large','multi-clean','control','serial','cut','multi-cut','payload-fail','marker-fail','postflush-fail','worker-fail','tail-fail','pressure','recover-new','recover-old','recover-multi-new')

def guest(mode,img,cut=False,fault=None):
    assert mode in MODES;frag.guard();d=img.parent;kind='redo-multibio-queue-'+mode;arc=vm.initramfs(kind,d);log=d/(mode+'.log')
    vm.qemu(arc,[img],log,writable=True,cut_marker='REDO_EPOCH_QUEUE_CUT_READY' if cut else None,fault_config=fault)
    s=log.read_text();assert ('REDO_EPOCH_QUEUE_CUT_READY' if cut else 'REDO_EPOCH_QUEUE_GUEST=PASS') in s,s[-3000:];vm.persist(log,kind);return s

def source_info(multi=False):
    p=MULTI if multi else SINGLE;sha=MULTI_SHA if multi else SINGLE_SHA
    assert vm.sha(vm.regular(p))==sha;seed=p.read_bytes();names=a.NAMES if multi else (a.A,)
    owners={name:a.owner(p,name) for name in names};old={name:a.OLD[name] for name in names}
    for name in names:assert a.raw_data(seed,owners[name])==old[name]
    if multi:assert set(owners[a.A][2]).isdisjoint(owners[a.C][2])
    jr=m2.mapping(p,m2.JNAME);base=jr[0][1];assert jr==[(0,base,m2.JLEN)] and not any(seed[base:base+m2.JLEN])
    return p,seed,base,owners,old

def payload(i,step=0,part=B):return bytes((17*j+19*i+13*step+37)%251+1 for j in range(part))
def location(i,multi=False,pressure=False,overlap=False):
    name=a.C if multi and i>=4 else a.A
    off=i*B if pressure else 0 if overlap else (i%4)*(SIZE//4) if multi else i*(SIZE//USERS)
    return name,off

def contents(old,step=0,n=USERS,part=B,multi=False):
    data={name:bytearray(b) for name,b in old.items()}
    for i in range(n):
        name,off=location(i,multi);data[name][off:off+part]=payload(i,step,part)
    return {name:bytes(b) for name,b in data.items()}

def exact(info,img,data,retired):
    src,seed,base,owners,_=info;raw=img.read_bytes();a.exact_data(seed,raw,base,owners,data)
    assert e.tail(raw,base)[1]==retired
    for name,owner in owners.items():assert a.owner(img,name)==owner
    assert m2.mapping(img,m2.JNAME)==[(0,base,m2.JLEN)]

def cert8(info,raw,multi=False):
    _,_,base,owners,_=info;hashes=e.cert(raw,base,1)
    if hashes is None:
        for i in range(2,9):assert e.cert(raw,base,i) is None
        return False
    assert len(hashes)==8
    expected={}
    for i in range(8):
        name,off=location(i,multi);num,seq,ds,_=owners[name];expected[(num,off)]=(seq,ds[off//B],payload(i))
    seen=set()
    for i in range(8):
        at=e.desc_at(base,1+i);d=raw[at:at+B]
        assert m2.sealed(d,b'RNTFRD03') and struct.unpack_from('<I',d,B-4)[0]==hashes[i]
        seq,num=struct.unpack_from('<QQ',d,64);off,length,count=struct.unpack_from('<QQI',d,88)
        key=(num,off);assert seq==i+1 and key in expected and key not in seen and length==B and count==1;seen.add(key)
        owner_seq,pos,data=expected[key]
        assert struct.unpack_from('<H',d,80)[0]==owner_seq and struct.unpack_from('<QHH',d,108)==(1,i,8)
        assert struct.unpack_from('<QI',d,128)==(pos,m2.crc32c(data)) and raw[at+B:at+2*B]==data
    assert seen==set(expected)
    for i in range(2,9):assert e.cert(raw,base,i) is None
    return True

def mixed(info,img,desired):
    _,seed,base,owners,old=info;raw=img.read_bytes();expected={};changed=0
    for name,owner in owners.items():
        data=a.raw_data(raw,owner)
        for i in range(32):
            v=data[i*B:(i+1)*B];o=old[name][i*B:(i+1)*B];n=desired[name][i*B:(i+1)*B];assert v in (o,n)
            changed+=v==n and n!=o
        expected[name]=data
    a.exact_data(seed,raw,base,owners,expected);return changed

def stats(s,count,part=B,multi=False,expect_group=True,pressure=False):
    m=re.search(r'RNTFS_REDO_EPOCH_QUEUE h1=(\d+) h2=(\d+) h3=(\d+) h4=(\d+) h5=(\d+) h6=(\d+) h7=(\d+) h8=(\d+) fallback=(\d+) terminal=(\d+) max_ready=(\d+) max_active=(\d+) ticket_waits=(\d+)',s);assert m,s[-4000:]
    vals=list(map(int,m.groups()));hist=vals[:8];fallback,terminal,max_ready,max_active,waits=vals[8:]
    assert max_ready<=16 and 0<max_active<=16 and fallback==0
    g=re.search(r'RNTFS_REDO_EPOCH groups=(\d+) members=(\d+)',s);b=re.search(r'RNTFS_REDO_MULTI_BIO epochs=(\d+) spans=(\d+) blocks=(\d+) fallback=(\d+) failed=(\d+)',s);assert g and b
    groups,members=map(int,g.groups());epochs,spans,blocks,biofallback,biofailed=map(int,b.groups())
    assert groups==sum(hist[1:]) and members==sum((i+1)*hist[i] for i in range(1,8))
    assert (epochs,spans,blocks,biofallback)==(groups,members,members*(1+part//B),0)
    assert biofailed==int(pressure)
    assert 'RNTFS_REDO_EPOCH_BUNDLE bundles=' not in s
    assert count==sum((i+1)*v for i,v in enumerate(hist))
    if expect_group:assert groups>0
    if pressure:assert count==0 and max_active==16 and terminal>0 and waits>0
    else:assert terminal==0
    if multi:
        m=re.search(r'RNTFS_REDO_EPOCH_MULTIOWNER groups=(\d+)',s);assert m and 0<int(m.group(1))<=groups
    print('actual queue histogram',hist,'groups',groups,'direct epochs/spans/blocks/failed',epochs,spans,blocks,biofailed,'max ready/active',max_ready,max_active,'waits/terminal',waits,terminal,flush=True)
    return hist

def post_trace(s,base):
    t=s.split('QUEUE_TRACE_BEGIN',1)[1].split('QUEUE_TRACE_END',1)[0]
    fs=list(re.finditer(r'block_rq_complete: \d+,\d+ F\w* \(\) \d+ \+ 0 .*?\[(-?\d+)\]',t));assert [x.group(1) for x in fs]==['0','-5'],t
    expected=set();marker=e.cert_at(base,1)//512
    for seq in range(1,9):
        at=e.desc_at(base,seq)//512;expected.update(range(at,at+16))
    seen=set();markers=0
    for w in re.finditer(r'block_rq_complete: \d+,\d+ W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t):
        sec,n,err=map(int,w.groups())
        if n==0:assert sec==0 and any(f.start()<w.start() and int(f.group(1))==err for f in fs);continue
        assert err==0
        if sec==marker and n==8:markers+=1;assert fs[0].start()<w.start()<fs[1].start()
        else:
            covered=set(range(sec,sec+n));assert not seen&covered and covered<=expected and w.start()<fs[0].start();seen|=covered
    assert seen==expected and markers==1,t
    events=[]
    for ev in re.finditer(r'block_rq_(issue|complete): \d+,\d+ W\w* (?:\d+ )?\(\) (\d+) \+ (\d+) .*',t):
        kind,p,n=ev.group(1),int(ev.group(2)),int(ev.group(3));covered=set(range(p,p+n))
        if n and covered<=expected:events.append((kind,p,n))
    active=set();peak=0;issued=set()
    for kind,p,n in events:
        r=(p,n)
        if kind=='issue':assert r not in active and r not in issued;active.add(r);issued.add(r);peak=max(peak,len(active))
        else:assert r in active;active.remove(r)
    assert peak>=2 and not active and len(issued)>=2,(events,peak)
    print('actual multi-BIO simultaneous in-flight payload requests peak',peak,'exact extents',len(issued),flush=True)
    print('actual complete eight descriptor+payload extents before payload FF0, sole marker WRITE success, postflush FF-5',flush=True)

def main():
    if os.geteuid()==0:raise RuntimeError('No host root tests')
    p=argparse.ArgumentParser();p.add_argument('--delayed',action='store_true');p.add_argument('--resume-suite',type=pathlib.Path);args=p.parse_args()
    os.chdir(vm.ROOT);frag.guard();module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes()
    for marker in (b'RNTFS_TEST_EPOCH_QUEUE_DELAY',b'RNTFS_REDO_TEST_SNAPSHOT_DELAY'):
        assert (marker in mod)==args.delayed,(marker,args.delayed)
    pre='redo-multibio-queue-'+('delayed-' if args.delayed else 'normal-')+'suite-'
    if args.resume_suite:
        root=args.resume_suite.resolve();assert root.parent==vm.TMP.resolve() and root.name.startswith(pre)
    else:root=pathlib.Path(tempfile.mkdtemp(prefix=pre,dir=vm.TMP))
    print('QUEUE_SUITE_DIR',root,'MODULE_SHA',module,flush=True)
    single=source_info();multi=source_info(True)
    def stage(tag,info,mode,cut=False,fault=None,sector=None,source=None):
        src=info[0] if source is None else source;d=root/tag;img=d/'volume.img'
        if d.exists():
            img=vm.regular(img);assert img.stat().st_size==src.stat().st_size
            assert vm.sha(vm.regular(d/'root'/'rust_ntfs.ko'))==module
            s=(d/(mode+'.log')).read_text();assert ('REDO_EPOCH_QUEUE_CUT_READY' if cut else 'REDO_EPOCH_QUEUE_GUEST=PASS') in s
            return img,s
        img=m2.clone(root,tag,src);cfg=None
        if fault is not None:cfg=d/'fault.conf';e.conf(cfg,fault,sector)
        return img,guest(mode,img,cut,cfg)
    opt,_=stage('options',single,'options');exact(single,opt,single[4],0)
    if not args.delayed:
        img,s=stage('clean',single,'clean');exact(single,img,contents(single[4],15),128);stats(s,128)
        img,s=stage('large',single,'large');exact(single,img,contents(single[4],7,part=4*B),64);stats(s,64,part=4*B)
        img,s=stage('multi-clean',multi,'multi-clean');exact(multi,img,contents(multi[4],15,multi=True),128);stats(s,128,multi=True)
        img,s=stage('control',single,'control');raw=img.read_bytes();data=a.raw_data(raw,single[3][a.A]);old=single[4][a.A]
        assert data in (payload(0)+old[B:],payload(1)+old[B:]);exact(single,img,{a.A:data},2);assert stats(s,2,expect_group=False)==[2,0,0,0,0,0,0,0]
        img,s=stage('serial',single,'serial');exact(single,img,contents(single[4],n=1),1);assert stats(s,1,expect_group=False)==[1,0,0,0,0,0,0,0]
    else:
        for tag,info,mult in (('cut',single,False),('multi-cut',multi,True)):
            img,s=stage(tag,info,tag,True);raw=img.read_bytes();assert e.tail(raw,info[2])[1]==0 and cert8(info,raw,mult)
            a.exact_data(info[1],raw,info[2],info[3],info[4]);assert 'QUEUE_ALL_ACK=8' in s
            rec,_=stage(tag+'-recovery',info,'recover-multi-new' if mult else 'recover-new',source=img);exact(info,rec,contents(info[4],multi=mult),8)
            print('actual eight-member',tag,'old HOME after all ACK, exact native recovery',flush=True)
        base=single[2];new=contents(single[4]);first=single[3][a.A][2][0]
        for label,sector in (('payload',e.desc_at(base,2)//512),('marker',e.cert_at(base,1)//512),('postflush',0),('worker',first//512),('tail',(base+(1-e.tail(opt.read_bytes(),base)[2])*B)//512)):
            src=opt if label in ('postflush','worker','tail') else single[0]
            img,s=stage(label+'-fail',single,label+'-fail',True,label,sector,src);raw=img.read_bytes();assert e.tail(raw,base)[1]==0
            valid=cert8(single,raw)
            if label in ('payload','marker','postflush'):
                assert 'QUEUE_ALL_EIO=8' in s and 'RNTFS_EPOCH_QUEUE_FAILED members=8' in s
                a.exact_data(single[1],raw,base,single[3],single[4])
                if label=='postflush':assert valid;post_trace(s,base)
                else:assert not valid and re.search(fr'I/O error, dev vda, sector {sector} op 0x1:\(WRITE\)',s)
            else:
                assert valid and 'QUEUE_ALL_ACK=8' in s and 'PASS: background failure after all ACK' in s
                assert re.search(fr'I/O error, dev vda, sector {sector} op 0x1:\(WRITE\)',s)
                changed=mixed(single,img,new);assert changed==8 if label=='tail' else 0<=changed<=7,(label,changed)
                print('actual post-ACK',label,'new raw blocks',changed,flush=True)
            rec,_=stage(label+'-recovery',single,'recover-new' if valid else 'recover-old',source=img);exact(single,rec,new if valid else single[4],8 if valid else 0)
            print('actual queue',label,'EIO cert',valid,'exact native recovery',flush=True)
        sector=e.desc_at(base,2)//512
        img,s=stage('pressure',single,'pressure',True,'payload',sector);raw=img.read_bytes();assert e.tail(raw,base)[1]==0 and not cert8(single,raw)
        a.exact_data(single[1],raw,base,single[3],single[4]);assert 'QUEUE_ALL_EIO=24' in s and re.search(fr'I/O error, dev vda, sector {sector} op 0x1:\(WRITE\)',s)
        stats(s,0,expect_group=False,pressure=True)
        rec,_=stage('pressure-recovery',single,'recover-old',source=img);exact(single,rec,single[4],0)
        print('actual 24 eligible callers /16 bounded tickets, all error and no stranded follower, native OLD',flush=True)
    assert vm.sha(single[0])==SINGLE_SHA and vm.sha(multi[0])==MULTI_SHA and vm.sha(vm.ROOT/'rust_ntfs.ko')==module
    print('REDO_MULTIBIO_QUEUE_SUITE=PASS',root,flush=True)
if __name__=='__main__':main()
