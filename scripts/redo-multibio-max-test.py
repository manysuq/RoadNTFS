#!/usr/bin/env python3
"""Maximum aggregate 264 log pages, actual private QEMU fixture only."""
import importlib.util,os,pathlib,re,struct,tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
q=load('redo-multibio-queue-test');a=q.a;e=q.e;m2=q.m2;B=4096;SIZE=128*B;PART=32*B

def guest(mode,img,cut=False):
    q.frag.guard();d=img.parent;kind='redo-multibio-max-'+mode;arc=vm.initramfs(kind,d);log=d/(mode+'.log')
    vm.qemu(arc,[img],log,writable=True,cut_marker='REDO_EPOCH_QUEUE_CUT_READY' if cut else None)
    t=log.read_text();assert ('REDO_EPOCH_QUEUE_CUT_READY' if cut else 'REDO_EPOCH_QUEUE_GUEST=PASS') in t,t[-3000:];vm.persist(log,kind);return t

def owners(p):
    out={}
    for name in a.NAMES:
        t=vm.run('ntfsinfo','-F','/'+name,p,capture_output=True,text=True).stdout
        num=int(re.search(r'Dumping Inode (\d+)',t).group(1));seq=int(re.search(r'MFT Record Seq\. Numb\.:\s*(\d+)',t).group(1))
        ds=[];off=0
        for v,l,n in m2.mapping(p,name):assert v==off and n>0 and n%B==0 and l%B==0;ds.extend(range(l,l+n,B));off+=n
        assert off==SIZE and len(ds)==len(set(ds))==128;out[name]=(num,seq,ds)
    assert len({p for _,_,ds in out.values() for p in ds})==256
    return out

def data(raw,info):return b''.join(raw[p:p+B] for p in info[2])
def exact(seed,raw,base,owners,want):
    expected=bytearray(seed);expected[base:base+m2.JLEN]=raw[base:base+m2.JLEN]
    for name,(_,_,ds) in owners.items():
        for i,p in enumerate(ds):expected[p:p+B]=want[name][i*B:(i+1)*B]
    assert raw==expected

def main():
    assert os.geteuid()!=0;os.chdir(vm.ROOT);q.frag.guard();module=vm.sha(vm.ROOT/'rust_ntfs.ko')
    assert b'RNTFS_TEST_EPOCH_QUEUE_DELAY' in (vm.ROOT/'rust_ntfs.ko').read_bytes() and b'RNTFS_REDO_TEST_SNAPSHOT_DELAY' in (vm.ROOT/'rust_ntfs.ko').read_bytes()
    root=pathlib.Path(tempfile.mkdtemp(prefix='redo-multibio-max-suite-',dir=vm.TMP));print('MULTIBIO_MAX_ROOT',root,'MODULE_SHA',module,flush=True)
    # Native extension of initial fragmented-32 seed exceeded the existing
    # strict 32-run RW ownership bound (correct EOPNOTSUPP). Use a separately
    # pinned initial contiguous seed; do not relax any parser/mount check.
    src=vm.regular(q.MULTI.parent.parent/'seed-1/volume.img');source_sha='ff28db6a036c3b956ac49aadbb9c4f5739b6a492f33ac113826b8f5ce9d8b027';assert vm.sha(src)==source_sha
    prep=m2.clone(root,'prep',src);guest('prep',prep);seed=prep.read_bytes();maps=owners(prep);jr=m2.mapping(prep,m2.JNAME);base=jr[0][1];assert jr==[(0,base,m2.JLEN)] and not any(seed[base:base+m2.JLEN])
    old={a.A:bytes((17*i+9)%251+1 for i in range(SIZE)),a.C:bytes((23*i+89)%251+1 for i in range(SIZE))}
    for name in a.NAMES:assert data(seed,maps[name])==old[name]
    want={name:bytearray(x) for name,x in old.items()};expected={}
    for i in range(8):
        name=a.C if i>=4 else a.A;off=(i%4)*PART;v=q.payload(i,0,PART);want[name][off:off+PART]=v;num,seq,ds=maps[name];expected[(num,off)]=(seq,ds[off//B:(off+PART)//B],v)
    img=m2.clone(root,'cut',prep);s=guest('cut',img,True);assert 'QUEUE_ALL_ACK=8' in s and 'RNTFS_REDO_MULTI_BIO_COMPLETED spans=8 blocks=264' in s
    raw=img.read_bytes();assert e.tail(raw,base)[1]==0;cert=e.cert(raw,base,1);assert cert is not None and len(cert)==8;exact(seed,raw,base,maps,old)
    for i in range(8):
        at=e.desc_at(base,i+1);d=raw[at:at+B]
        assert m2.sealed(d,b'RNTFRD03') and struct.unpack_from('<I',d,B-4)[0]==cert[i]
        seq,num=struct.unpack_from('<QQ',d,64);off,length,count=struct.unpack_from('<QQI',d,88)
        assert seq==i+1 and length==PART and count==32;owner_seq,ds,v=expected.pop((num,off))
        assert struct.unpack_from('<H',d,80)[0]==owner_seq and struct.unpack_from('<QHH',d,108)==(1,i,8) and raw[at+B:at+B+PART]==v
        for k,pos in enumerate(ds):assert struct.unpack_from('<QI',d,128+16*k)==(pos,m2.crc32c(v[k*B:(k+1)*B]))
    assert not expected and all(e.cert(raw,base,i) is None for i in range(2,9))
    rec=m2.clone(root,'recovery',img);guest('recover',rec);after=rec.read_bytes();assert e.tail(after,base)[1]==8;exact(seed,after,base,maps,want);assert owners(rec)==maps and m2.mapping(rec,m2.JNAME)==jr
    assert vm.sha(src)==source_sha and vm.sha(vm.ROOT/'rust_ntfs.ko')==module
    print('MULTIBIO_MAX_SUITE=PASS',root,'256 exact data postimages +8 descriptor pages, 8 ACK old HOME and exact native recovery',flush=True)
if __name__=='__main__':main()
