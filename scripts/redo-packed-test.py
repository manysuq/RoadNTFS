#!/usr/bin/env python3
"""Packed-only actual private QEMU proof and independent physical CRC/cursors."""
import argparse,importlib.util,os,pathlib,re,struct,tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
q=load('redo-epoch-queue-test');a=q.a;e=q.e;m2=q.m2;B=4096;DIR=14;POOL=258;J=(2+DIR+POOL)*B;SIZE=q.SIZE

def u32(b,p):return struct.unpack_from('<I',b,p)[0]
def u64(b,p):return struct.unpack_from('<Q',b,p)[0]
def marker(base,epoch):return base+(2+(epoch-1)%DIR)*B
def payload(base,at):return base+(2+DIR+at%POOL)*B
def common(b,magic,base):
    assert b[:8]==magic and u32(b,8)==1 and (u64(b,16),u64(b,24))==(base,J) and struct.unpack_from('<II',b,112)==(DIR,POOL)

def tail(raw,base):
    ts=[]
    for i in (0,1):
        b=raw[base+i*B:base+(i+1)*B]
        if m2.sealed(b,b'RNTFPT01'):
            common(b,b'RNTFPT01',base);g,ep,m,p=struct.unpack_from('<QQQQ',b,64);assert (g-1)%2==i
            ts.append((g,ep,m,p,i))
    return max(ts)

def cert(raw,base,epoch):
    p=marker(base,epoch);b=raw[p:p+B]
    if not m2.sealed(b,b'RNTFPC01') or u64(b,64)!=epoch:return None
    common(b,b'RNTFPC01',base);ep,first,start,n,data,h,total=struct.unpack_from('<QQQIIII',b,64)
    assert 1<=n<=8 and n<=data<=n*32 and h==(128+40*n+16*data+B-1)//B and total==data+h<=POOL
    head=b''.join(raw[payload(base,start+i):payload(base,start+i)+B] for i in range(h));assert m2.crc32c(head)==u32(b,104)
    common(head,b'RNTFPH01',base);assert struct.unpack_from('<QQQIIII',head,64)==(ep,first,start,n,data,h,total)
    item=128+40*n;cursor=start+h;rows=[]
    for i in range(n):
        owner,seq,off,length,count=struct.unpack_from('<QQQQI',head,128+40*i);assert 1<=count<=32 and length==count*B and off%B==0
        addresses=[];blocks=[]
        for k in range(count):
            target,crc=struct.unpack_from('<QI',head,item);p=payload(base,cursor);d=raw[p:p+B];assert m2.crc32c(d)==crc
            addresses.append(target);blocks.append(d);item+=16;cursor+=1
        rows.append((owner,seq,off,length,addresses,b''.join(blocks)))
    assert cursor==start+total and not any(head[item:]);return (ep,first,start,n,data,h,total,rows)

def first8(info,raw,multi=False):
    _,_,base,owners,_=info;c=cert(raw,base,1)
    for i in range(2,DIR+1):assert cert(raw,base,i) is None
    if c is None:return False
    assert c[:7]==(1,1,0,8,8,1,9)
    expected={}
    for i in range(8):
        name,off=q.location(i,multi);num,seq,ds,_=owners[name];expected[(num,off)]=(seq,[ds[off//B]],q.payload(i))
    for owner,seq,off,length,ds,d in c[7]:assert length==B and expected.pop((owner,off))==(seq,ds,d)
    assert not expected;return True

HIGHWATER=False
def guest(mode,img,cut=False,fault=None):
    q.frag.guard();d=img.parent;kind=('redo-packed-high-' if HIGHWATER else 'redo-packed-')+mode;arc=vm.initramfs(kind,d);log=d/(mode+'.log')
    vm.qemu(arc,[img],log,writable=True,cut_marker='REDO_PACKED_CUT_READY' if cut else None,fault_config=fault)
    s=log.read_text();assert ('REDO_PACKED_CUT_READY' if cut else 'REDO_PACKED_GUEST=PASS') in s,s[-3000:];vm.persist(log,kind);return s

def exact(info,img,data,retired):
    src,seed,base,owners,_=info;raw=img.read_bytes();a.exact_data(seed,raw,base,owners,data)
    assert tail(raw,base)[2]==retired
    for name,owner in owners.items():assert a.owner(img,name)==owner
    assert m2.mapping(img,m2.JNAME)==[(0,base,J)]

def stats(s,count,part=B,multi=False,expect_group=True,pressure=False):
    v=re.search(r'RNTFS_REDO_EPOCH_QUEUE h1=(\d+) h2=(\d+) h3=(\d+) h4=(\d+) h5=(\d+) h6=(\d+) h7=(\d+) h8=(\d+) fallback=(\d+) terminal=(\d+) max_ready=(\d+) max_active=(\d+) ticket_waits=(\d+)',s);assert v,s[-3000:];vals=list(map(int,v.groups()));hist=vals[:8];fall,term,ready,active,wait=vals[8:]
    b=re.search(r'RNTFS_REDO_PACKED peak_epochs=(\d+) peak_members=(\d+) peak_payload=(\d+) epochs=(\d+) headers=(\d+) payload=(\d+) retires=(\d+)',s);assert b,s[-3000:];peak_e,peak_m,peak_p,epochs,headers,payloads,retires=map(int,b.groups())
    groups=sum(hist[1:]);members=sum((i+1)*hist[i] for i in range(1,8));assert f'RNTFS_REDO_EPOCH groups={groups} members={members}' in s
    assert sum((i+1)*v for i,v in enumerate(hist))==count and epochs==sum(hist) and headers==epochs and payloads==headers+count*(part//B)
    assert peak_e<=DIR and peak_m<=112 and peak_p<=POOL and not fall and active<=16 and ready<=16 and retires<=epochs
    assert ('RNTFS_REDO_PACKED_POLICY highwater=1 dir_trigger=12 payload_trigger=193' if HIGHWATER else 'RNTFS_REDO_PACKED_POLICY highwater=0 dir_trigger=7 payload_trigger=129') in s
    if expect_group:assert groups>0 and peak_e>=2 and peak_m>8,(hist,peak_e,peak_m)
    if pressure:assert term>0 and wait>0 and active==16 and count==0
    else:assert term==0
    if multi:assert re.search(r'RNTFS_REDO_EPOCH_MULTIOWNER groups=([1-9]\d*)',s)
    print('actual packed histogram',hist,'groups',groups,'peak epochs/members/payload',peak_e,peak_m,peak_p,'epochs/headers/payload/retires',epochs,headers,payloads,retires,flush=True);return hist

def post_trace(s,base):
    t=s.split('QUEUE_TRACE_BEGIN',1)[1].split('QUEUE_TRACE_END',1)[0];fs=list(re.finditer(r'block_rq_complete: \d+,\d+ F\w* \(\) \d+ \+ 0 .*?\[(-?\d+)\]',t));assert [x.group(1) for x in fs]==['0','-5'],t
    expected=set(range(payload(base,0)//512,payload(base,0)//512+9*8));seen=set();markers=0
    for w in re.finditer(r'block_rq_complete: \d+,\d+ W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t):
        sec,n,err=map(int,w.groups())
        if n==0:assert sec==0 and any(f.start()<w.start() and int(f.group(1))==err for f in fs);continue
        assert err==0
        if sec==marker(base,1)//512 and n==8:markers+=1;assert fs[0].start()<w.start()<fs[1].start()
        else:
            covered=set(range(sec,sec+n));assert not seen&covered and covered<=expected and w.start()<fs[0].start();seen|=covered
    assert seen==expected and markers==1,t;print('actual packed 9 payload blocks complete before FF0, one cert WRITE, postflush FF−5',flush=True)

def main():
    assert os.geteuid()!=0;os.chdir(vm.ROOT);q.frag.guard();p=argparse.ArgumentParser();p.add_argument('--delayed',action='store_true');p.add_argument('--highwater',action='store_true');p.add_argument('--resume-suite',type=pathlib.Path);args=p.parse_args();module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes()
    for mark in (b'RNTFS_TEST_EPOCH_QUEUE_DELAY',b'RNTFS_REDO_TEST_SNAPSHOT_DELAY'):assert (mark in mod)==args.delayed
    global HIGHWATER;HIGHWATER=args.highwater
    pre=('redo-packed-high-' if HIGHWATER else 'redo-packed-')+('delayed-' if args.delayed else 'normal-')+'suite-'
    if args.resume_suite:root=args.resume_suite.resolve();assert root.parent==vm.TMP.resolve() and root.name.startswith(pre)
    else:root=pathlib.Path(tempfile.mkdtemp(prefix=pre,dir=vm.TMP))
    print('PACKED_SUITE_DIR',root,'MODULE_SHA',module,flush=True);single=q.source_info();multi=q.source_info(True)
    def stage(tag,info,mode,cut=False,fault=None,sector=None,source=None):
        src=info[0] if source is None else source;d=root/tag;img=d/'volume.img'
        if d.exists():
            img=vm.regular(img);assert vm.sha(vm.regular(d/'root'/'rust_ntfs.ko'))==module;s=(d/(mode+'.log')).read_text();assert ('REDO_PACKED_CUT_READY' if cut else 'REDO_PACKED_GUEST=PASS') in s;return img,s
        img=m2.clone(root,tag,src);cfg=None
        if fault is not None:cfg=d/'fault.conf';e.conf(cfg,fault,sector)
        return img,guest(mode,img,cut,cfg)
    opt,_=stage('options',single,'options');exact(single,opt,single[4],0)
    if not args.delayed:
        img,s=stage('clean',single,'clean');exact(single,img,q.contents(single[4],15),128);stats(s,128)
        img,s=stage('large',single,'large');exact(single,img,q.contents(single[4],7,part=4*B),64);stats(s,64,part=4*B)
        img,s=stage('multi-clean',multi,'multi-clean');exact(multi,img,q.contents(multi[4],15,multi=True),128);stats(s,128,multi=True)
        img,s=stage('control',single,'control');raw=img.read_bytes();d=a.raw_data(raw,single[3][a.A]);old=single[4][a.A];assert d in (q.payload(0)+old[B:],q.payload(1)+old[B:]);exact(single,img,{a.A:d},2);assert stats(s,2,expect_group=False)==[2,0,0,0,0,0,0,0]
        img,s=stage('serial',single,'serial');exact(single,img,q.contents(single[4],n=1),1);assert stats(s,1,expect_group=False)==[1,0,0,0,0,0,0,0]
    else:
        for tag,info,mult in (('cut',single,False),('multi-cut',multi,True)):
            img,s=stage(tag,info,tag,True);raw=img.read_bytes();assert tail(raw,info[2])[2]==0 and first8(info,raw,mult);a.exact_data(info[1],raw,info[2],info[3],info[4]);assert 'QUEUE_ALL_ACK=8' in s
            rec,_=stage(tag+'-recovery',info,'recover-multi-new' if mult else 'recover-new',source=img);exact(info,rec,q.contents(info[4],multi=mult),8);print('actual packed first8 old HOME after ACK + exact native',tag,flush=True)
        base=single[2];new=q.contents(single[4]);first=single[3][a.A][2][0]
        for label,sector in (('payload',payload(base,0)//512),('marker',marker(base,1)//512),('postflush',0),('worker',first//512),('tail',(base+(1-tail(opt.read_bytes(),base)[4])*B)//512)):
            src=opt if label in ('postflush','worker','tail') else single[0];img,s=stage(label+'-fail',single,label+'-fail',True,label,sector,src);raw=img.read_bytes();assert tail(raw,base)[2]==0;valid=first8(single,raw)
            if label in ('payload','marker','postflush'):
                assert 'QUEUE_ALL_EIO=8' in s and 'RNTFS_EPOCH_QUEUE_FAILED members=8' in s;a.exact_data(single[1],raw,base,single[3],single[4]);
                if label=='postflush':assert valid;post_trace(s,base)
                else:assert not valid and re.search(fr'I/O error, dev vda, sector {sector} op 0x1:\(WRITE\)',s)
            else:
                assert valid and 'QUEUE_ALL_ACK=8' in s and 'PASS: background failure after all ACK' in s;assert re.search(fr'I/O error, dev vda, sector {sector} op 0x1:\(WRITE\)',s);changed=q.mixed(single,img,new);assert changed==8 if label=='tail' else 0<=changed<=7;print('actual packed post-ACK',label,'new raw blocks',changed,flush=True)
            rec,_=stage(label+'-recovery',single,'recover-new' if valid else 'recover-old',source=img);exact(single,rec,new if valid else single[4],8 if valid else 0);print('actual packed',label,'cert',valid,'exact native recovery',flush=True)
        sector=payload(base,0)//512;img,s=stage('pressure',single,'pressure',True,'payload',sector);raw=img.read_bytes();assert tail(raw,base)[2]==0 and not first8(single,raw);a.exact_data(single[1],raw,base,single[3],single[4]);assert 'QUEUE_ALL_EIO=24' in s and re.search(fr'I/O error, dev vda, sector {sector} op 0x1:\(WRITE\)',s);stats(s,0,expect_group=False,pressure=True);rec,_=stage('pressure-recovery',single,'recover-old',source=img);exact(single,rec,single[4],0)
    assert vm.sha(single[0])==q.SINGLE_SHA and vm.sha(multi[0])==q.MULTI_SHA and vm.sha(vm.ROOT/'rust_ntfs.ko')==module;print('PACKED_SUITE=PASS',root,flush=True)
if __name__=='__main__':main()
