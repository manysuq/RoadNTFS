#!/usr/bin/env python3
"""A1 actual v3 epoch guest proof, only bounded regular private clones."""
import argparse,importlib.util,os,pathlib,re,struct,tempfile
import run as vm

def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
gc=load('redo-group-test');m2=gc.m2;frag=gc.frag;B=m2.B;SIZE=frag.SIZE;PART=SIZE//4
SEED=pathlib.Path('/workspace/roadntfs-home/projects/rust-ntfs-kernel-redo/tmp/redo-bench-suite-2r3xgr9j/seed-32/volume.img')
SEED_SHA='3ece80993a7f427064e2cad6c4e40665cb492d5afef63316c21302629d648961'
MODES=('options','cut','payload-fail','marker-fail','postflush-fail','worker-fail','tail-fail','recover-new','recover-old','clean','overlap-control')

def guest(mode,img,cut=False,fault=None,bundle=False):
    assert mode in MODES or (bundle and mode=='large');frag.guard();d=img.parent;kind='redo-epoch-'+('bundle-' if bundle else '')+mode;arc=vm.initramfs(kind,d);log=d/(mode+'.log')
    vm.qemu(arc,[img],log,writable=True,cut_marker='REDO_EPOCH_CUT_READY' if cut else None,fault_config=fault)
    s=log.read_text();assert ('REDO_EPOCH_CUT_READY' if cut else 'REDO_EPOCH_GUEST=PASS') in s,s[-2500:];vm.persist(log,kind);return s

def cert_at(base,seq):return base+(2+34*((seq-1)%8)+33)*B

def desc_at(base,seq):return base+(2+34*((seq-1)%8))*B

def tail(raw,base):
    heads=[]
    for i in (0,1):
        b=raw[base+i*B:base+(i+1)*B]
        if m2.sealed(b,b'RNTFSR03'):
            assert struct.unpack_from('<QQ',b,16)==(base,m2.JLEN)
            heads.append((*struct.unpack_from('<QQ',b,64),i))
    assert heads;return max(heads)

def cert(raw,base,first):
    at=cert_at(base,first);b=raw[at:at+B]
    if not m2.sealed(b,b'RNTFRC03') or struct.unpack_from('<Q',b,64)[0]!=first:return None
    n=struct.unpack_from('<I',b,72)[0];assert 0<n<=8;return list(struct.unpack_from('<'+'I'*n,b,80))

def pattern(step=0,part=PART):
    return bytes((i*29+17+step*13)%251+1 for i in range(part)),bytes((i*37+41+step*17)%251+1 for i in range(part))

def want(step=0,part=PART):
    a,b=pattern(step,part);return a+frag.oldbytes[part:SIZE-part]+b

def check_pair(raw,base,num,ds,first=1,step=0,part=PART):
    hashes=cert(raw,base,first);assert hashes is not None and len(hashes)==2
    expected={0:pattern(step,part)[0],SIZE-part:pattern(step,part)[1]};seen=set()
    for i in range(2):
        seq=first+i;at=desc_at(base,seq);d=raw[at:at+B];assert m2.sealed(d,b'RNTFRD03') and struct.unpack_from('<I',d,B-4)[0]==hashes[i]
        assert struct.unpack_from('<QQ',d,64)==(seq,num) and struct.unpack_from('<H',d,80)[0]>0
        off,len_,count=struct.unpack_from('<QQI',d,88);assert off in expected and off not in seen and len_==part and count==part//B
        seen.add(off);data=expected[off]
        assert struct.unpack_from('<QHH',d,108)==(first,i,2)
        assert raw[at+B:at+B+part]==data
        for k,physical in enumerate(ds[off//B:(off+part)//B]):
            target,crc=struct.unpack_from('<QI',d,128+16*k);assert target==physical*B and crc==m2.crc32c(data[k*B:(k+1)*B])
    assert cert(raw,base,first+1) is None,'individual second member marker unexpectedly valid'

def expected_raw(source,base,w):
    raw=m2.norm(source.read_bytes(),base);m2.patch(raw,m2.mapping(source,frag.TARGET),0,w);return raw

def exact(source,img,base,w,retired):
    raw=img.read_bytes();assert m2.norm(raw,base)==expected_raw(source,base,w);assert tail(raw,base)[1]==retired
    v,num,ds,runs=frag.layout_info(source,frag.oldbytes);z,n,p,r=frag.layout_info(img,w)
    assert (num,ds,runs)==(n,p,r);assert all(v.bit(i)==z.bit(i) for i in range(v.total));assert m2.mapping(source,m2.JNAME)==m2.mapping(img,m2.JNAME)

def old_or_new_home(source,img,base,ds,w):
    before=source.read_bytes();raw=img.read_bytes();norm=m2.norm(raw,base);old=m2.norm(before,base);changed=0
    for i,p in enumerate(ds):
        pos=p*B;data=raw[pos:pos+B];new=w[i*B:(i+1)*B];a=before[pos:pos+B];assert data in (a,new)
        changed+=int(data!=a);norm[pos:pos+B]=a
    assert norm==old;return changed

def conf(path,stage,sector):
    if stage=='postflush':
        text='[set-state]\nevent = "write_aio"\nstate = "1"\nnew_state = "2"\n[set-state]\nevent = "flush_to_disk"\nstate = "2"\nnew_state = "3"\n[set-state]\nevent = "write_aio"\nstate = "3"\nnew_state = "4"\n[inject-error]\nevent = "flush_to_disk"\niotype = "flush"\nstate = "4"\nerrno = "5"\nonce = "on"\nimmediately = "on"\n'
    else:
        text=f'[inject-error]\nevent = "write_aio"\niotype = "write"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{sector}"\n'
    vm.exclusive(path,data=text.encode())

def post_trace(s,d1,d2,marker,bundled=False):
    t=s.split('EPOCH_TRACE_BEGIN',1)[1].split('EPOCH_TRACE_END',1)[0]
    # Separate slots: both descriptor+8 payload WRITE completions precede
    # one successful payload FLUSH, then sole marker WRITE, second FLUSH EIO.
    def complete(sec,n,err):
        return re.search(fr'block_rq_complete: \d+,\d+ W\w* \(\) {sec} \+ {n} .*?\[{err}\]',t)
    c1=complete(d1,72,0);c2=complete(d2,72,0);cm=complete(marker,8,0)
    fs=list(re.finditer(r'block_rq_complete: \d+,\d+ F\w* \(\) \d+ \+ 0 .*?\[(-?\d+)\]',t))
    assert cm and len(fs)==2 and fs[0].group(1)=='0' and fs[1].group(1)=='-5',t
    if bundled:
        writes=list(re.finditer(r'block_rq_complete: \d+,\d+ W\w* \(\) (\d+) \+ (\d+) .*?\[(-?\d+)\]',t))
        expected=set(range(d1,d1+72))|set(range(d2,d2+72));seen=set();markers=0
        for w in writes:
            sec,n,err=map(int,w.groups())
            # Linux may also complete the original zero-sector WRITE
            # request behind a FLUSH. It is not payload I/O; prove its
            # propagated status matches a preceding actual flush completion.
            if n==0:
                assert sec==0 and any(f.start()<w.start() and int(f.group(1))==err for f in fs),t
                continue
            assert err==0
            if sec==marker and n==8:
                markers+=1;assert fs[0].start()<w.start()<fs[1].start()
            else:
                covered=set(range(sec,sec+n));assert not seen&covered and covered<=expected and w.start()<fs[0].start(),t;seen|=covered
        assert seen==expected and markers==1,t
    else:assert c1 and c2 and c1.start()<c2.start()<fs[0].start()<cm.start()<fs[1].start(),t
    print('actual group trace: both payload WRITE completions, one payload FLUSH success, sole marker WRITE success, postflush EIO',flush=True)

def main():
    if os.geteuid()==0:raise RuntimeError('No host root tests')
    os.chdir(vm.ROOT);frag.guard();assert vm.sha(vm.regular(SEED))==SEED_SHA
    module=vm.sha(vm.ROOT/'rust_ntfs.ko');print('EPOCH_MODULE_SHA',module,flush=True)
    source=SEED;v,num,ds,runs=frag.layout_info(source,frag.oldbytes);assert len(runs)==32
    jr=m2.mapping(source,m2.JNAME);assert jr==[(0,jr[0][1],m2.JLEN)];base=jr[0][1];assert not any(source.read_bytes()[base:base+m2.JLEN])
    p=argparse.ArgumentParser();p.add_argument('--resume-suite',type=pathlib.Path);p.add_argument('--bundle',action='store_true');args=p.parse_args();prefix='redo-epoch-'+('bundle-' if args.bundle else '')+'suite-'
    if args.resume_suite:
        root=args.resume_suite.resolve();assert root.parent==vm.TMP.resolve() and root.name.startswith(prefix)
    else:root=pathlib.Path(tempfile.mkdtemp(prefix=prefix,dir=vm.TMP))
    def stage(tag,seed,mode,cut=False,fault_stage=None,sector=None):
        d=root/tag;img=d/'volume.img'
        if d.exists():
            img=vm.regular(img);assert img.stat().st_size==seed.stat().st_size
            assert vm.sha(vm.regular(d/'root'/'rust_ntfs.ko'))==module
            text=(d/(mode+'.log')).read_text();assert ('REDO_EPOCH_CUT_READY' if cut else 'REDO_EPOCH_GUEST=PASS') in text
            return img,text
        img=m2.clone(root,tag,seed);fault=None
        if fault_stage is not None:fault=d/'fault.conf';conf(fault,fault_stage,sector)
        return img,guest(mode,img,cut,fault,args.bundle)
    opt,_=stage('options',source,'options');img,s=stage('cut',source,'cut',True)
    print('PRIVATE_EPOCH_DIR',root,flush=True)
    # All writable images are regular private clones in same directory as
    # the explicit allowlisted guest archive. Peer source is never attached.
    exact(source,opt,base,frag.oldbytes,0);assert vm.sha(source)==SEED_SHA
    assert 'PASS: actual nonadjacent different-FD epoch certificate' in s
    raw=img.read_bytes();assert tail(raw,base)[1]==0 and m2.norm(raw,base)==m2.norm(source.read_bytes(),base)
    check_pair(raw,base,num,ds);rec,_=stage('cut-recovery',img,'recover-new');exact(source,rec,base,want(),2)
    print('actual two distinct FD nonadjacent 32KiB synchronous callers: one epoch certificate, both group descriptors and CRC postimages, old raw home, exact native recovery',flush=True)
    stage_run=stage
    for stage,sector in (('payload',desc_at(base,2)//512),('marker',cert_at(base,1)//512),('postflush',cert_at(base,1)//512),('worker',ds[0]*B//512),('tail',base//512)):
        initialized=stage in ('postflush','tail');img,s=stage_run(stage+'-fail',opt if initialized else source,stage+'-fail',True,stage,sector)
        raw=img.read_bytes();assert tail(raw,base)[1]==0
        valid=cert(raw,base,1) is not None
        if stage in ('payload','marker','postflush'):
            assert 'PASS: both original writers EIO, no split fallback' in s and 'PASS: failed certificate no group ACK' in s and 'PASS: actual two-member attempt failed' in s
            assert m2.norm(raw,base)==m2.norm(source.read_bytes(),base)
            if stage in ('payload','marker'):assert not valid and re.search(fr'I/O error, dev vda, sector {sector} op 0x1:\(WRITE\)',s)
            else:post_trace(s,desc_at(base,1)//512,desc_at(base,2)//512,cert_at(base,1)//512,args.bundle)
        else:
            assert 'PASS: both actual pwrite and durable fences ACK' in s and 'PASS: background epoch checkpoint failure after ACK' in s and valid
            assert re.search(fr'I/O error, dev vda, sector {sector} op 0x1:\(WRITE\)',s)
            changed=old_or_new_home(source,img,base,ds,want());print('actual acked checkpoint fault',stage,'changed physical blocks',changed,flush=True)
            if stage=='tail':assert m2.norm(raw,base)==expected_raw(source,base,want())
        if valid:check_pair(raw,base,num,ds)
        rec,_=stage_run(stage+'-recovery',img,'recover-new' if valid else 'recover-old');exact(source,rec,base,want() if valid else frag.oldbytes,2 if valid else 0)
        print('actual epoch',stage,'EIO, valid group certificate',valid,'exact native recovery',flush=True)
    clean_tag='clean'
    previous=root/'clean'/'clean.log'
    if previous.is_file() and not re.search(r'RNTFS_REDO_EPOCH groups=(\d+) members=(\d+)',previous.read_text()):
        # Prior guest proved raw/overlay/native and counter existence, but the
        # guest did not print the numeric kmsg; preserve it and take the
        # instrumentation-only new sample in a separate clone.
        clean_tag='clean-counted'
    img,s=stage_run(clean_tag,source,'clean');exact(source,img,base,want(15),32)
    match=re.search(r'RNTFS_REDO_EPOCH groups=(\d+) members=(\d+)',s);assert match;groups,members=map(int,match.groups());assert 1<=groups<=16 and members==2*groups
    print('actual clean ring wrap 32 durable records, actual groups',groups,'members',members,'exact native drain',flush=True)
    if args.bundle:
        match=re.search(r'RNTFS_REDO_EPOCH_BUNDLE bundles=(\d+) large=(\d+)',s);assert match and tuple(map(int,match.groups()))==(groups,0)
        img,s=stage_run('large',source,'large');exact(source,img,base,want(15,SIZE//2),32)
        m=re.search(r'RNTFS_REDO_EPOCH groups=(\d+) members=(\d+)',s);b=re.search(r'RNTFS_REDO_EPOCH_BUNDLE bundles=(\d+) large=(\d+)',s)
        assert m and b;large_groups,large_members=map(int,m.groups());assert 1<=large_groups<=16 and large_members==2*large_groups and tuple(map(int,b.groups()))==(0,large_groups)
        if large_groups==16:check_pair(img.read_bytes(),base,num,ds,31,15,SIZE//2)
        print('actual >32-block payload fallback preserved one epoch certificate groups',large_groups,flush=True)
    img,s=stage_run('overlap-control',source,'overlap-control');raw=img.read_bytes();data=b''.join(raw[p*B:(p+1)*B] for p in ds);old=frag.oldbytes[PART:];a,b=pattern(0);assert data in (a+old,b+old);exact(source,img,base,data,2);assert 'PASS: overlapping ranges not grouped' in s
    assert vm.sha(source)==SEED_SHA and vm.sha(vm.ROOT/'rust_ntfs.ko')==module
    print('REDO_EPOCH_SUITE=PASS',root,flush=True)
if __name__=='__main__':main()
