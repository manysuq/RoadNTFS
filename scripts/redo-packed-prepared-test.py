#!/usr/bin/env python3
"""Prepared async prefix handoff, bounded fallback and strict private QEMU/raw proof."""
import argparse, importlib.util, os, pathlib, re, struct, tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
f=load('redo-packed-fusion-test');pck=f.pck;q=f.q;a=f.a;m2=f.m2;B=4096
MAX=pathlib.Path.home()/'projects/rust-ntfs-kernel-epoch-bio-queue/tmp/redo-multibio-max-suite-r_lorg_7/prep/volume.img'
MAX_SHA='18964fde36dbcbc01981c2cdeb93c632c1eab07cd871904d6633b27e34870890'

def guest(mode,img,cut=False,fault=None):
    q.frag.guard();d=img.parent;kind='redo-packed-prepared-'+mode;arc=vm.initramfs(kind,d);log=d/(mode+'.log')
    vm.qemu(arc,[img],log,writable=True,cut_marker='REDO_PACKED_CUT_READY' if cut else None,fault_config=fault)
    s=log.read_text();assert ('REDO_PACKED_CUT_READY' if cut else 'REDO_PACKED_GUEST=PASS') in s,s[-3000:];vm.persist(log,kind);return s

def native_owner(img,name,size=128*B):
    s=vm.run('ntfsinfo','-F','/'+name,img,capture_output=True,text=True).stdout
    num=int(re.search(r'Dumping Inode (\d+)',s).group(1));seq=int(re.search(r'MFT Record Seq\. Numb\.:\s*(\d+)',s).group(1));runs=m2.mapping(img,name);ds=[];off=0
    for v,l,n in runs:
        assert v==off and n>0 and l%B==0 and n%B==0;ds.extend(range(l,l+n,B));off+=n
    assert off==size and len(ds)==len(set(ds))==size//B and num>=16 and seq>0;return num,seq,tuple(ds),runs

def max_info():
    src=vm.regular(MAX);assert vm.sha(src)==MAX_SHA;raw=src.read_bytes();owners={n:native_owner(src,n) for n in a.NAMES};assert set(owners[a.A][2]).isdisjoint(owners[a.C][2]);old={n:a.raw_data(raw,o) for n,o in owners.items()};assert old[a.A]==bytes((17*i+9)%251+1 for i in range(128*B)) and old[a.C]==bytes((23*i+89)%251+1 for i in range(128*B))
    jr=m2.mapping(src,m2.JNAME);base=jr[0][1];assert jr==[(0,base,m2.JLEN)] and not any(raw[base:base+m2.JLEN]);return src,raw,base,owners,old

def max_wanted(info,step):
    out={n:bytearray(b) for n,b in info[4].items()}
    for i in range(8):
        name=a.C if i>=4 else a.A;off=(i%4)*32*B;out[name][off:off+32*B]=q.payload(i,step,32*B)
    return {n:bytes(b) for n,b in out.items()}

def max_exact_bytes(info,raw,data):
    _,seed,base,owners,_=info;expected=bytearray(seed)
    for name,o in owners.items():
        for i,p in enumerate(o[2]):expected[p:p+B]=data[name][i*B:(i+1)*B]
    expected[base:base+m2.JLEN]=raw[base:base+m2.JLEN];assert raw==expected

def max_exact(info,img,step,retired):
    raw=img.read_bytes();max_exact_bytes(info,raw,max_wanted(info,step));assert pck.tail(raw,info[2])[2]==retired
    for name,o in info[3].items():assert native_owner(img,name)==o
    assert m2.mapping(img,m2.JNAME)==[(0,info[2],m2.JLEN)]

def max_cert(info,raw,epoch,step):
    c=pck.cert(raw,info[2],epoch);assert c and c[:7]==(epoch,8*(epoch-1)+1,258*(epoch-1),8,256,2,258);expected={}
    for i in range(8):
        name=a.C if i>=4 else a.A;off=(i%4)*32*B;num,seq,ds,_=info[3][name];expected[(num,off)]=(seq,list(ds[off//B:off//B+32]),q.payload(i,step,32*B))
    for owner,seq,off,length,ds,d in c[7]:assert length==32*B and expected.pop((owner,off))==(seq,ds,d)
    assert not expected

def trace(info,s,epochs=2,partial=False,multi=False,fail=False):
    t,fs,ws=f.trace_parts(s,'PREP_TRACE');status=[int(x.group(1)) for x in fs];assert status==[0]*(epochs*2-1)+([-5] if fail else [0]),t
    n=1 if partial else 8;stride=n+1;base,owners=info[2],info[3];home=set()
    for i in range(n):
        name,off=(a.A,17) if partial else q.location(i,multi);p=owners[name][2][off//B]//512;home.update(range(p,p+8))
    spans={};seen={}
    for ep in range(1,epochs+1):
        p=pck.payload(base,(ep-1)*stride)//512;spans['p'+str(ep)]=set(range(p,p+stride*8));p=pck.marker(base,ep)//512;spans['c'+str(ep)]=set(range(p,p+8))
    spans['home']=home;spans['tail']=set(range(base//512,base//512+8))
    for k in spans:seen[k]=set()
    for at,sec,count,err in ws:
        assert err==0,t;covered=set(range(sec,sec+count));matches=[k for k,v in spans.items() if covered<=v];assert len(matches)==1,(sec,count,matches,t);k=matches[0];assert not seen[k]&covered;seen[k]|=covered
        if k=='home':assert fs[1].start()<at<fs[-2].start(),t
        elif k=='tail':assert fs[-2].start()<at<fs[-1].start(),t
        elif k.startswith('p'):
            ep=int(k[1:])
            assert at<fs[2*ep-2].start() and (ep==1 or at>fs[2*ep-3].start()),t
        else:
            ep=int(k[1:]);assert fs[2*ep-2].start()<at<fs[2*ep-1].start(),t
    assert seen==spans,(seen,spans,t);print('actual prepared trace epochs',epochs,'HOME completed before shared edge; no extra flush',status,flush=True)

def stats(s,minoffers,claims,wait=0):
    d={k:int(v) for k,v in re.findall(r'^(PREP_(?:OFFERS|CLAIMS|FUSED|DECLINED|WAITS))=(\d+)$',s,re.M)};assert len(d)==5,d;assert d['PREP_OFFERS']>=minoffers and d['PREP_OFFERS']==d['PREP_CLAIMS']+d['PREP_DECLINED'] and d['PREP_FUSED']<=d['PREP_CLAIMS'] and d['PREP_WAITS']>=wait
    if claims is not None:assert d['PREP_CLAIMS']==claims
    print('actual prepared stats',d,flush=True);return d

def main():
    assert os.geteuid()!=0;os.chdir(vm.ROOT);q.frag.guard();p=argparse.ArgumentParser();p.add_argument('--delayed',action='store_true');p.add_argument('--resume-suite',type=pathlib.Path);args=p.parse_args();module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes()
    for mark in (b'RNTFS_TEST_EPOCH_QUEUE_DELAY',b'RNTFS_REDO_TEST_SNAPSHOT_DELAY',b'RNTFS_TEST_PREPARED_FUSION_READY'):assert (mark in mod)==args.delayed
    assert b'RNTFS_TEST_PACKED_FUSION\n' not in mod
    pre='redo-packed-prepared-'+('delayed-' if args.delayed else 'normal-')+'suite-'
    if args.resume_suite:root=args.resume_suite.resolve();assert root.parent==vm.TMP.resolve() and root.name.startswith(pre)
    else:root=pathlib.Path(tempfile.mkdtemp(prefix=pre,dir=vm.TMP))
    print('PREPARED_SUITE_DIR',root,'MODULE_SHA',module,flush=True);single=q.source_info();multi=q.source_info(True)
    def stage(tag,info,mode,cut=False,fault=None,source=None):
        src=info[0] if source is None else source;d=root/tag;img=d/'volume.img'
        if d.exists():
            img=vm.regular(img);assert vm.sha(vm.regular(d/'root'/'rust_ntfs.ko'))==module;s=(d/(mode+'.log')).read_text();assert ('REDO_PACKED_CUT_READY' if cut else 'REDO_PACKED_GUEST=PASS') in s;return img,s
        img=m2.clone(root,tag,src);cfg=None
        if fault is not None:
            cfg=d/'fault.conf';k,sector=fault
            if k=='secondflush':f.flush_conf(cfg,True)
            else:q.e.conf(cfg,'payload',sector)
        return img,guest(mode,img,cut,cfg)
    opt,s=stage('options',single,'options');f.exact(single,opt,single[4],0);stats(s,0,0)
    if not args.delayed:
        img,s=stage('clean',single,'clean');f.exact(single,img,q.contents(single[4],31),256);stats(s,1,None)
    else:
        mopt,_=stage('multi-options',multi,'options');f.exact(multi,mopt,multi[4],0)
        for tag,info,mult,partial,epochs,seed in (('cut',single,False,False,2,opt),('multi-cut',multi,True,False,2,mopt),('single-cut',single,False,True,2,opt),('suffix-cut',single,False,False,3,opt)):
            n=1 if partial else 8;img,s=stage(tag,info,tag,True,source=seed);raw=img.read_bytes();assert pck.tail(raw,info[2])[1:4]==(1,n,n+1)
            for i in range(1,epochs+1):assert f.check_cert(info,raw,i,i-1,mult,partial)
            a.exact_data(info[1],raw,info[2],info[3],f.wanted(info,0,mult,partial));assert f'PREP_PRIOR_ACK={n}' in s and f'PREP_NEW_ACK={n}' in s
            if epochs==3:assert f'PREP_SUFFIX_ACK={n}' in s
            trace(info,s,epochs,partial,mult)
            mode='recover-'+('multi-new' if mult else 'single-new' if partial else 'suffix' if epochs==3 else 'new');rec,_=stage(tag+'-recover',info,mode,source=img);f.exact(info,rec,f.wanted(info,epochs-1,mult,partial),epochs*n);print('actual prepared exact retained suffix/native',tag,flush=True)
        for tag in ('close','timeout'):
            img,s=stage(tag,single,tag,source=opt);f.exact(single,img,f.wanted(single,0),8);d=stats(s,1,0);assert d['PREP_DECLINED']==1
        img,s=stage('secondflush-fail',single,'secondflush-fail',True,('secondflush',0),opt);raw=img.read_bytes();assert pck.tail(raw,single[2])[2]==8 and f.check_cert(single,raw,1,0) and f.check_cert(single,raw,2,1);a.exact_data(single[1],raw,single[2],single[3],f.wanted(single,0));assert 'QUEUE_ALL_EIO=8' in s;d=stats(s,1,1);assert d['PREP_FUSED']==0;trace(single,s,fail=True);rec,_=stage('secondflush-recover',single,'recover-new',source=img);f.exact(single,rec,f.wanted(single,1),16)
        mi=max_info();img,s=stage('full-wait',mi,'full-wait');max_exact(mi,img,1,16);d=stats(s,1,0,1);assert d['PREP_FUSED']==0;max_cert(mi,img.read_bytes(),2,1);print('actual maximum258 full nonfit waits, ordinary fallback exact',flush=True)
        sector=mi[3][a.A][2][0]//512;img,s=stage('full-fail',mi,'full-fail',True,('home',sector));raw=img.read_bytes();assert pck.tail(raw,mi[2])[2]==0;max_cert(mi,raw,1,0);assert pck.cert(raw,mi[2],2) is None and 'QUEUE_ALL_EIO=8' in s;d=stats(s,0,0,1);assert d['PREP_FUSED']==0
        prior=max_wanted(mi,0);actual={n:a.raw_data(raw,o) for n,o in mi[3].items()}
        for name,val in actual.items():
            for i in range(128):assert val[i*B:(i+1)*B] in (mi[4][name][i*B:(i+1)*B],prior[name][i*B:(i+1)*B])
        max_exact_bytes(mi,raw,actual);_,_,writes=f.trace_parts(s,'PREP_TRACE');assert any(sec<=sector<sec+n and err==-5 for _,sec,n,err in writes)
        rec,_=stage('full-fail-recover',mi,'recover-max-prior',source=img);max_exact(mi,rec,0,8);assert vm.sha(MAX)==MAX_SHA;print('actual full-ring waiter EIO, all prior max258 exact native',flush=True)
    assert vm.sha(single[0])==q.SINGLE_SHA and vm.sha(multi[0])==q.MULTI_SHA and vm.sha(vm.ROOT/'rust_ntfs.ko')==module;print('PACKED_PREPARED_SUITE=PASS',root,flush=True)
if __name__=='__main__':main()
