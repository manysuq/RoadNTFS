#!/usr/bin/env python3
"""Witnessed packed v2 shadow retirement on private regular QEMU clones only."""
import argparse, importlib.util, os, pathlib, re, struct, tempfile
import run as vm

def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
f=load('redo-packed-fusion-test');pck=f.pck;q=f.q;a=q.a;m2=q.m2;B=4096;DIR=14;POOL=258;J=(2+DIR+POOL)*B
V1=pathlib.Path.home()/'projects/rust-ntfs-kernel-packed-payload-batch/tmp/redo-packed-pool-normal-suite-8ffxg7s9/options/volume.img'
V1_SHA='4b1265dcb5c4ba17bd58d59414245e9a2e95318c98ee33a5a07998ff45790ed4'
OLD_MODULE_SHA='3e4e1387bd792775028a5abd1bcfa8ab81f8cb5c423fff5016051738a237e8d6'

def common(raw,b,magic,base):
    assert b[:8]==magic and pck.u32(b,8)==2 and not any(b[12:16]) and not any(b[58:64])
    assert (pck.u64(b,16),pck.u64(b,24))==(base,J) and struct.unpack_from('<II',b,112)==(DIR,POOL)
    assert pck.u64(b,40)==pck.u64(raw,72) and 16<=pck.u64(b,48) and struct.unpack_from('<H',b,56)[0]>0

def tail(raw,base):
    ts=[]
    for i in (0,1):
        b=raw[base+i*B:base+(i+1)*B]
        if m2.sealed(b,b'RNTFPT02'):
            common(raw,b,b'RNTFPT02',base);g,ep,n,p=struct.unpack_from('<QQQQ',b,64);assert (g-1)%2==i and not any(b[96:112])
            req=struct.unpack_from('<QQQ',b,120);fps=struct.unpack_from('<14I',b,144);assert not any(b[200:B-4])
            if req[0]==0:assert req==(0,0,0) and not any(fps)
            else:assert 0<req[0]-ep<DIR and not any(fps[req[0]-ep:])
            ts.append((g,ep,n,p,i,req,fps))
    t=max(ts)
    for k in range(t[5][0]-t[1] if t[5][0] else 0):
        epoch=t[1]+1+k;pos=pck.marker(base,epoch);b=raw[pos:pos+B];assert m2.sealed(b,b'RNTFPC02') and pck.u64(b,64)==epoch and pck.u32(b,B-4)==t[6][k]
        if epoch==t[5][0]:assert (pck.u64(b,72)+pck.u32(b,88)-1,pck.u64(b,80)+pck.u32(b,100))==t[5][1:]
    return t

def cert(raw,base,epoch):
    pos=pck.marker(base,epoch);b=raw[pos:pos+B]
    if not m2.sealed(b,b'RNTFPC02') or pck.u64(b,64)!=epoch:return None
    common(raw,b,b'RNTFPC02',base);fields=struct.unpack_from('<QQQIIII',b,64);ep,first,start,n,data,h,total=fields
    assert 1<=n<=8 and n<=data<=n*32 and h==(128+40*n+16*data+B-1)//B and total==data+h<=POOL and not any(b[108:112]) and not any(b[120:B-4])
    head=b''.join(raw[pck.payload(base,start+i):pck.payload(base,start+i)+B] for i in range(h));assert m2.crc32c(head)==pck.u32(b,104)
    common(raw,head,b'RNTFPH02',base);assert struct.unpack_from('<QQQIIII',head,64)==fields and not any(head[104:112]) and not any(head[120:128])
    item=128+40*n;cursor=start+h;rows=[];targets=set()
    for i in range(n):
        owner,seq,off,length,count=struct.unpack_from('<QQQQI',head,128+40*i);assert 0<length<=32*B and count==((off%B+length+B-1)//B)<=32 and not any(head[128+40*i+36:128+40*i+40]);ds=[];blocks=[]
        for k in range(count):
            target,crc=struct.unpack_from('<QI',head,item);p=pck.payload(base,cursor);d=raw[p:p+B];assert m2.crc32c(d)==crc and target not in targets and not any(head[item+12:item+16]);targets.add(target);ds.append(target);blocks.append(d);item+=16;cursor+=1
        rows.append((owner,seq,off,length,ds,b''.join(blocks)))
    assert cursor==start+total and not any(head[item:]);return (*fields,rows)

def shape(i,step,partial=False,multi=False,wide=False,disjoint=False):
    name=a.C if multi and i>=4 else a.A
    off=(i%4)*(q.SIZE//4) if multi else i*(q.SIZE//8)
    if disjoint:off=(step*8+i)*B
    if partial:return name,off+(0 if step<2 else B-7),3*B if step<2 else B+17
    return name,off,4*B if wide else B

def wanted(info,steps,partial=False,multi=False,wide=False,disjoint=False):
    data={n:bytearray(b) for n,b in info[4].items()}
    for step in range(steps):
        for i in range(8):
            name,off,l=shape(i,step,partial,multi,wide,disjoint);data[name][off:off+l]=q.payload(i,step,l)
    return {n:bytes(b) for n,b in data.items()}

def check_group(info,raw,epoch,step,partial=False,multi=False,wide=False):
    c=cert(raw,info[2],epoch)
    if c is None:return False
    data=24 if partial else 32 if wide else 8;stride=data+1
    assert c[:7]==(epoch,1+(epoch-1)*8,(epoch-1)*stride,8,data,1,stride),c[:7]
    expected={};want=wanted(info,step+1,partial,multi,wide)
    for i in range(8):
        name,off,l=shape(i,step,partial,multi,wide);num,seq,ds,_=info[3][name];lo=off//B;count=(off%B+l+B-1)//B;expected[(num,off)]=(seq,l,list(ds[lo:lo+count]),want[name][lo*B:(lo+count)*B])
    for owner,seq,off,length,ds,data in c[7]:assert expected.pop((owner,off))==(seq,length,ds,data)
    assert not expected;return True

def exact(info,img,data,retired):
    raw=img.read_bytes();a.exact_data(info[1],raw,info[2],info[3],data);t=tail(raw,info[2]);assert t[2]==retired and t[5]==(0,0,0)
    for n,o in info[3].items():assert a.owner(img,n)==o
    assert m2.mapping(img,m2.JNAME)==[(0,info[2],J)]
    return t

def sectors(pos,blocks=1):return set(range(pos//512,pos//512+blocks*8))
def phase_check(s,label,sets,flushes,error=None):
    t,fs,ws=f.trace_parts(s,label);status=[int(x.group(1)) for x in fs];assert status==flushes,(status,t)
    seen=[set() for _ in sets];errors=[]
    for at,sec,n,err in ws:
        i=sum(z.start()<at for z in fs);assert i<len(sets),(i,t);p=set(range(sec,sec+n));assert not seen[i]&p and p<=sets[i],(i,sec,n,t);seen[i]|=p
        if err:errors.append((sec,n,err))
    assert seen==sets,(list(map(len,seen)),list(map(len,sets)),t)
    if error is None:assert not errors,t
    else:assert len(errors)>=1 and any(sec<=error<sec+n and err==-5 for sec,n,err in errors),t
    print('actual trace',label,'sectors',list(map(len,seen)),'flush',status,'positive errors',errors,flush=True)

def warm_trace(s):
    t,fs,ws=f.trace_parts(s,'WARM_TRACE');assert fs and int(fs[0].group(1))==0 and ws and all(fs[0].start()<at for at,_,_,_ in ws),t
    print('actual warm required frontier stabilized before first HOME write',flush=True)

def flush_conf(path,n):
    seq=[]
    for i in range(n):
        seq.append(('write_aio',2*i+1,2*i+2))
        if i<n-1:seq.append(('flush_to_disk',2*i+2,2*i+3))
    text=''.join(f'[set-state]\nevent = "{event}"\nstate = "{old}"\nnew_state = "{new}"\n' for event,old,new in seq)
    text+=f'[inject-error]\nevent = "flush_to_disk"\niotype = "flush"\nstate = "{2*n}"\nerrno = "5"\nonce = "on"\nimmediately = "on"\n';vm.exclusive(path,data=text.encode())

def main():
    assert os.geteuid()!=0;os.chdir(vm.ROOT);q.frag.guard();p=argparse.ArgumentParser();p.add_argument('--delayed',action='store_true');p.add_argument('--resume-suite',type=pathlib.Path);args=p.parse_args();module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes()
    for mark in (b'RNTFS_TEST_EPOCH_QUEUE_DELAY',b'RNTFS_TEST_PACKED_SHADOW'):assert (mark in mod)==args.delayed
    assert b'RNTFS_REDO_TEST_SNAPSHOT_DELAY' not in mod
    old=vm.regular(vm.TMP/'packed-v1-control.ko');assert vm.sha(old)==OLD_MODULE_SHA
    prefix='redo-packed-shadow-'+('delayed-' if args.delayed else 'normal-')+'suite-'
    if args.resume_suite:root=args.resume_suite.resolve();assert root.parent==vm.TMP.resolve() and root.name.startswith(prefix)
    else:root=pathlib.Path(tempfile.mkdtemp(prefix=prefix,dir=vm.TMP))
    print('SHADOW_ROOT',root,'SHA',module,flush=True);single=q.source_info();multi=q.source_info(True)
    def stage(tag,info,mode,cut=False,fault=None,source=None,old_module=None,corrupt=None):
        src=info[0] if source is None else source;d=root/tag;img=d/'volume.img';kind='redo-packed-shadow-'+mode;log=d/(mode+'.log');sha=OLD_MODULE_SHA if old_module is not None else module
        if d.exists():
            img=vm.regular(img);assert vm.sha(vm.regular(d/'root'/'rust_ntfs.ko'))==sha;s=log.read_text();assert ('REDO_PACKED_CUT_READY' if cut else 'REDO_PACKED_GUEST=PASS') in s,s[-3000:];return img,s
        img=m2.clone(root,tag,src);cfg=None
        if corrupt is not None:
            assert 0<=corrupt<img.stat().st_size
            with vm.regular(img).open('r+b') as handle:handle.seek(corrupt);b=handle.read(1);handle.seek(corrupt);handle.write(bytes([b[0]^1]));handle.flush();os.fsync(handle.fileno())
        if fault is not None:
            cfg=d/'fault.conf';k,n=fault
            if k=='flush':flush_conf(cfg,n)
            else:q.e.conf(cfg,'payload',n)
        arc=vm.initramfs(kind,d,old_module);vm.qemu(arc,[img],log,writable=True,cut_marker='REDO_PACKED_CUT_READY' if cut else None,fault_config=cfg);s=log.read_text();assert ('REDO_PACKED_CUT_READY' if cut else 'REDO_PACKED_GUEST=PASS') in s,s[-5000:];vm.persist(log,kind);return img,s
    opt,_=stage('options',single,'options');exact(single,opt,single[4],0)
    if not args.delayed:
        for mode,partial,wide in [('clean',False,False),('clean-fused',False,True),('clean-wide',False,True),('clean-partial',True,False)]:
            img,s=stage(mode,single,mode);exact(single,img,wanted(single,32,partial,wide=wide),256);assert any(int(x)>0 for x in re.findall(r'SHADOW_RETIRES=(\d+)',s));print(mode,re.findall(r'SHADOW_(?:RETIRES|BLOCKS|FUSIONS)=\d+',s),flush=True)
        v1=vm.regular(V1);assert vm.sha(v1)==V1_SHA
        img,s=stage('v1-refused-by-v2',single,'reject-v1',source=v1);assert img.read_bytes()==v1.read_bytes();assert not f.trace_parts(s,'REFUSE_TRACE')[2]
        img,s=stage('v2-refused-by-v1',single,'reject-v2',source=opt,old_module=old);assert img.read_bytes()==opt.read_bytes();assert not f.trace_parts(s,'REFUSE_TRACE')[2]
    else:
        mopt,_=stage('multi-options',multi,'multi-options');exact(multi,mopt,multi[4],0)
        base=single[2];tp=sectors(base);payload2=sectors(pck.payload(base,9),9);cert2=sectors(pck.marker(base,2));payload3=sectors(pck.payload(base,18),9);cert3=sectors(pck.marker(base,3))
        img,s=stage('stand-cut',single,'stand-cut',True,source=opt);raw=img.read_bytes();t=tail(raw,base);assert t[1:4]==(1,8,9) and t[5]==(2,16,18) and 'SHADOW_SECOND_ACK=8' in s;assert check_group(single,raw,1,0) and check_group(single,raw,2,1);a.exact_data(single[1],raw,base,single[3],single[4]);phase_check(s,'SHADOW_TRACE',[payload2,cert2,tp],[0,0,0]);rec,_=stage('stand-recover',single,'recover-two',source=img);exact(single,rec,wanted(single,2),16)
        # Ordinary accidental corruption of the required retained terminal
        # cert/header/data. Exact disposable clone only; no native mount of
        # an unrecovered private log. No write on refusal is mandatory.
        for name,pos in [('cert',pck.marker(base,2)),('header',pck.payload(base,9)),('data',pck.payload(base,10))]:
            broken,s=stage('required-'+name,single,'reject-required',source=img,corrupt=pos);expect=bytearray(raw);expect[pos]^=1;assert broken.read_bytes()==expect;assert not f.trace_parts(s,'REFUSE_TRACE')[2];print('required',name,'corruption refused without writes',flush=True)
        for name,kind,n in [('stand-tail-fail','write',base//512),('stand-flush-fail','flush',5)]:
            bad,s=stage(name,single,name,True,(kind,n),opt);raw=bad.read_bytes();t=tail(raw,base);assert t[1:4] in ((0,0,0),(1,8,9)) and t[5] in ((0,0,0),(2,16,18));assert check_group(single,raw,1,0) and check_group(single,raw,2,1);assert 'SHADOW_WRITE_ACK=8' in s;a.exact_data(single[1],raw,base,single[3],single[4]);phase_check(s,'SHADOW_TRACE',[payload2,cert2,tp],[0,0] if kind=='write' else [0,0,-5],n if kind=='write' else None);rec,_=stage(name+'-recover',single,'recover-two',source=bad);exact(single,rec,wanted(single,2),16)
        warm,s=stage('stand-warm',single,'stand-warm',False,('flush',5),opt);exact(single,warm,wanted(single,2),16);phase_check(s,'SHADOW_TRACE',[payload2,cert2,tp],[0,0,-5]);warm_trace(s)
        for tag,info,mult,partial,seed in [('fused-cut',single,False,False,opt),('fused-multi-cut',multi,True,False,mopt),('fused-partial-cut',single,False,True,opt),('fused-multi-partial-cut',multi,True,True,mopt)]:
            img,s=stage(tag,info,tag,True,source=seed);raw=img.read_bytes();b=info[2];stride=25 if partial else 9;t=tail(raw,b);assert t[1:4]==(1,8,stride) and t[5]==(2,16,2*stride) and 'SHADOW_THIRD_ACK=8' in s
            for i in range(3):assert check_group(info,raw,i+1,i,partial,mult)
            a.exact_data(info[1],raw,b,info[3],info[4]);phase_check(s,'SHADOW_TRACE',[sectors(pck.payload(b,2*stride),stride),sectors(b)|sectors(pck.marker(b,3))],[0,0]);mode='recover-'+('multi-' if mult else '')+('partial-' if partial else '')+'three';rec,_=stage(tag+'-recover',info,mode,source=img);exact(info,rec,wanted(info,3,partial,mult),24)
        for name,kind,n in [('fused-payload-fail','write',pck.payload(base,18)//512),('fused-firstflush-fail','flush',5),('fused-tail-fail','write',base//512),('fused-cert-fail','write',pck.marker(base,3)//512),('fused-secondflush-fail','flush',6)]:
            bad,s=stage(name,single,name,True,(kind,n),opt);raw=bad.read_bytes();t=tail(raw,base);assert t[1:4] in ((0,0,0),(1,8,9)) and t[5] in ((0,0,0),(2,16,18));assert check_group(single,raw,1,0) and check_group(single,raw,2,1);valid=check_group(single,raw,3,2);assert 'QUEUE_ALL_EIO=8' in s and 'SHADOW_THIRD_ACK=' not in s;a.exact_data(single[1],raw,base,single[3],single[4]);
            if name=='fused-payload-fail':assert not valid and t[1]==0;phase_check(s,'SHADOW_TRACE',[payload3],[],n)
            elif name=='fused-firstflush-fail':assert not valid and t[1]==0;phase_check(s,'SHADOW_TRACE',[payload3],[-5])
            elif name in ('fused-tail-fail','fused-cert-fail'):phase_check(s,'SHADOW_TRACE',[payload3,tp|cert3],[0],n)
            else:assert valid and t[1]==1;phase_check(s,'SHADOW_TRACE',[payload3,tp|cert3],[0,-5])
            rec,_=stage(name+'-recover',single,'recover-three' if valid else 'recover-two',source=bad);exact(single,rec,wanted(single,3 if valid else 2),24 if valid else 16);print('actual fused publication outcome',name,'tail',t[1],'new cert',valid,flush=True)
        warm,s=stage('fused-warm',single,'fused-warm',False,('flush',6),opt);exact(single,warm,wanted(single,3),24);phase_check(s,'SHADOW_TRACE',[payload3,tp|cert3],[0,-5]);warm_trace(s)
        img,s=stage('disjoint',single,'disjoint',source=opt);exact(single,img,wanted(single,4,disjoint=True),32);assert 'SHADOW_RETIRES=0' in s;home=set();
        for p in single[3][a.A][2][:16]:home|=sectors(p)
        phase_check(s,'DISJOINT_TRACE',[payload2,cert2,home,tp],[0,0,0,0]);print('actual disjoint ordinary HOME retirement',flush=True)
        img,s=stage('wrap',single,'wrap',True,source=opt);raw=img.read_bytes();t=tail(raw,base);assert t[1:4]==(38,304,342) and t[5]==(39,312,351) and 'SHADOW_WRAP_ACK=320' in s;assert check_group(single,raw,39,38) and check_group(single,raw,40,39);a.exact_data(single[1],raw,base,single[3],single[4]);rec,_=stage('wrap-recover',single,'recover-wrap',source=img);exact(single,rec,wanted(single,40),320);print('actual directory and pool wrap with mandatory suffix, native exact',flush=True)
    assert vm.sha(single[0])==q.SINGLE_SHA and vm.sha(multi[0])==q.MULTI_SHA and vm.sha(vm.ROOT/'rust_ntfs.ko')==module and vm.sha(old)==OLD_MODULE_SHA
    print('PACKED_SHADOW_SUITE=PASS',root,flush=True)
if __name__=='__main__':main()
