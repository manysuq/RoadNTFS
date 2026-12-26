#!/usr/bin/env python3
"""A2 cross-owner v3 actual guest gate, private regular images only."""
import argparse, importlib.util, os, pathlib, re, struct, tempfile
import run as vm

def load(name):
    p=pathlib.Path(__file__).with_name(name+".py")
    spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
epoch=load("redo-epoch-test");m2=epoch.m2;frag=epoch.frag
B=m2.B;SIZE=32*B;PART=8*B
A="frag-write.bin";C="second-write.bin";NAMES=(A,C)
SRC=pathlib.Path.home()/"projects/rust-ntfs-kernel-redo/tmp/redo-bench-suite-2r3xgr9j"
SOURCE_SHA={1:"d5de620a1a875105d0ff4407c05342da74276f3d27c266ef37a9ca5b272103b8",32:epoch.SEED_SHA}
OLD={A:frag.oldbytes,C:bytes((i*23+89)%251+1 for i in range(SIZE))}
MODES=("prep","options","cut","payload-fail","marker-fail","postflush-fail","worker-fail","tail-fail","recover-new","recover-old","clean","control","stress")
def guest(mode,img,cut=False,fault=None,bundle=False):
    assert mode in MODES;frag.guard()
    kind="redo-multiowner-"+("bundle-" if bundle and mode!="prep" else "")+mode
    d=img.parent;arc=vm.initramfs(kind,d);log=d/(mode+".log")
    vm.qemu(arc,[img],log,writable=True,cut_marker="REDO_MULTIOWNER_CUT_READY" if cut else None,fault_config=fault)
    s=log.read_text();assert ("REDO_MULTIOWNER_CUT_READY" if cut else "REDO_MULTIOWNER_GUEST=PASS") in s,s[-2500:]
    vm.persist(log,kind);return s

def owner(path,name):
    text=vm.run("ntfsinfo","-F","/"+name,path,capture_output=True,text=True).stdout
    number=int(re.search(r"Dumping Inode (\d+)",text).group(1))
    seq=int(re.search(r"MFT Record Seq\. Numb\.:\s*(\d+)",text).group(1))
    runs=m2.mapping(path,name);ds=[];off=0
    for v,l,n in runs:
        assert v==off and n>0 and l%B==0 and n%B==0
        ds.extend(range(l,l+n,B));off+=n
    assert off==SIZE and len(ds)==32==len(set(ds))
    assert number>=16 and seq>0
    return number,seq,tuple(ds),runs

def maps_of(path):
    owners={name:owner(path,name) for name in NAMES}
    assert owners[A][0]!=owners[C][0]
    assert set(owners[A][2]).isdisjoint(owners[C][2])
    return owners

def patterns(step=0):
    return {A:bytes((i*29+17+step*13)%251+1 for i in range(PART)),
            C:bytes((i*37+41+step*17)%251+1 for i in range(PART))}
def contents(step=0,reverse=False,stress=False):
    p=patterns(step);w={}
    for name in NAMES:
        other=C if name==A else A
        tail=OLD[name][PART:]
        if stress:
            extra=bytes((i*11+step*19+37)%251+1 for i in range(PART)) if name==A else bytes((i*7+step*23+59)%251+1 for i in range(PART))
            tail=OLD[name][PART:-PART]+extra
        w[name]=p[other if reverse else name]+tail
    return w

def raw_data(raw,info):
    return b"".join(raw[p:p+B] for p in info[2])
def exact_data(seed,raw,base,owners,data):
    expected=bytearray(seed)
    for name,info in owners.items():
        assert len(data[name])==SIZE
        for i,p in enumerate(info[2]):expected[p:p+B]=data[name][i*B:(i+1)*B]
    expected[base:base+m2.JLEN]=raw[base:base+m2.JLEN]
    assert raw==expected,"unrelated raw bytes/bitmap/native metadata or payload mismatch"

def verify_image(seed,img,base,owners,data,count):
    raw=img.read_bytes();exact_data(seed,raw,base,owners,data)
    assert epoch.tail(raw,base)[1]==count
    assert maps_of(img)==owners
    assert m2.mapping(img,m2.JNAME)==[(0,base,m2.JLEN)]

def check_pair(raw,base,owners,step=0):
    hashes=epoch.cert(raw,base,1);assert hashes is not None and len(hashes)==2
    p=patterns(step);seen=set()
    bynum={v[0]:name for name,v in owners.items()}
    for i in range(2):
        at=epoch.desc_at(base,1+i);d=raw[at:at+B]
        assert m2.sealed(d,b"RNTFRD03") and struct.unpack_from("<I",d,B-4)[0]==hashes[i]
        seq,num=struct.unpack_from("<QQ",d,64);assert seq==i+1 and num in bynum
        name=bynum[num];assert name not in seen;seen.add(name)
        _,owner_seq,ds,_=owners[name]
        assert struct.unpack_from("<H",d,80)[0]==owner_seq
        assert struct.unpack_from("<QQI",d,88)==(0,PART,8)
        assert struct.unpack_from("<QHH",d,108)==(1,i,2)
        assert raw[at+B:at+B+PART]==p[name]
        for k,pos in enumerate(ds[:8]):
            target,crc=struct.unpack_from("<QI",d,128+16*k)
            assert target==pos and crc==m2.crc32c(p[name][k*B:(k+1)*B])
    assert seen==set(NAMES) and epoch.cert(raw,base,2) is None

def mixed_home(seed,raw,base,owners):
    new=contents();expected={};count=0
    for name,info in owners.items():
        x=raw_data(raw,info)
        for i in range(32):
            a=OLD[name][i*B:(i+1)*B];b=new[name][i*B:(i+1)*B];c=x[i*B:(i+1)*B]
            assert c in (a,b)
            count+=c==b and b!=a
        expected[name]=x
    exact_data(seed,raw,base,owners,expected)
    return count

def prepare(root,n):
    source=SRC/f"seed-{n}"/"volume.img"
    assert vm.sha(vm.regular(source))==SOURCE_SHA[n]
    img=m2.clone(root,f"seed-{n}",source)
    guest("prep",img)
    owners=maps_of(img)
    assert len(owners[A][3])==n
    raw=img.read_bytes()
    for name in NAMES:assert raw_data(raw,owners[name])==OLD[name]
    jr=m2.mapping(img,m2.JNAME);assert jr==[(0,jr[0][1],m2.JLEN)]
    base=jr[0][1];assert not any(raw[base:base+m2.JLEN])
    assert vm.sha(source)==SOURCE_SHA[n]
    print("A2_PREPARED_NATIVE_SEED",n,vm.sha(img),{k:(v[0],v[1],len(v[3])) for k,v in owners.items()},base,flush=True)
    return img,base,owners

def main():
    if os.geteuid()==0:raise RuntimeError("No host root tests")
    ap=argparse.ArgumentParser();ap.add_argument("--prep-only",action="store_true");ap.add_argument("--bundle",action="store_true");args=ap.parse_args()
    os.chdir(vm.ROOT);frag.guard()
    module=vm.sha(vm.ROOT/"rust_ntfs.ko")
    root=pathlib.Path(tempfile.mkdtemp(prefix="redo-multiowner-"+("bundle-" if args.bundle else "")+"suite-",dir=vm.TMP))
    print("A2_SUITE_DIR",root,"module",module,flush=True)
    prepared={n:prepare(root,n) for n in (1,32)}
    if args.prep_only:return
    source,base,owners=prepared[32];seed=source.read_bytes();source_sha=vm.sha(source)
    def stage(tag,src,mode,cut=False,fault=None,sector=None):
        img=m2.clone(root,tag,src);cfg=None
        if fault is not None:
            cfg=img.parent/"fault.conf";epoch.conf(cfg,fault,sector)
        return img,guest(mode,img,cut,cfg,args.bundle)
    initialized,s=stage("options",source,"options")
    verify_image(seed,initialized,base,owners,OLD,0)
    cut,s=stage("cut",source,"cut",True)
    raw=cut.read_bytes();assert epoch.tail(raw,base)[1]==0
    check_pair(raw,base,owners);exact_data(seed,raw,base,owners,OLD)
    assert "PASS: actual distinct-owner epoch same logical range" in s
    rec,_=stage("cut-recovery",cut,"recover-new");verify_image(seed,rec,base,owners,contents(),2)
    print("A2 actual distinct-owner same logical range durable cut, both raw old, independent native NEW",flush=True)
    for label,sector in (("payload",epoch.desc_at(base,2)//512),
                         ("marker",epoch.cert_at(base,1)//512),
                         ("postflush",0),("worker",owners[A][2][0]//512),
                         ("tail",(base+(1-epoch.tail(initialized.read_bytes(),base)[2])*B)//512)):
        src=initialized if label in ("postflush","worker","tail") else source
        img,s=stage(label+"-fail",src,label+"-fail",True,label,sector)
        raw=img.read_bytes();assert epoch.tail(raw,base)[1]==0
        valid=epoch.cert(raw,base,1) is not None
        if label in ("payload","marker","postflush"):
            assert "PASS: both owner callers EIO no split fallback" in s
            assert "PASS: actual multiowner group attempt failed" in s
            exact_data(seed,raw,base,owners,OLD)
            if label=="postflush":
                assert valid;epoch.post_trace(s,epoch.desc_at(base,1)//512,epoch.desc_at(base,2)//512,epoch.cert_at(base,1)//512,args.bundle)
            else:
                assert not valid and re.search(fr"I/O error, dev vda, sector {sector} op 0x1:\(WRITE\)",s)
        else:
            assert valid and "PASS: background checkpoint EIO after both ACK" in s
            assert re.search(fr"I/O error, dev vda, sector {sector} op 0x1:\(WRITE\)",s)
            changed=mixed_home(seed,raw,base,owners)
            if label=="tail":assert changed==16
            print("A2 actual post-ACK",label,"new home blocks",changed,flush=True)
        if valid:check_pair(raw,base,owners)
        rec,_=stage(label+"-recovery",img,"recover-new" if valid else "recover-old")
        verify_image(seed,rec,base,owners,contents() if valid else OLD,2 if valid else 0)
        print("A2 actual",label,"EIO valid cert",valid,"exact independent native recovery",flush=True)
    img,s=stage("clean",initialized,"clean")
    verify_image(seed,img,base,owners,contents(15,True),32)
    groups=int(re.search(r"RNTFS_REDO_EPOCH_MULTIOWNER groups=(\d+)",s).group(1));assert 1<=groups<=16
    print("A2 reverse-order 16 pairs wrap",groups,"actual cross-owner groups",flush=True)
    if args.bundle:
        total=re.search(r"RNTFS_REDO_EPOCH groups=(\d+) members=(\d+)",s);bm=re.search(r"RNTFS_REDO_EPOCH_BUNDLE bundles=(\d+) large=(\d+)",s);assert total and bm
        g,m=map(int,total.groups());assert g==groups and m==2*g and tuple(map(int,bm.groups()))==(g,0)
    img,s=stage("stress",initialized,"stress")
    verify_image(seed,img,base,owners,contents(7,stress=True),32)
    groups=int(re.search(r"RNTFS_REDO_EPOCH_MULTIOWNER groups=(\d+)",s).group(1));assert groups>0
    print("A2 four simultaneous callers/8 rounds disjoint exact payloads, actual cross-owner groups",groups,flush=True)
    if args.bundle:
        total=re.search(r"RNTFS_REDO_EPOCH groups=(\d+) members=(\d+)",s);bm=re.search(r"RNTFS_REDO_EPOCH_BUNDLE bundles=(\d+) large=(\d+)",s);assert total and bm
        g,m=map(int,total.groups());assert g>=groups and m==2*g and tuple(map(int,bm.groups()))==(g,0)
    img,s=stage("control",source,"control")
    verify_image(seed,img,base,owners,contents(),2)
    assert "PASS: A1 default distinct owners not grouped" in s
    if args.bundle:assert "RNTFS_REDO_EPOCH_BUNDLE bundles=0 large=0" in s
    assert vm.sha(source)==source_sha and vm.sha(vm.ROOT/"rust_ntfs.ko")==module
    for n in (1,32):assert vm.sha(SRC/f"seed-{n}"/"volume.img")==SOURCE_SHA[n]
    print("MULTIOWNER_SUITE=PASS",root,flush=True)
if __name__=="__main__":main()
