#!/usr/bin/env python3
"""Wide32 exact capacity proof; private regular synthetic QEMU images only."""
import argparse,hashlib,importlib.util,json,os,pathlib,re,struct,tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
q=load('redo-multibio-queue-test');e=q.e;a=q.a;m2=q.m2;frag=q.frag;B=4096;SIZE=32*B;SLOTS=32;JLEN=(2+SLOTS*34)*B
SOURCES={False:pathlib.Path.home()/'projects/rust-ntfs-kernel-redo/tmp/redo-bench-suite-2r3xgr9j',True:pathlib.Path.home()/'projects/rust-ntfs-kernel-epoch-multiowner/tmp/redo-multiowner-suite-r2skah6q'}
HASHES={False:{1:'',32:e.SEED_SHA},True:{1:'ff28db6a036c3b956ac49aadbb9c4f5739b6a492f33ac113826b8f5ce9d8b027',32:q.MULTI_SHA}}
# Derive exact same single-owner layout1 pinned digest from already reviewed benchmark source.
oldbench=load('epoch-queue-bench');HASHES[False][1]=oldbench.HASHES[False][1]
MODES=('prep','multi-prep','narrow-refuse','options','clean','large','multi-clean','control','serial','cut','multi-cut','payload-fail','marker-fail','postflush-fail','worker-fail','tail-fail','fill','full-cut','full-fail','recover-new','recover-old','recover-multi-new','full-recover')

def guest(mode,img,cut=False,cfg=None):
    assert mode in MODES;frag.guard();d=img.parent;kind='redo-wide-'+mode;arc=vm.initramfs(kind,d);log=d/(mode+'.log');vm.qemu(arc,[img],log,writable=True,cut_marker='REDO_EPOCH_QUEUE_CUT_READY' if cut else None,fault_config=cfg)
    s=log.read_text();assert ('REDO_EPOCH_QUEUE_CUT_READY' if cut else 'REDO_EPOCH_QUEUE_GUEST=PASS') in s,s[-3000:];vm.persist(log,kind);return s

def seed_tag(layout,multi):return f'seed-{layout}'+('-multi' if multi else '')
def prepare():
    root=pathlib.Path(tempfile.mkdtemp(prefix='redo-wide-seeds-',dir=vm.TMP));metadata={};print('WIDE_SEEDS_ROOT',root,flush=True)
    for layout,multi in ((1,False),(32,False),(32,True)):
        src=SOURCES[multi]/f'seed-{layout}/volume.img';assert vm.sha(vm.regular(src))==HASHES[multi][layout]
        tag=seed_tag(layout,multi);img=m2.clone(root,tag,src);guest('multi-prep' if multi else 'prep',img)
        names=a.NAMES if multi else (a.A,);owners={name:a.owner(src,name) for name in names};old={name:a.OLD[name] for name in names}
        raw=img.read_bytes();jr=m2.mapping(img,m2.JNAME);base=jr[0][1];assert jr==[(0,base,JLEN)] and not any(raw[base:base+JLEN])
        for name,owner in owners.items():assert a.owner(img,name)==owner and a.raw_data(raw,owner)==old[name]
        assert vm.sha(src)==HASHES[multi][layout];metadata[tag]={'sha':vm.sha(img),'source':str(src),'source_sha':HASHES[multi][layout],'base':base}
        print('wide seed exact',tag,'anchor',base,'length',JLEN,'same owner physical runs',len(owners[a.A][3]),flush=True)
    vm.exclusive(root/'seeds.json',data=json.dumps(metadata,indent=2).encode());return root

def info(root,layout=32,multi=False):
    tag=seed_tag(layout,multi);md=json.loads((root/'seeds.json').read_text())[tag];p=vm.regular(root/tag/'volume.img');assert vm.sha(p)==md['sha'];src=vm.regular(pathlib.Path(md['source']));assert vm.sha(src)==md['source_sha']==HASHES[multi][layout]
    raw=p.read_bytes();base=md['base'];assert m2.mapping(p,m2.JNAME)==[(0,base,JLEN)] and not any(raw[base:base+JLEN]);names=a.NAMES if multi else (a.A,)
    owners={name:a.owner(p,name) for name in names};old={name:a.OLD[name] for name in names};assert len(owners[a.A][3])==layout
    for name in names:assert a.owner(src,name)==owners[name] and a.raw_data(raw,owners[name])==old[name]
    return p,raw,base,owners,old

def desc(base,seq):return base+(2+34*((seq-1)%SLOTS))*B
def mark(base,seq):return desc(base,seq)+33*B
def tail(raw,base):
    t=[]
    for i in range(2):
        b=raw[base+i*B:base+(i+1)*B]
        if m2.sealed(b,b'RNTFSW32'):
            assert struct.unpack_from('<QQ',b,16)==(base,JLEN) and struct.unpack_from('<II',b,80)==(SLOTS,32)
            t.append((*struct.unpack_from('<QQ',b,64),i))
    assert t;return max(t)
def cert(raw,base,first):
    b=raw[mark(base,first):mark(base,first)+B]
    if not m2.sealed(b,b'RNTFCW32') or struct.unpack_from('<Q',b,64)[0]!=first:return None
    n=struct.unpack_from('<I',b,72)[0];assert 0<n<=8;return list(struct.unpack_from('<'+'I'*n,b,80))
def exact_bytes(info,raw,data):
    _,old,base,owners,_=info;expected=bytearray(old);expected[base:base+JLEN]=raw[base:base+JLEN]
    for name,owner in owners.items():
        assert len(data[name])==SIZE
        for i,p in enumerate(owner[2]):expected[p:p+B]=data[name][i*B:(i+1)*B]
    assert raw==expected

def exact(info,img,data,retired):
    raw=img.read_bytes();exact_bytes(info,raw,data);assert tail(raw,info[2])[1]==retired
    for name,owner in info[3].items():assert a.owner(img,name)==owner
    assert m2.mapping(img,m2.JNAME)==[(0,info[2],JLEN)]

def group(info,raw,first,step=0,multi=False):
    _,_,base,owners,_=info;hashes=cert(raw,base,first)
    if hashes is None:return False
    assert len(hashes)==8;expected={}
    for i in range(8):
        name,off=q.location(i,multi);num,seq,ds,_=owners[name];expected[(num,off)]=(seq,ds[off//B],q.payload(i,step))
    for i in range(8):
        at=desc(base,first+i);d=raw[at:at+B]
        assert m2.sealed(d,b'RNTFRW32') and struct.unpack_from('<I',d,B-4)[0]==hashes[i]
        seq,num=struct.unpack_from('<QQ',d,64);off,length,count=struct.unpack_from('<QQI',d,88);assert seq==first+i and length==B and count==1
        owner_seq,pos,data=expected.pop((num,off));assert struct.unpack_from('<H',d,80)[0]==owner_seq and struct.unpack_from('<QHH',d,108)==(first,i,8)
        assert struct.unpack_from('<QI',d,128)==(pos,m2.crc32c(data)) and raw[at+B:at+2*B]==data
    assert not expected;return True

def allcerts(info,raw,expected):
    assert [seq for seq in range(1,SLOTS+1) if cert(raw,info[2],seq) is not None]==expected

def mixed(info,img,desired):
    raw=img.read_bytes();changed=0;actual={}
    for name,owner in info[3].items():
        data=a.raw_data(raw,owner);old=info[4][name];new=desired[name]
        for i in range(32):
            v=data[i*B:(i+1)*B];o=old[i*B:(i+1)*B];n=new[i*B:(i+1)*B];assert v in (o,n);changed+=v==n and n!=o
        actual[name]=data
    exact_bytes(info,raw,actual);return changed

def peak(s):
    m=re.search(r'RNTFS_REDO_WIDE slots=32 trigger=16 peak_pending=(\d+)',s);assert m,s[-1000:];n=int(m.group(1));assert 0<=n<=SLOTS;return n

def main():
    if os.geteuid()==0:raise RuntimeError('No host root tests')
    p=argparse.ArgumentParser();p.add_argument('--seeds',type=pathlib.Path);p.add_argument('--prepare-only',action='store_true');p.add_argument('--delayed',action='store_true');p.add_argument('--resume-suite',type=pathlib.Path);args=p.parse_args()
    os.chdir(vm.ROOT);frag.guard();module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes()
    for k in (b'RNTFS_TEST_EPOCH_QUEUE_DELAY',b'RNTFS_REDO_TEST_SNAPSHOT_DELAY',b'RNTFS_REDO_TEST_WIDE_DELAY'):assert (k in mod)==args.delayed
    if args.seeds:
        seeds=args.seeds.resolve();assert seeds.parent==vm.TMP.resolve() and seeds.name.startswith('redo-wide-seeds-')
    else:assert not args.delayed;seeds=prepare()
    if args.prepare_only:return
    prefix='redo-wide-'+('delayed-' if args.delayed else 'normal-')+'suite-'
    if args.resume_suite:
        root=args.resume_suite.resolve();assert root.parent==vm.TMP.resolve() and root.name.startswith(prefix)
    else:root=pathlib.Path(tempfile.mkdtemp(prefix=prefix,dir=vm.TMP))
    print('WIDE_SUITE_ROOT',root,'SEEDS',seeds,'MODULE_SHA',module,flush=True)
    one=info(seeds);multi=info(seeds,multi=True)
    def stage(tag,info,mode,cut=False,fault=None,sector=None,source=None):
        src=info[0] if source is None else source;d=root/tag;img=d/'volume.img';cfg=None
        if d.exists():
            img=vm.regular(img);assert img.stat().st_size==src.stat().st_size and vm.sha(vm.regular(d/'root'/'rust_ntfs.ko'))==module
            s=(d/(mode+'.log')).read_text();assert ('REDO_EPOCH_QUEUE_CUT_READY' if cut else 'REDO_EPOCH_QUEUE_GUEST=PASS') in s
            return img,s
        img=m2.clone(root,tag,src)
        if fault:cfg=img.parent/'fault.conf';e.conf(cfg,fault,sector)
        return img,guest(mode,img,cut,cfg)
    opt,_=stage('options',one,'options');exact(one,opt,one[4],0)
    if not args.delayed:
        src=SOURCES[False]/'seed-32/volume.img';img,s=stage('narrow-refuse',one,'narrow-refuse',source=src);assert img.read_bytes()==src.read_bytes()
        for tag,fix,want,count,part,mult in (('clean',one,q.contents(one[4],15),128,B,False),('large',one,q.contents(one[4],7,part=4*B),64,4*B,False),('multi-clean',multi,q.contents(multi[4],15,multi=True),128,B,True),('serial',one,q.contents(one[4],n=1),1,B,False)):
            img,s=stage(tag,fix,tag);exact(fix,img,want,count);h=q.stats(s,count,part,mult,expect_group=tag!='serial');print(tag,'peak',peak(s),flush=True)
            if tag!='serial':assert peak(s)>=16
        img,s=stage('control',one,'control');raw=a.raw_data(img.read_bytes(),one[3][a.A]);old=one[4][a.A];assert raw in (q.payload(0)+old[B:],q.payload(1)+old[B:]);exact(one,img,{a.A:raw},2);assert q.stats(s,2,expect_group=False)==[2,0,0,0,0,0,0,0]
    else:
        for tag,fix,mult in (('cut',one,False),('multi-cut',multi,True)):
            img,s=stage(tag,fix,tag,True);raw=img.read_bytes();assert tail(raw,fix[2])[1]==0 and group(fix,raw,1,multi=mult);allcerts(fix,raw,[1]);exact_bytes(fix,raw,fix[4]);assert 'QUEUE_ALL_ACK=8' in s
            rec,_=stage(tag+'-recovery',fix,'recover-multi-new' if mult else 'recover-new',source=img);exact(fix,rec,q.contents(fix[4],multi=mult),8)
        base=one[2];new=q.contents(one[4]);first=one[3][a.A][2][0]
        for label,sector in (('payload',desc(base,2)//512),('marker',mark(base,1)//512),('postflush',0),('worker',first//512),('tail',(base+(1-tail(opt.read_bytes(),base)[2])*B)//512)):
            src=opt if label in ('postflush','worker','tail') else one[0];img,s=stage(label+'-fail',one,label+'-fail',True,label,sector,src);raw=img.read_bytes();assert tail(raw,base)[1]==0;valid=group(one,raw,1);allcerts(one,raw,[1] if valid else [])
            if label in ('payload','marker','postflush'):
                assert 'QUEUE_ALL_EIO=8' in s;exact_bytes(one,raw,one[4]);assert valid==(label=='postflush')
                if label=='postflush':q.post_trace(s,base) # first eight physical slots have same offsets in both geometries
            else:
                assert valid and 'QUEUE_ALL_ACK=8' in s;changed=mixed(one,img,new);assert changed==8 if label=='tail' else changed<=7
            if label!='postflush':assert re.search(fr'I/O error, dev vda, sector {sector} op 0x1:\(WRITE\)',s)
            rec,_=stage(label+'-recovery',one,'recover-new' if valid else 'recover-old',source=img);exact(one,rec,new if valid else one[4],8 if valid else 0)
            print('wide',label,'exact recovery',flush=True)
        img,s=stage('fill',one,'fill');exact(one,img,q.contents(one[4],4),40);assert q.stats(s,40)==[0,0,0,0,0,0,0,5] and peak(s)==32 and 'RNTFS_REDO_TEST_WIDE_WAIT members=8' in s
        for tag in ('full-cut','full-fail'):
            failing=tag=='full-fail';img,s=stage(tag,one,tag,True,'worker' if failing else None,first//512,opt if failing else None);raw=img.read_bytes();assert tail(raw,base)[1]==0 and s.count('QUEUE_ALL_ACK=8')==4
            allcerts(one,raw,[1,9,17,25]);assert all(group(one,raw,1+8*i,i) for i in range(4))
            if failing:
                assert 'QUEUE_ALL_EIO=8' in s and 'RNTFS_REDO_TEST_WIDE_WAIT members=8' in s and re.search(fr'I/O error, dev vda, sector {first//512} op 0x1:\(WRITE\)',s)
                # Low-traffic 100ms timer may capture the first complete
                # epoch BEFORE threshold16 in this correctness-delay module.
                # Require every changed full block from ONE actual earlier
                # committed epoch, never a mixture of suffix postimages.
                candidates=[]
                for step in range(4):
                    try:changed=mixed(one,img,q.contents(one[4],step))
                    except AssertionError:continue
                    if changed==7:candidates.append(step)
                assert len(candidates)==1,candidates
                print('wide failed snapshot raw exact older epoch',candidates[0]+1,'seven blocks, one old',flush=True)
            else:exact_bytes(one,raw,one[4])
            rec,_=stage(tag+'-recovery',one,'full-recover',source=img);exact(one,rec,q.contents(one[4],3),32)
            print('actual four full eight-member certs /32 original ACK; '+('fifth waits then EIO' if failing else 'HOME old at cut')+'; exact recovered new',flush=True)
    assert vm.sha(vm.ROOT/'rust_ntfs.ko')==module
    info(seeds);info(seeds,multi=True);print('WIDE_SUITE=PASS',root,flush=True)
if __name__=='__main__':main()
