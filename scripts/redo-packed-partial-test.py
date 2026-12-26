#!/usr/bin/env python3
"""Packed rounded-disjoint partial epochs; private regular synthetic QEMU images only."""
import argparse, importlib.util, os, pathlib, re, struct, tempfile
import run as vm

def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
pack=load('redo-packed-test');e=load('redo-epoch-test');a=load('redo-epoch-multiowner-test');m2=e.m2;frag=e.frag
B=4096;SIZE=32*B;USERS=8;PART=B+17
SINGLE=e.SEED;SINGLE_SHA=e.SEED_SHA
MULTI=pathlib.Path.home()/"projects/rust-ntfs-kernel-epoch-multiowner/tmp/redo-multiowner-suite-r2skah6q/seed-32/volume.img"
MULTI_SHA="45d9857a8eb72517ad7af3a618ac019e5688a2f2d754b8707c0c29e31203866e"
MODES=('options','clean','aligned','rmw','multi-clean','control','serial','cut','multi-cut','payload-fail','marker-fail','postflush-fail','worker-fail','tail-fail','recover-new','recover-old','recover-multi-new')

def guest(mode,img,cut=False,fault=None):
    assert mode in MODES;frag.guard();d=img.parent;kind='redo-packed-partial-'+mode;arc=vm.initramfs(kind,d);log=d/(mode+'.log')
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

def payload(i,step=0,part=PART):return bytes((17*j+19*i+13*step+37)%251+1 for j in range(part))
def location(i,multi=False,aligned=False,control=False):
    name=a.C if multi and i>=4 else a.A
    off=(i%4)*(SIZE//4) if multi else i*(SIZE//USERS)
    off=7+i*104 if control else off if aligned else off+B-7
    return name,off

def contents(old,step=0,n=USERS,part=PART,multi=False,aligned=False,control=False,prior=False):
    data={name:bytearray(b) for name,b in old.items()}
    if prior:data[a.A][:B]=bytes([0x71])*B
    for i in range(n):
        name,off=location(i,multi,aligned,control);data[name][off:off+part]=payload(i,step,part)
    return {name:bytes(b) for name,b in data.items()}

def exact(info,img,data,retired):
    src,seed,base,owners,_=info;raw=img.read_bytes();a.exact_data(seed,raw,base,owners,data)
    assert pack.tail(raw,base)[2]==retired
    for name,owner in owners.items():assert a.owner(img,name)==owner
    assert m2.mapping(img,m2.JNAME)==[(0,base,m2.JLEN)]

def cert8(info,raw,multi=False):
    # Independent literal decoder for partial logical ranges in packed records.
    _,_,base,owners,old=info;p=pack.marker(base,1);c=raw[p:p+B]
    for i in range(2,pack.DIR+1):
        q=pack.marker(base,i);assert not m2.sealed(raw[q:q+B],b'RNTFPC01')
    if not m2.sealed(c,b'RNTFPC01'):return False
    pack.common(c,b'RNTFPC01',base);assert struct.unpack_from('<QQQIIII',c,64)==(1,1,0,8,24,1,25)
    p=pack.payload(base,0);h=raw[p:p+B];pack.common(h,b'RNTFPH01',base)
    assert m2.crc32c(h)==pack.u32(c,104) and struct.unpack_from('<QQQIIII',h,64)==(1,1,0,8,24,1,25)
    desired=contents(old,multi=multi);expected={}
    for i in range(8):
        name,off=location(i,multi);num,seq,ds,_=owners[name];start=off&~(B-1)
        expected[(num,off)]=(seq,ds[start//B:start//B+3],desired[name][start:start+3*B])
    at=128+40*8;cursor=1
    for i in range(8):
        owner,seq,off,length,count=struct.unpack_from('<QQQQI',h,128+40*i)
        assert length==PART and count==3 and off%B==B-7
        owner_seq,plan,data=expected.pop((owner,off));assert owner_seq==seq
        for j,target in enumerate(plan):
            v=data[j*B:(j+1)*B];p=pack.payload(base,cursor)
            assert struct.unpack_from('<QI',h,at)==(target,m2.crc32c(v)) and raw[p:p+B]==v
            cursor+=1;at+=16
    assert not expected and cursor==25 and not any(h[at:]);return True

def mixed(info,img,desired):
    _,seed,base,owners,old=info;raw=img.read_bytes();expected={};changed=0
    for name,owner in owners.items():
        data=a.raw_data(raw,owner)
        for i in range(32):
            v=data[i*B:(i+1)*B];o=old[name][i*B:(i+1)*B];n=desired[name][i*B:(i+1)*B];assert v in (o,n)
            changed+=v==n and n!=o
        expected[name]=data
    a.exact_data(seed,raw,base,owners,expected);return changed

def stats(s,count,rounded=3,multi=False,expect_group=True,partial=True,data_blocks=None):
    m=re.search(r'RNTFS_REDO_EPOCH_QUEUE h1=(\d+) h2=(\d+) h3=(\d+) h4=(\d+) h5=(\d+) h6=(\d+) h7=(\d+) h8=(\d+) fallback=(\d+) terminal=(\d+) max_ready=(\d+) max_active=(\d+) ticket_waits=(\d+)',s);assert m,s[-4000:]
    vals=list(map(int,m.groups()));hist=vals[:8];fallback,terminal,max_ready,max_active,waits=vals[8:]
    assert max_ready<=16 and 0<max_active<=16 and fallback==0
    g=re.search(r'RNTFS_REDO_EPOCH groups=(\d+) members=(\d+)',s);p=re.search(r'RNTFS_REDO_EPOCH_PARTIAL members=(\d+) rmw_blocks=(\d+)',s);assert g and p
    groups,members=map(int,g.groups());pm,rmw=map(int,p.groups())
    assert groups==sum(hist[1:]) and members==sum((i+1)*hist[i] for i in range(1,8))
    assert count==sum((i+1)*v for i,v in enumerate(hist))
    assert (pm,rmw)==((members,2*members) if partial else (0,0)),(pm,rmw,members)
    if expect_group:assert groups>0
    else:assert groups==0
    assert terminal==0
    b=re.search(r'RNTFS_REDO_PACKED peak_epochs=(\d+) peak_members=(\d+) peak_payload=(\d+) epochs=(\d+) headers=(\d+) payload=(\d+) retires=(\d+)',s);assert b,s[-4000:]
    pe,pmem,pp,epochs,headers,payloads,retires=map(int,b.groups())
    assert pe<=pack.DIR and pmem<=112 and pp<=pack.POOL and 0<retires<=epochs==sum(hist)==headers
    assert payloads==headers+(count*rounded if data_blocks is None else data_blocks)
    if multi:
        m=re.search(r'RNTFS_REDO_EPOCH_MULTIOWNER groups=(\d+)',s);assert m and 0<int(m.group(1))<=groups
    print('actual packed partial histogram',hist,'groups',groups,'partial members/RMW blocks',pm,rmw,'peak epochs/member/payload',pe,pmem,pp,'epochs/headers/payload/retires',epochs,headers,payloads,retires,flush=True)
    return hist

def post_trace(s,base):
    t=s.split('QUEUE_TRACE_BEGIN',1)[1].split('QUEUE_TRACE_END',1)[0]
    fs=list(re.finditer(r'block_rq_complete: \d+,\d+ F\w* \(\) \d+ \+ 0 .*?\[(-?\d+)\]',t));assert [x.group(1) for x in fs]==['0','-5'],t
    expected=set(range(pack.payload(base,0)//512,pack.payload(base,0)//512+25*8));marker=pack.marker(base,1)//512
    seen=set();markers=0
    for w in re.finditer(r'block_rq_complete: \d+,\d+ W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t):
        sec,n,err=map(int,w.groups())
        if n==0:assert sec==0 and any(f.start()<w.start() and int(f.group(1))==err for f in fs);continue
        assert err==0
        if sec==marker and n==8:markers+=1;assert fs[0].start()<w.start()<fs[1].start()
        else:
            covered=set(range(sec,sec+n));assert not seen&covered and covered<=expected and w.start()<fs[0].start();seen|=covered
    assert seen==expected and markers==1,t
    print('actual complete one packed header +24 postimages before payload FF0, sole marker WRITE success, postflush FF-5',flush=True)

def main():
    if os.geteuid()==0:raise RuntimeError('No host root tests')
    p=argparse.ArgumentParser();p.add_argument('--delayed',action='store_true');p.add_argument('--resume-suite',type=pathlib.Path);args=p.parse_args()
    os.chdir(vm.ROOT);frag.guard();module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes()
    for marker in (b'RNTFS_TEST_EPOCH_QUEUE_DELAY',b'RNTFS_REDO_TEST_SNAPSHOT_DELAY'):
        assert (marker in mod)==args.delayed,(marker,args.delayed)
    pre='redo-packed-partial-'+('delayed-' if args.delayed else 'normal-')+'suite-'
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
        img,s=stage('aligned',single,'aligned');exact(single,img,contents(single[4],15,part=B,aligned=True),128);stats(s,128,rounded=1,partial=False)
        img,s=stage('multi-clean',multi,'multi-clean');exact(multi,img,contents(multi[4],15,multi=True),128);stats(s,128,multi=True)
        img,s=stage('control',single,'control');exact(single,img,contents(single[4],n=2,part=17,control=True),2);assert stats(s,2,rounded=1,expect_group=False)==[2,0,0,0,0,0,0,0]
        img,s=stage('serial',single,'serial');exact(single,img,contents(single[4],n=1),1);assert stats(s,1,expect_group=False)==[1,0,0,0,0,0,0,0]
        img,s=stage('rmw',single,'rmw');exact(single,img,contents(single[4],n=2,prior=True),3);hist=stats(s,3,data_blocks=7);assert hist==[1,1,0,0,0,0,0,0]

    else:
        for tag,info,mult in (('cut',single,False),('multi-cut',multi,True)):
            img,s=stage(tag,info,tag,True);raw=img.read_bytes();assert pack.tail(raw,info[2])[2]==0 and cert8(info,raw,mult)
            a.exact_data(info[1],raw,info[2],info[3],info[4]);assert 'QUEUE_ALL_ACK=8' in s
            rec,_=stage(tag+'-recovery',info,'recover-multi-new' if mult else 'recover-new',source=img);exact(info,rec,contents(info[4],multi=mult),8)
            print('actual eight-member',tag,'old HOME after all ACK, exact native recovery',flush=True)
        base=single[2];new=contents(single[4]);first=single[3][a.A][2][0]
        for label,sector in (('payload',pack.payload(base,0)//512),('marker',pack.marker(base,1)//512),('postflush',0),('worker',first//512),('tail',(base+(1-pack.tail(opt.read_bytes(),base)[4])*B)//512)):
            src=opt if label in ('postflush','worker','tail') else single[0]
            img,s=stage(label+'-fail',single,label+'-fail',True,label,sector,src);raw=img.read_bytes();assert pack.tail(raw,base)[2]==0
            valid=cert8(single,raw)
            if label in ('payload','marker','postflush'):
                assert 'QUEUE_ALL_EIO=8' in s and 'RNTFS_EPOCH_QUEUE_FAILED members=8' in s
                a.exact_data(single[1],raw,base,single[3],single[4])
                if label=='postflush':assert valid;post_trace(s,base)
                else:assert not valid and re.search(fr'I/O error, dev vda, sector {sector} op 0x1:\(WRITE\)',s)
            else:
                assert valid and 'QUEUE_ALL_ACK=8' in s and 'PASS: background failure after all ACK' in s
                assert re.search(fr'I/O error, dev vda, sector {sector} op 0x1:\(WRITE\)',s)
                changed=mixed(single,img,new);assert changed==24 if label=='tail' else 0<=changed<=23,(label,changed)
                print('actual post-ACK',label,'new raw blocks',changed,flush=True)
            rec,_=stage(label+'-recovery',single,'recover-new' if valid else 'recover-old',source=img);exact(single,rec,new if valid else single[4],8 if valid else 0)
            print('actual queue',label,'EIO cert',valid,'exact native recovery',flush=True)
    assert vm.sha(single[0])==SINGLE_SHA and vm.sha(multi[0])==MULTI_SHA and vm.sha(vm.ROOT/'rust_ntfs.ko')==module
    print('REDO_PACKED_PARTIAL_SUITE=PASS',root,flush=True)
if __name__=='__main__':main()
