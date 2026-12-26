#!/usr/bin/env python3
"""Packed pool-only completion batch exact ordinary QEMU/raw proof.
Only disposable cloned regular images. No host device or module operations.
"""
import argparse, importlib.util, os, pathlib, re, tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
f=load('redo-packed-fusion-test');pck=f.pck;q=f.q;a=q.a;m2=q.m2;B=4096
MAX=pathlib.Path.home()/'projects/rust-ntfs-kernel-epoch-bio-queue/tmp/redo-multibio-max-suite-r_lorg_7/prep/volume.img'
MAX_SHA='18964fde36dbcbc01981c2cdeb93c632c1eab07cd871904d6633b27e34870890'
CONTROL_SHA='231d05cebe07f0052ae1c02e9077b1e90750b4859749e3350cb2ced63c044632'

def native_owner(img,name,size=128*B):
    s=vm.run('ntfsinfo','-F','/'+name,img,capture_output=True,text=True).stdout
    num=int(re.search(r'Dumping Inode (\d+)',s).group(1));seq=int(re.search(r'MFT Record Seq\. Numb\.:\s*(\d+)',s).group(1));runs=m2.mapping(img,name);ds=[];off=0
    for v,l,n in runs:
        assert v==off and n>0 and l%B==0 and n%B==0;ds.extend(range(l,l+n,B));off+=n
    assert off==size and len(ds)==len(set(ds))==size//B and num>=16 and seq>0;return num,seq,tuple(ds),runs

def max_info():
    src=vm.regular(MAX);assert vm.sha(src)==MAX_SHA;raw=src.read_bytes();owners={n:native_owner(src,n) for n in a.NAMES};assert set(owners[a.A][2]).isdisjoint(owners[a.C][2]);old={n:a.raw_data(raw,o) for n,o in owners.items()};assert old[a.A]==bytes((17*i+9)%251+1 for i in range(128*B)) and old[a.C]==bytes((23*i+89)%251+1 for i in range(128*B))
    jr=m2.mapping(src,m2.JNAME);base=jr[0][1];assert jr==[(0,base,m2.JLEN)] and not any(raw[base:base+m2.JLEN]);return src,raw,base,owners,old

def location(i,geom):
    if geom=='max':return (a.C if i>=4 else a.A),(i%4)*32*B,32*B
    if geom=='wide':return a.A,i*4*B,4*B
    return a.A,0,32*B

def wanted(info,step,geom):
    data={n:bytearray(b) for n,b in info[4].items()}
    for i in range(1 if geom=='serial' else 8):
        name,off,n=location(i,geom);data[name][off:off+n]=q.payload(i,step,n)
    return {n:bytes(b) for n,b in data.items()}

def exact_bytes(info,raw,data):
    _,seed,base,owners,_=info;expected=bytearray(seed)
    for name,o in owners.items():
        assert len(data[name])==len(o[2])*B
        for i,p in enumerate(o[2]):expected[p:p+B]=data[name][i*B:(i+1)*B]
    expected[base:base+m2.JLEN]=raw[base:base+m2.JLEN];assert raw==expected

def exact(info,img,data,retired,geom='serial'):
    raw=img.read_bytes();exact_bytes(info,raw,data);assert pck.tail(raw,info[2])[2]==retired
    for name,o in info[3].items():assert (native_owner(img,name) if geom=='max' else a.owner(img,name))==o
    assert m2.mapping(img,m2.JNAME)==[(0,info[2],m2.JLEN)]

def check_cert(info,raw,epoch,step,geom):
    c=pck.cert(raw,info[2],epoch);n=1 if geom=='serial' else 8;data=256 if geom=='max' else 32;h=2 if geom=='max' else 1;total=data+h
    if c is None:return False
    assert c[:7]==(epoch,1+(epoch-1)*n,(epoch-1)*total,n,data,h,total),c[:7];expected={}
    for i in range(n):
        name,off,l=location(i,geom);num,seq,ds,_=info[3][name];expected[(num,off)]=(seq,l,list(ds[off//B:(off+l)//B]),q.payload(i,step,l))
    for owner,seq,off,l,ds,d in c[7]:assert expected.pop((owner,off))==(seq,l,ds,d)
    assert not expected;return True

def stats(s,c,b,w,err):
    d={k:int(v) for k,v in re.findall(r'^(POOL_(?:CALLS|BLOCKS|WRAPS|FAILED))=(\d+)$',s,re.M)};assert d==dict(POOL_CALLS=c,POOL_BLOCKS=b,POOL_WRAPS=w,POOL_FAILED=err),d;print('actual pool completion stats',d,flush=True)

def trace(info,s,epoch,total,kind,sector=None):
    t,fs,ws=f.trace_parts(s,'POOL_TRACE');base=info[2];start=(epoch-1)*total;payload=set()
    for i in range(total):
        at=pck.payload(base,start+i)//512;payload.update(range(at,at+8))
    m=pck.marker(base,epoch)//512;marker=set(range(m,m+8));status=[int(x.group(1)) for x in fs];first=set();second=set();errors=[]
    if kind=='payload-fail':assert not fs,t
    else:assert status==([0,-5] if kind=='postflush' else [0,0]),t
    for at,sec,n,err in ws:
        covered=set(range(sec,sec+n))
        if not fs or at<fs[0].start():assert not first&covered and covered<=payload;first|=covered
        else:assert len(fs)==2 and at<fs[1].start() and not second&covered and covered<=marker;second|=covered
        if err:errors.append((sec,n,err))
    assert first==payload and second==(set() if kind=='payload-fail' else marker),(len(first),len(second),t)
    if kind=='payload-fail':assert errors and any(sec<=sector<sec+n and err==-5 for sec,n,err in errors),t
    else:assert not errors,t
    first_completion=min(at for at,_,_,_ in ws);issued=set();issues=0;before=set();count_before=0
    for z in re.finditer(r'block_rq_issue: \d+,\d+ W\w* \d+ \(\) (\d+) \+ (\d+) ',t):
        sec,n=map(int,z.groups());covered=set(range(sec,sec+n))
        if covered<=payload:
            issued|=covered;issues+=1
            if z.start()<first_completion:before|=covered;count_before+=1
    assert issued==payload,t
    print('actual whole-pool trace',kind,'payload blocks',total,'issue requests',issues,'before first completion',count_before,'sectors',len(before),'flush',status,'positive errors',errors,flush=True)

def guest(mode,img,cut=False,fault=None,old=None):
    q.frag.guard();d=img.parent;kind='redo-packed-pool-'+mode;arc=vm.initramfs(kind,d,old);log=d/(mode+'.log')
    vm.qemu(arc,[img],log,writable=True,cut_marker='REDO_PACKED_CUT_READY' if cut else None,fault_config=fault)
    s=log.read_text();assert ('REDO_PACKED_CUT_READY' if cut else 'REDO_PACKED_GUEST=PASS') in s,s[-3000:];vm.persist(log,kind);return s

def main():
    assert os.geteuid()!=0;os.chdir(vm.ROOT);q.frag.guard();p=argparse.ArgumentParser();p.add_argument('--delayed',action='store_true');p.add_argument('--resume-suite',type=pathlib.Path);args=p.parse_args();module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes()
    for mark in (b'RNTFS_TEST_EPOCH_QUEUE_DELAY',b'RNTFS_REDO_TEST_SNAPSHOT_DELAY'):assert (mark in mod)==args.delayed
    control=vm.regular(vm.TMP/'packed-pool-hardened-control.ko');assert vm.sha(control)==CONTROL_SHA
    pre='redo-packed-pool-'+('delayed-' if args.delayed else 'normal-')+'suite-'
    if args.resume_suite:root=args.resume_suite.resolve();assert root.parent==vm.TMP.resolve() and root.name.startswith(pre)
    else:root=pathlib.Path(tempfile.mkdtemp(prefix=pre,dir=vm.TMP))
    print('POOL_SUITE_DIR',root,'MODULE_SHA',module,flush=True);single=q.source_info()
    def stage(tag,info,mode,cut=False,fault=None,source=None,old=None):
        src=info[0] if source is None else source;d=root/tag;img=d/'volume.img';sha=CONTROL_SHA if old is not None else module
        if d.exists():
            img=vm.regular(img);assert vm.sha(vm.regular(d/'root'/'rust_ntfs.ko'))==sha;s=(d/(mode+'.log')).read_text();assert ('REDO_PACKED_CUT_READY' if cut else 'REDO_PACKED_GUEST=PASS') in s;return img,s
        img=m2.clone(root,tag,src);cfg=None
        if fault is not None:
            cfg=d/'fault.conf';k,sector=fault;q.e.conf(cfg,k,sector)
        return img,guest(mode,img,cut,cfg,old)
    opt,s=stage('options',single,'options');exact(single,opt,single[4],0);stats(s,0,0,0,0)
    if not args.delayed:
        img,s=stage('normal',single,'normal');exact(single,img,wanted(single,17,'serial'),18);stats(s,18,18*33,2,0);assert check_cert(single,img.read_bytes(),18,17,'serial')
    else:
        mi=max_info()
        for geom,info,total,n in (('wide',single,33,8),('max',mi,258,8)):
            img,s=stage(geom+'-cut',info,geom+'-cut',True);raw=img.read_bytes();assert pck.tail(raw,info[2])[2]==0 and check_cert(info,raw,1,0,geom) and f'POOL_ACK={n}' in s;exact_bytes(info,raw,info[4]);trace(info,s,1,total,'cut');rec,_=stage(geom+'-recover',info,'recover-'+geom+'-new',source=img);exact(info,rec,wanted(info,0,geom),n,geom);print('actual',geom,'old HOME after ACK and exact native',flush=True)
        sector=pck.payload(mi[2],128)//512;img,s=stage('max-fail',mi,'max-fail',True,('payload',sector));raw=img.read_bytes();assert pck.tail(raw,mi[2])[2]==0 and not check_cert(mi,raw,1,0,'max') and 'QUEUE_ALL_EIO=8' in s;exact_bytes(mi,raw,mi[4]);trace(mi,s,1,258,'payload-fail',sector);stats(s,1,258,0,1);rec,_=stage('max-fail-recover',mi,'recover-max-old',source=img);exact(mi,rec,mi[4],0,'max')
        base=single[2];prior=wanted(single,6,'serial');new=wanted(single,7,'serial');prep,s=stage('wrap-prep',single,'wrap-prep');exact(single,prep,prior,7);assert pck.tail(prep.read_bytes(),base)[1:4]==(7,7,231);stats(s,7,231,0,0)
        img,s=stage('wrap-cut',single,'wrap-cut',True,source=prep);raw=img.read_bytes();assert pck.tail(raw,base)[1:4]==(7,7,231) and check_cert(single,raw,8,7,'serial') and 'POOL_ACK=1' in s;exact_bytes(single,raw,prior);trace(single,s,8,33,'cut');rec,_=stage('wrap-recover-control',single,'recover-wrap-new',source=img,old=control);exact(single,rec,new,8);print('actual wrap split27+6, prior hardened binary recovers exact native',flush=True)
        sector=pck.payload(base,258)//512;img,s=stage('wrap-fail',single,'wrap-fail',True,('payload',sector),prep);raw=img.read_bytes();assert pck.tail(raw,base)[2]==7 and not check_cert(single,raw,8,7,'serial') and 'QUEUE_ALL_EIO=1' in s;exact_bytes(single,raw,prior);trace(single,s,8,33,'payload-fail',sector);stats(s,1,33,1,1);rec,_=stage('wrap-fail-recover',single,'recover-wrap-prior',source=img);exact(single,rec,prior,7)
        img,s=stage('wrap-postflush',single,'wrap-postflush',True,('postflush',0),prep);raw=img.read_bytes();assert pck.tail(raw,base)[2]==7 and check_cert(single,raw,8,7,'serial') and 'QUEUE_ALL_EIO=1' in s;exact_bytes(single,raw,prior);trace(single,s,8,33,'postflush');stats(s,1,33,1,0);rec,_=stage('wrap-postflush-recover',single,'recover-wrap-new',source=img);exact(single,rec,new,8)
        assert vm.sha(MAX)==MAX_SHA
    assert vm.sha(single[0])==q.SINGLE_SHA and vm.sha(control)==CONTROL_SHA and vm.sha(vm.ROOT/'rust_ntfs.ko')==module;print('PACKED_POOL_SUITE=PASS',root,flush=True)
if __name__=='__main__':main()
