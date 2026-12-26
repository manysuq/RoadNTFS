#!/usr/bin/env python3
"""Maximum packed-pool batch with 8 × rounded32 combined partial/no-fit test."""
import importlib.util,os,pathlib,re,struct,tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
j=load('redo-packed-joint-test');pck=j.pck;q=j.q;a=j.a;m2=j.m2;B=4096;SIZE=128*B;PART=32*B-17
SOURCE=pathlib.Path.home()/"projects/rust-ntfs-kernel-epoch-bio-queue/tmp/redo-multibio-max-suite-r_lorg_7/prep/volume.img"
SHA="18964fde36dbcbc01981c2cdeb93c632c1eab07cd871904d6633b27e34870890"
def owner(img,name):
    text=vm.run('ntfsinfo','-F','/'+name,img,capture_output=True,text=True).stdout;num=int(re.search(r'Dumping Inode (\d+)',text).group(1));seq=int(re.search(r'MFT Record Seq\. Numb\.:\s*(\d+)',text).group(1));runs=m2.mapping(img,name);ds=[];off=0
    for v,l,n in runs:assert v==off and n>0 and l%B==n%B==0;ds.extend(range(l,l+n,B));off+=n
    assert off==SIZE and len(ds)==128==len(set(ds)) and num>=16 and seq>0;return num,seq,tuple(ds),runs
def exact(seed,raw,base,owners,data):
    exp=bytearray(seed);exp[base:base+m2.JLEN]=raw[base:base+m2.JLEN]
    for name,o in owners.items():
        assert len(data[name])==SIZE
        for i,p in enumerate(o[2]):exp[p:p+B]=data[name][i*B:(i+1)*B]
    assert exp==raw

def main():
    assert os.geteuid()!=0;os.chdir(vm.ROOT);q.frag.guard();module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes();assert b'RNTFS_TEST_PACKED_FUSION' in mod and b'RNTFS_TEST_EPOCH_QUEUE_DELAY' in mod
    src=vm.regular(SOURCE);assert vm.sha(src)==SHA;seed=src.read_bytes();owners={n:owner(src,n) for n in a.NAMES};assert set(owners[a.A][2]).isdisjoint(owners[a.C][2]);jr=m2.mapping(src,m2.JNAME);base=jr[0][1];assert jr==[(0,base,m2.JLEN)] and not any(seed[base:base+m2.JLEN]);old={a.A:bytes((17*i+9)%251+1 for i in range(SIZE)),a.C:bytes((23*i+89)%251+1 for i in range(SIZE))}
    for name,o in owners.items():assert a.raw_data(seed,o)==old[name]
    prior={k:bytearray(v) for k,v in old.items()}
    for i in range(8):name=a.C if i>=4 else a.A;off=(i%4)*32*B;prior[name][off:off+32*B]=q.payload(i,0,32*B)
    prior={k:bytes(v) for k,v in prior.items()};new={k:bytearray(v) for k,v in prior.items()}
    for i in range(8):name=a.C if i>=4 else a.A;off=(i%4)*32*B+7;new[name][off:off+PART]=q.payload(i,1,PART)
    new={k:bytes(v) for k,v in new.items()};root=pathlib.Path(tempfile.mkdtemp(prefix='redo-packed-pool-joint-max-suite-',dir=vm.TMP));print('JOINT_MAX_ROOT',root,'SHA',module,flush=True)
    def stage(tag,source,cut=False):
        img=m2.clone(root,tag,source);d=img.parent;kind='redo-packed-pool-joint-max-'+tag;arc=vm.initramfs(kind,d);log=d/(tag+'.log');vm.qemu(arc,[img],log,writable=True,cut_marker='REDO_PACKED_CUT_READY' if cut else None);s=log.read_text();assert ('REDO_PACKED_CUT_READY' if cut else 'REDO_PACKED_GUEST=PASS') in s,s[-3000:];vm.persist(log,kind);return img,s
    opt,_=stage('options',src);exact(seed,opt.read_bytes(),base,owners,old);img,s=stage('cut',opt,True);raw=img.read_bytes();assert 'RNTFS_REDO_PACKED_POOL_BATCH_FIRST blocks=258 wrap=0' in s and 'FUSE_PRIOR_ACK=8' in s and 'MAX_NO_FIT_ACK=8' in s and 'RNTFS_REDO_PACKED_FUSED_FIRST_RETIRE' not in s;assert pck.tail(raw,base)[1:4]==(1,8,258);exact(seed,raw,base,owners,prior)
    at=pck.marker(base,2);c=raw[at:at+B];assert m2.sealed(c,b'RNTFPC01');fields=struct.unpack_from('<QQQIIII',c,64);assert fields==(2,9,258,8,256,2,258);h=b''.join(raw[pck.payload(base,258+i):pck.payload(base,258+i)+B] for i in range(2));assert m2.crc32c(h)==pck.u32(c,104);pck.common(h,b'RNTFPH01',base);assert struct.unpack_from('<QQQIIII',h,64)==fields
    expected={}
    for i in range(8):name=a.C if i>=4 else a.A;off=(i%4)*32*B;num,seq,ds,_=owners[name];expected[(num,off+7)]=(seq,ds[off//B:off//B+32],new[name][off:off+32*B])
    item=128+40*8;cursor=260
    for i in range(8):
        num,seq,off,length,count=struct.unpack_from('<QQQQI',h,128+40*i);assert length==PART and count==32;own,plan,data=expected.pop((num,off));assert own==seq
        for k,target in enumerate(plan):
            ds,crc=struct.unpack_from('<QI',h,item);p=pck.payload(base,cursor);v=raw[p:p+B];assert ds==target and m2.crc32c(v)==crc and v==data[k*B:(k+1)*B];cursor+=1;item+=16
    assert cursor==516 and not expected and not any(h[item:]);
    t,fs,ws=j.trace_parts(s);assert [int(x.group(1)) for x in fs]==[0,0,0,0];home=set();
    for o in owners.values():
        for p in o[2]:home.update(range(p//512,p//512+8))
    tail=set(range(base//512,base//512+8));p=pck.payload(base,258)//512;payload=set(range(p,p+258*8));p=pck.marker(base,2)//512;cert=set(range(p,p+8));wanted=[home,tail,payload,cert];seen=[set() for _ in wanted]
    for at,sec,n,err in ws:
        phase=sum(x.start()<at for x in fs);assert phase<4 and err==0;cov=set(range(sec,sec+n));assert not seen[phase]&cov and cov<=wanted[phase];seen[phase]|=cov
    assert seen==wanted
    first_completion=min(at for at,sec,n,err in ws if fs[1].start()<at<fs[2].start())
    issued=set();before=set();count_before=0;requests=0
    for z in re.finditer(r'block_rq_issue: \d+,\d+ W\w* \d+ \(\) (\d+) \+ (\d+) ',t):
        if not fs[1].start()<z.start()<fs[2].start():continue
        sec,n=map(int,z.groups());covered=set(range(sec,sec+n));assert not (covered-issued!=covered) and covered<=payload
        issued|=covered;requests+=1
        if z.start()<first_completion:before|=covered;count_before+=1
    assert issued==payload
    print('actual completed pool phase, requests',requests,'before first completion',count_before,'sectors',len(before),flush=True)
    print('actual no-fit standalone retirement then ordinary max append; 4 FF, HOME/tail/payload/cert sectors',list(map(len,seen)),flush=True)
    recovered,_=stage('recover',img);raw=recovered.read_bytes();exact(seed,raw,base,owners,new);assert pck.tail(raw,base)[1:4]==(2,16,516)
    for name,o in owners.items():assert owner(recovered,name)==o
    assert vm.sha(src)==SHA and vm.sha(vm.ROOT/'rust_ntfs.ko')==module;print('POOL_JOINT_MAX_NO_FIT=PASS',root,flush=True)
if __name__=='__main__':main()
