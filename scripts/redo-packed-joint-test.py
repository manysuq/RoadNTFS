#!/usr/bin/env python3
"""Strict joint packed full-prefix + rounded-partial fused write, exact private QEMU/raw recovery proof."""
import argparse, importlib.util, os, pathlib, re, struct, tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
pck=load('redo-packed-test');q=pck.q;a=q.a;m2=q.m2;B=4096;DIR=14;POOL=258

def locations(i,multi,step):
    name=a.C if multi and i>=4 else a.A
    base=(i%4)*(q.SIZE//4) if multi else i*(q.SIZE//8)
    return name,base+(0 if step==0 else B-7),3*B if step==0 else B+17

def wanted(info,step,multi=False,single=False):
    assert not single;d={name:bytearray(b) for name,b in info[4].items()}
    for t in (0,) if step==0 else (0,step):
        for i in range(8):
            name,off,n=locations(i,multi,t);d[name][off:off+n]=q.payload(i,t,n)
    return {k:bytes(v) for k,v in d.items()}

def check_cert(info,raw,epoch,step,multi=False,single=False):
    assert not single;_,_,base,owners,_=info;at=pck.marker(base,epoch);b=raw[at:at+B]
    if not m2.sealed(b,b'RNTFPC01') or pck.u64(b,64)!=epoch:return False
    pck.common(b,b'RNTFPC01',base);fields=struct.unpack_from('<QQQIIII',b,64)
    assert fields==(epoch,1+(epoch-1)*8,(epoch-1)*25,8,24,1,25),fields
    start=fields[2];h_at=pck.payload(base,start);h=raw[h_at:h_at+B];assert m2.crc32c(h)==pck.u32(b,104)
    pck.common(h,b'RNTFPH01',base);assert struct.unpack_from('<QQQIIII',h,64)==fields
    expected={};want=wanted(info,step,multi)
    for i in range(8):
        name,off,n=locations(i,multi,step);num,seq,ds,_=owners[name];block=off//B;expected[(num,off)]=(seq,n,ds[block:block+3],want[name][block*B:(block+3)*B])
    cursor=start+1;item=128+40*8
    for i in range(8):
        owner,seq,off,length,count=struct.unpack_from('<QQQQI',h,128+40*i);assert count==3
        ownseq,n,plan,data=expected.pop((owner,off));assert (seq,length)==(ownseq,n)
        for j,target in enumerate(plan):
            ds,crc=struct.unpack_from('<QI',h,item);d_at=pck.payload(base,cursor);d=raw[d_at:d_at+B];assert ds==target and m2.crc32c(d)==crc and d==data[j*B:(j+1)*B]
            item+=16;cursor+=1
    assert not expected and not any(h[item:]);return True

def guest(mode,img,cut=False,fault=None):
    q.frag.guard();d=img.parent;kind='redo-packed-joint-'+mode;arc=vm.initramfs(kind,d);log=d/(mode+'.log')
    vm.qemu(arc,[img],log,writable=True,cut_marker='REDO_PACKED_CUT_READY' if cut else None,fault_config=fault)
    s=log.read_text();assert ('REDO_PACKED_CUT_READY' if cut else 'REDO_PACKED_GUEST=PASS') in s,s[-3000:];vm.persist(log,kind);return s

def exact(info,img,data,retired):
    pck.exact(info,img,data,retired)

def flush_conf(path,second):
    seq=[('write_aio',1,2),('flush_to_disk',2,3),('write_aio',3,4),('flush_to_disk',4,5),('write_aio',5,6)]
    if second:seq += [('flush_to_disk',6,7),('write_aio',7,8)]
    text=''.join(f'[set-state]\nevent = "{event}"\nstate = "{old}"\nnew_state = "{new}"\n' for event,old,new in seq)
    text+=f'[inject-error]\nevent = "flush_to_disk"\niotype = "flush"\nstate = "{8 if second else 6}"\nerrno = "5"\nonce = "on"\nimmediately = "on"\n';vm.exclusive(path,data=text.encode())

def trace_parts(s,label='FUSE_TRACE'):
    t=s.split(label+'_BEGIN',1)[1].split(label+'_END',1)[0]
    fs=list(re.finditer(r'block_rq_complete: \d+,\d+ F\w* \(\) \d+ \+ 0 .*?\[(-?\d+)\]',t))
    ws=[]
    for m in re.finditer(r'block_rq_complete: \d+,\d+ W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t):
        sec,n,err=map(int,m.groups())
        if n==0:assert sec==0 and any(f.start()<m.start() and int(f.group(1))==err for f in fs);continue
        ws.append((m.start(),sec,n,err))
    return t,fs,ws

def expected_sectors(info,single=False,multi=False):
    assert not single;base,owners=info[2],info[3];home=set()
    for i in range(8):
        name,off,n=locations(i,multi,0)
        for p in owners[name][2][off//B:off//B+3]:home.update(range(p//512,p//512+8))
    pl=pck.payload(base,25)//512;payload=set(range(pl,pl+25*8));tail=base//512;marker=pck.marker(base,2)//512;pub=set(range(tail,tail+8))|set(range(marker,marker+8))
    return home,payload,pub

def trace_exact(s,info,kind,single=False,multi=False):
    t,fs,ws=trace_parts(s);home,payload,pub=expected_sectors(info,single,multi);assert ws,t
    status=[int(f.group(1)) for f in fs]
    if kind in ('cut','firstflush','secondflush'):
        assert status==({'cut':[0,0], 'firstflush':[-5], 'secondflush':[0,-5]}[kind]),t
        first=set();second=set()
        for at,sec,n,err in ws:
            covered=set(range(sec,sec+n));assert err==0,t
            if at<fs[0].start():assert not first&covered and covered<=home|payload;first|=covered
            else:assert len(fs)==2 and at<fs[1].start() and not second&covered and covered<=pub;second|=covered
        assert first==home|payload and second==(set() if kind=='firstflush' else pub),t
        print('actual fused trace',kind,'home+payload sectors',len(first),'publication sectors',len(second),'flush',status,flush=True)
    elif kind in ('tail','cert'):
        assert status==[0],t
        first=set();failed=[]
        for at,sec,n,err in ws:
            covered=set(range(sec,sec+n))
            if at<fs[0].start():assert err==0 and not first&covered and covered<=home|payload;first|=covered
            else:
                assert covered<=pub
                if err:failed.append((sec,n,err))
        assert first==home|payload and failed,t
    elif kind=='warm':
        assert status==[0,-5],t
        trace_exact(s,info,'secondflush')
        t,fs,ws=trace_parts(s,'WARM_TRACE');assert fs and int(fs[0].group(1))==0 and ws and all(fs[0].start()<at for at,_,_,_ in ws),t
        print('actual same-device warm selected frontier FLUSH before HOME',flush=True)

def main():
    assert os.geteuid()!=0;os.chdir(vm.ROOT);q.frag.guard();p=argparse.ArgumentParser();p.add_argument('--delayed',action='store_true');p.add_argument('--resume-suite',type=pathlib.Path);args=p.parse_args();module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes()
    for mark in (b'RNTFS_TEST_EPOCH_QUEUE_DELAY',b'RNTFS_TEST_PACKED_FUSION'):assert (mark in mod)==args.delayed
    assert b'RNTFS_REDO_TEST_SNAPSHOT_DELAY' not in mod
    pre='redo-packed-joint-'+('delayed-' if args.delayed else 'normal-')+'suite-'
    if args.resume_suite:root=args.resume_suite.resolve();assert root.parent==vm.TMP.resolve() and root.name.startswith(pre)
    else:root=pathlib.Path(tempfile.mkdtemp(prefix=pre,dir=vm.TMP))
    print('FUSION_SUITE_DIR',root,'MODULE_SHA',module,flush=True);single=q.source_info();multi=q.source_info(True)
    def stage(tag,info,mode,cut=False,fault=None,source=None):
        src=info[0] if source is None else source;d=root/tag;img=d/'volume.img'
        if d.exists():
            img=vm.regular(img);assert vm.sha(vm.regular(d/'root'/'rust_ntfs.ko'))==module;s=(d/(mode+'.log')).read_text();assert ('REDO_PACKED_CUT_READY' if cut else 'REDO_PACKED_GUEST=PASS') in s;return img,s
        img=m2.clone(root,tag,src);cfg=None
        if fault is not None:
            cfg=d/'fault.conf';k,sector=fault
            if k in ('firstflush','secondflush'):flush_conf(cfg,k=='secondflush')
            else:q.e.conf(cfg,'payload',sector)
        return img,guest(mode,img,cut,cfg)
    opt,_=stage('options',single,'options');exact(single,opt,single[4],0)
    if not args.delayed:
        img,s=stage('clean',single,'clean');exact(single,img,wanted(single,15),128);assert re.search(r'PACK_FUSIONS=(\d+)',s);print('actual normal occupancy fusion',re.findall(r'PACK_FUSIONS=(\d+)',s),flush=True)
    else:
        mopt,_=stage('multi-options',multi,'options');exact(multi,mopt,multi[4],0)
        for tag,info,mult,partial,seed in (('cut',single,False,False,opt),('multi-cut',multi,True,False,mopt)):
            n=1 if partial else 8;img,s=stage(tag,info,tag,True,source=seed);raw=img.read_bytes();assert pck.tail(raw,info[2])[1:4]==(1,n,25);assert check_cert(info,raw,1,0,mult,partial) and check_cert(info,raw,2,1,mult,partial);a.exact_data(info[1],raw,info[2],info[3],wanted(info,0,mult,partial));assert f'FUSE_PRIOR_ACK={n}' in s and f'FUSE_NEW_ACK={n}' in s;trace_exact(s,info,'cut',partial,mult)
            mode='recover-'+('multi-' if mult else 'single-' if partial else '')+'new';rec,_=stage(tag+'-recover',info,mode,source=img);exact(info,rec,wanted(info,1,mult,partial),2*n);print('actual fused prior full HOME + pending partial NEW exact edge bytes/native',tag,flush=True)
        base=single[2];old=single[4];prior=wanted(single,0);new=wanted(single,1);targets=single[3][a.A][2]
        for label,sector in (('home',targets[0]//512),('payload',pck.payload(base,25)//512),('firstflush',0),('tail',base//512),('cert',pck.marker(base,2)//512),('secondflush',0)):
            img,s=stage(label+'-fail',single,label+'-fail',True,(label,sector),opt);raw=img.read_bytes();tail=pck.tail(raw,base);assert tail[1:4] in ((0,0,0),(1,8,25));assert check_cert(single,raw,1,0);valid=check_cert(single,raw,2,1);assert 'FUSE_PRIOR_ACK=8' in s and 'QUEUE_ALL_EIO=8' in s and 'FUSE_NEW_ACK=' not in s
            if label in ('home','payload','firstflush'):assert not valid and tail[2]==0;changed=q.mixed(single,img,prior);print('actual fused first phase failure prior home blocks',label,changed,flush=True)
            else:a.exact_data(single[1],raw,base,single[3],prior)
            if label=='cert':assert not valid
            if label=='secondflush':assert valid and tail[2]==8
            if label in ('home','payload','tail','cert'):
                # Actual positive WRITE fault; a merged request may start
                # earlier than the selected sector, use exact trace extent.
                _,_,ws=trace_parts(s);assert any(sec<=sector<sec+n and err==-5 for _,sec,n,err in ws),s[-4000:]
            if label in ('firstflush','tail','cert','secondflush'):trace_exact(s,single,label)
            rec,_=stage(label+'-recover',single,'recover-new' if valid else 'recover-prior',source=img);exact(single,rec,new if valid else prior,16 if valid else 8);print('actual fused error',label,'tail',tail[2],'new cert',valid,'exact native',flush=True)
        img,s=stage('warm',single,'warm',False,('secondflush',0),opt);exact(single,img,new,16);trace_exact(s,single,'warm')
    assert vm.sha(single[0])==q.SINGLE_SHA and vm.sha(multi[0])==q.MULTI_SHA and vm.sha(vm.ROOT/'rust_ntfs.ko')==module;print('PACKED_JOINT_SUITE=PASS',root,flush=True)
if __name__=='__main__':main()
