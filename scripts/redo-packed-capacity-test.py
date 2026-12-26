#!/usr/bin/env python3
"""Packed exact full directory, payload pool, max258 and wrap/worker failures.
Only private regular synthetic images and purpose-built QEMU guests. Delayed
module is correctness-only, NEVER timed.
"""
import argparse,importlib.util,os,pathlib,re,struct,tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
p=load('redo-packed-test');q=p.q;a=p.a;e=p.e;m2=p.m2;B=p.B;D=p.DIR;POOL=p.POOL;J=p.J
MAX=pathlib.Path.home()/'projects/rust-ntfs-kernel-epoch-bio-queue/tmp/redo-multibio-max-suite-r_lorg_7/prep/volume.img'
MAX_SHA='18964fde36dbcbc01981c2cdeb93c632c1eab07cd871904d6633b27e34870890'
GEOS={'dir':(14,B,32*B,False),'payload':(7,4*B,32*B,False),'max':(1,32*B,128*B,True)}

def native_owner(img,name,size):
    s=vm.run('ntfsinfo','-F','/'+name,img,capture_output=True,text=True).stdout
    num=int(re.search(r'Dumping Inode (\d+)',s).group(1));seq=int(re.search(r'MFT Record Seq\. Numb\.:\s*(\d+)',s).group(1));runs=m2.mapping(img,name);ds=[];off=0
    for v,l,n in runs:
        assert v==off and n>0 and l%B==0 and n%B==0;ds.extend(range(l,l+n,B));off+=n
    assert off==size and len(ds)==len(set(ds))==size//B and num>=16 and seq>0
    return num,seq,tuple(ds),runs

def info(geom):
    cap,part,size,multi=GEOS[geom]
    if not multi:return q.source_info()
    src=vm.regular(MAX);assert vm.sha(src)==MAX_SHA;raw=src.read_bytes();names=a.NAMES
    owners={name:native_owner(src,name,size) for name in names};assert set(owners[a.A][2]).isdisjoint(owners[a.C][2]);old={a.A:bytes((17*i+9)%251+1 for i in range(size)),a.C:bytes((23*i+89)%251+1 for i in range(size))}
    for name in names:assert a.raw_data(raw,owners[name])==old[name]
    jr=m2.mapping(src,m2.JNAME);base=jr[0][1];assert jr==[(0,base,J)] and not any(raw[base:base+J]);return src,raw,base,owners,old

def location(i,geom):
    _,part,size,multi=GEOS[geom];return (a.C if multi and i>=4 else a.A),((i%4)*(size//4) if multi else i*size//8)
def contents(f,geom,step):
    _,part,size,multi=GEOS[geom];want={name:bytearray(data) for name,data in f[4].items()}
    for i in range(8):
        name,off=location(i,geom);want[name][off:off+part]=q.payload(i,step,part)
    return {name:bytes(data) for name,data in want.items()}
def shape(geom):
    _,part,_,_=GEOS[geom];data=8*part//B;h=(128+8*40+16*data+B-1)//B;return data,h,data+h

def exact_bytes(f,raw,want):
    _,seed,base,owners,_=f;expected=bytearray(seed);expected[base:base+J]=raw[base:base+J]
    for name,owner in owners.items():
        assert len(want[name])==len(owner[2])*B
        for i,at in enumerate(owner[2]):expected[at:at+B]=want[name][i*B:(i+1)*B]
    assert raw==expected

def exact(f,img,geom,step,retired):
    want=contents(f,geom,step);raw=img.read_bytes();exact_bytes(f,raw,want);_,_,size,_=GEOS[geom];data,h,total=shape(geom);assert p.tail(raw,f[2])[1:4]==(retired,retired*8,retired*total)
    for name,owner in f[3].items():assert native_owner(img,name,size)==owner
    assert m2.mapping(img,m2.JNAME)==[(0,f[2],J)]

def verify_chain(f,raw,geom,retired,last):
    _,part,size,multi=GEOS[geom];data,h,total=shape(geom);base=f[2];t=p.tail(raw,base);assert t[1:4]==(retired,retired*8,retired*total)
    live=[]
    for slot in range(D):
        b=raw[base+(2+slot)*B:base+(3+slot)*B]
        if m2.sealed(b,b'RNTFPC01'):
            ep,first,start,n,payloads,headers,length=struct.unpack_from('<QQQIIII',b,64);assert (ep-1)%D==slot
            if ep>retired:live.append(ep)
    assert sorted(live)==list(range(retired+1,last+1)),(live,retired,last)
    for ep in live:
        c=p.cert(raw,base,ep);assert c[:7]==(ep,(ep-1)*8+1,(ep-1)*total,8,data,h,total)
        wanted={}
        for i in range(8):
            name,off=location(i,geom);num,seq,ds,_=f[3][name];wanted[(num,off)]=(seq,part,list(ds[off//B:(off+part)//B]),q.payload(i,ep-1,part))
        for owner,seq,off,length,ds,d in c[7]:assert wanted.pop((owner,off))==(seq,length,ds,d)
        assert not wanted
    assert (last-retired)*total<=POOL and last-retired<=D

def mixed_first(f,raw,geom,failed,log):
    want=contents(f,geom,0);actual={};changed=0;targets=[]
    for name,owner in f[3].items():
        arr=a.raw_data(raw,owner);old=f[4][name];new=want[name];actual[name]=arr
        for i,pos in enumerate(owner[2]):
            v=arr[i*B:(i+1)*B];a0=old[i*B:(i+1)*B];b0=new[i*B:(i+1)*B];assert v in (a0,b0);changed+=v==b0 and b0!=a0
            if a0!=b0:targets.append(pos)
    exact_bytes(f,raw,actual);targets.sort();n=targets.index(failed)
    # The contiguous max258 fixture merges the first 32 HOME blocks into
    # one physical block-layer request (phys_seg=32). Its selected WRITE
    # EIO fails the whole exact contiguous segment, not only one BH.
    # Fragmented dir/payload controls have phys_seg=1. Verify this actual
    # observed request geometry and exact OLD bytes of every failed block.
    m=re.search(fr'I/O error, dev vda, sector {failed//512} op 0x1:\(WRITE\).*?phys_seg (\d+)',log);assert m,log[-1000:];segments=int(m.group(1));assert 1<=segments<=32
    end=min(len(targets),(n//32+1)*32);assert n+segments<=end and targets[n:n+segments]==list(range(failed,failed+segments*B,B))
    for pos in targets[n:n+segments]:assert raw[pos:pos+B]==f[1][pos:pos+B]
    expect=end-segments;assert changed==expect,(changed,expect,n,len(targets),segments);return changed

def stats(s,geom):
    cap,_,_,_=GEOS[geom];data,h,total=shape(geom);m=re.search(r'RNTFS_REDO_PACKED peak_epochs=(\d+) peak_members=(\d+) peak_payload=(\d+) epochs=(\d+) headers=(\d+) payload=(\d+) retires=(\d+)',s);assert m,s[-2000:];pe,pm,pp,ep,hh,pl,r=map(int,m.groups());assert (pe,pm,pp,ep,hh,pl)==(cap,cap*8,cap*total,cap+1,(cap+1)*h,(cap+1)*total),(m.groups(),geom);assert r>=2
    m=re.search(r'RNTFS_REDO_EPOCH_QUEUE h1=(\d+) h2=(\d+) h3=(\d+) h4=(\d+) h5=(\d+) h6=(\d+) h7=(\d+) h8=(\d+) fallback=(\d+) terminal=(\d+) max_ready=(\d+) max_active=(\d+) ticket_waits=(\d+)',s);assert m;v=list(map(int,m.groups()));assert v[:8]==[0]*7+[cap+1] and v[8:10]==[0,0] and v[10]<=16 and v[11]<=16
    return pe,pm,pp,r

def main():
    if os.geteuid()==0:raise RuntimeError('No host root tests')
    ap=argparse.ArgumentParser();ap.add_argument('--geometries',nargs='+',choices=tuple(GEOS),default=tuple(GEOS));ap.add_argument('--resume-suite',type=pathlib.Path);args=ap.parse_args();assert len(set(args.geometries))==len(args.geometries)
    os.chdir(vm.ROOT);q.frag.guard();module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes();assert all(mark in mod for mark in (b'RNTFS_TEST_EPOCH_QUEUE_DELAY',b'RNTFS_REDO_TEST_SNAPSHOT_DELAY',b'RNTFS_REDO_TEST_PACKED_CAPACITY'))
    prefix='redo-packed-capacity-suite-'
    if args.resume_suite:root=args.resume_suite.resolve();assert root.parent==vm.TMP.resolve() and root.name.startswith(prefix)
    else:root=pathlib.Path(tempfile.mkdtemp(prefix=prefix,dir=vm.TMP))
    print('PACKED_CAP_ROOT',root,'MODULE_SHA',module,flush=True)
    def stage(geom,tag,f,mode,cut=False,fault=False,source=None):
        src=f[0] if source is None else source;d=root/(geom+'-'+tag);img=d/'volume.img';kind='redo-packed-capacity-'+geom+'-'+mode
        if d.exists():
            img=vm.regular(img);assert img.stat().st_size==src.stat().st_size and vm.sha(vm.regular(d/'root'/'rust_ntfs.ko'))==module;s=(d/(mode+'.log')).read_text();assert ('REDO_PACKED_CUT_READY' if cut else 'REDO_PACKED_GUEST=PASS') in s;return img,s
        img=m2.clone(root,geom+'-'+tag,src);cfg=None
        if fault:cfg=d/'fault.conf';e.conf(cfg,'worker',f[3][a.A][2][0]//512)
        arc=vm.initramfs(kind,d);log=d/(mode+'.log');vm.qemu(arc,[img],log,writable=True,cut_marker='REDO_PACKED_CUT_READY' if cut else None,fault_config=cfg)
        s=log.read_text();assert ('REDO_PACKED_CUT_READY' if cut else 'REDO_PACKED_GUEST=PASS') in s,s[-3000:];vm.persist(log,kind);return img,s
    for geom in args.geometries:
        cap,part,size,multi=GEOS[geom];data,h,total=shape(geom);f=info(geom);sha=vm.sha(f[0]);wait=f'RNTFS_REDO_TEST_PACKED_CAP_WAIT members=8 data={data} pending={cap*8} peak_epochs={cap} peak_payload={cap*total}'
        assert cap<=D and cap*total<=POOL and (cap==D or (cap+1)*total>POOL)
        img,s=stage(geom,'cut',f,'cut',True);raw=img.read_bytes();assert s.count('QUEUE_ALL_ACK=8')==cap and 'RNTFS_REDO_TEST_PACKED_CAPACITY captured=8' in s;verify_chain(f,raw,geom,0,cap);exact_bytes(f,raw,f[4]);rec,_=stage(geom,'cut-recovery',f,'recover',source=img);exact(f,rec,geom,cap-1,cap);print(geom,'full pool/dir old HOME',cap*8,'ACK',cap*total,'payload blocks exact recovery',flush=True)
        img,s=stage(geom,'wrap',f,'wrap',True);raw=img.read_bytes();assert s.count('QUEUE_ALL_ACK=8')==cap+1 and wait in s;verify_chain(f,raw,geom,1,cap+1);exact_bytes(f,raw,contents(f,geom,0));rec,_=stage(geom,'wrap-recovery',f,'recover-wrap',source=img);exact(f,rec,geom,cap,cap+1);print(geom,'actual capacity wait + directory/payload wrap/reuse with live suffix, exact native recovery',flush=True)
        img,s=stage(geom,'fail',f,'fail',True,True);raw=img.read_bytes();first=f[3][a.A][2][0];assert s.count('QUEUE_ALL_ACK=8')==cap and 'QUEUE_ALL_EIO=8' in s and wait in s and re.search(fr'I/O error, dev vda, sector {first//512} op 0x1:\(WRITE\)',s);verify_chain(f,raw,geom,0,cap);changed=mixed_first(f,raw,geom,first,s);rec,_=stage(geom,'fail-recovery',f,'recover',source=img);exact(f,rec,geom,cap-1,cap);print(geom,'worker EIO wakes whole next group,',changed,'new raw blocks from first captured prefix, all prior ACK exact',flush=True)
        img,s=stage(geom,'fill',f,'fill');assert wait in s;exact(f,img,geom,cap,cap+1);print(geom,'clean after capacity wait peak epochs/members/payload/retire',stats(s,geom),flush=True)
        assert vm.sha(f[0])==sha
    assert vm.sha(vm.ROOT/'rust_ntfs.ko')==module;print('PACKED_CAP_SUITE=PASS',root,flush=True)
if __name__=='__main__':main()
