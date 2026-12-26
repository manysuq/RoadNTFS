#!/usr/bin/env python3
"""Matched strict N-caller actual kernel benchmark; private regular QEMU clones only."""
import argparse,csv,importlib.util,os,pathlib,random,re,shutil,tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
a=load('redo-epoch-multiowner-test');q=load('redo-epoch-queue-test');pck=load('redo-packed-test');e=load('epoch-bench');m2=a.m2;frag=a.frag;B=m2.B
MODES=('fixed','packed','highwater','fuse','highfuse','prepared','highprep','native');WORKS=('small','wide4','wide8','multi','serial')
WORK_INFO={'small':(8,B,False),'wide4':(4,8*B,False),'wide8':(8,4*B,False),'multi':(8,B,True),'serial':(1,32*B,False)}
PHASE=('TOTAL_NS','READ_IOS','WRITE_IOS','WRITE_SECTORS','FLUSH_IOS','ACK_P50_NS','ACK_P95_NS','ACK_MAX_NS','PWRITE_P50_NS','PWRITE_P95_NS','PWRITE_MAX_NS')
FIELDS=tuple(p+'_'+k for p in ('FIRST','WARM') for k in PHASE)+('SUSTAIN_WRITE_NS','DRAIN_NS','SUSTAIN_TOTAL_NS','SUSTAIN_WRITE_IOS','SUSTAIN_WRITE_SECTORS','SUSTAIN_FLUSH_IOS','SUSTAIN_ACK_P50_NS','SUSTAIN_ACK_P95_NS','SUSTAIN_ACK_MAX_NS','SUSTAIN_PWRITE_P50_NS','SUSTAIN_PWRITE_P95_NS','SUSTAIN_PWRITE_MAX_NS','EPOCH_GROUPS','EPOCH_MEMBERS','MULTIOWNER_GROUPS','BUNDLE_GROUPS','BUNDLE_LARGE','GROUP_PAIRS','GROUP_ATTEMPTED','GROUP_COMMITTED','GROUP_UNMERGED','GROUP_SOLO')+tuple(f'QH{i}' for i in range(1,9))+('QUEUE_FALLBACK','QUEUE_TERMINAL','MAX_READY','MAX_ACTIVE','TICKET_WAITS')+('BIO_SPANS','BIO_BLOCKS','BIO_FALLBACK','BIO_FAILED','VECTOR_EPOCHS','VECTOR_SPANS','VECTOR_BLOCKS','VECTOR_FALLBACK','VECTOR_FAILED')+('PACK_PEAK_EPOCHS','PACK_PEAK_MEMBERS','PACK_PEAK_PAYLOAD','PACK_EPOCHS','PACK_HEADERS','PACK_PAYLOAD','PACK_RETIRES','PACK_HIGHWATER','PACK_DIR_TRIGGER','PACK_PAYLOAD_TRIGGER','PACK_FUSIONS','PACK_PREP_OFFERS','PACK_PREP_CLAIMS','PACK_PREP_FUSED','PACK_PREP_DECLINED')
BASE=pathlib.Path.home()/"projects"
SOURCES={False:BASE/'rust-ntfs-kernel-redo/tmp/redo-bench-suite-2r3xgr9j',True:BASE/'rust-ntfs-kernel-epoch-multiowner/tmp/redo-multiowner-suite-r2skah6q'}
HASHES={False:{1:'d5de620a1a875105d0ff4407c05342da74276f3d27c266ef37a9ca5b272103b8',32:'3ece80993a7f427064e2cad6c4e40665cb492d5afef63316c21302629d648961'},True:{1:'ff28db6a036c3b956ac49aadbb9c4f5739b6a492f33ac113826b8f5ce9d8b027',32:'45d9857a8eb72517ad7af3a618ac019e5688a2f2d754b8707c0c29e31203866e'}}

def guest(mode,work,img):
    frag.guard();d=img.parent;kind='packed-bench-'+mode+'-'+work;arc=vm.initramfs(kind,d,vm.TMP/'packed-fixed-baseline.ko' if mode=='fixed' else None);log=d/(mode+'.log');vm.qemu(arc,[img],log,writable=True)
    s=log.read_text();assert 'EPOCH_QUEUE_BENCH_GUEST=PASS' in s,s[-3000:];vm.persist(log,kind);return s

def values(s):
    out={}
    for k in FIELDS:
        m=re.findall(r'^'+re.escape(k)+r'=(\d+)\s*$',s,re.M);assert len(m)==1,(k,m);out[k]=int(m[0])
    return out

def verify_row(row,mode,work,n,part,multi):
    for phase in ('FIRST','WARM','SUSTAIN'):
        for k in ('ACK','PWRITE'):
            vals=[row[f'{phase}_{k}_{x}_NS'] for x in ('P50','P95','MAX')]
            assert 0<vals[0]<=vals[1]<=vals[2]<=row[phase+'_TOTAL_NS']
        for x in ('P50','P95','MAX'):assert row[f'{phase}_PWRITE_{x}_NS']<=row[f'{phase}_ACK_{x}_NS']
    assert row['SUSTAIN_TOTAL_NS']==row['SUSTAIN_WRITE_NS']+row['DRAIN_NS']
    g=row['EPOCH_GROUPS'];members=row['EPOCH_MEMBERS'];multi_g=row['MULTIOWNER_GROUPS'];bu=row['BUNDLE_GROUPS'];large=row['BUNDLE_LARGE'];hist=[row[f'QH{i}'] for i in range(1,9)]
    assert multi_g<=g and (multi or multi_g==0)
    if mode in ('fixed','packed','highwater','fuse','highfuse','prepared','highprep'):
        assert g==sum(hist[1:]) and members==sum((i+1)*v for i,v in enumerate(hist) if i>0)
        seen=sum((i+1)*v for i,v in enumerate(hist));f=row['QUEUE_FALLBACK']
        assert 2*f<=n*18-seen<=8*f and row['QUEUE_TERMINAL']==0 and row['MAX_READY']<=16 and row['MAX_ACTIVE']<=16
        if mode=='fixed':assert bu==sum(hist[i-1] for i in range(2,9) if i*(1+part//B)<=32) and large==g-bu
        else:assert bu==large==0
        assert not any(row[k] for k in ('GROUP_PAIRS','GROUP_ATTEMPTED','GROUP_COMMITTED','GROUP_UNMERGED','GROUP_SOLO'))
    elif mode=='pair':
        assert members==2*g and g==row['GROUP_COMMITTED']==row['GROUP_ATTEMPTED'] and row['GROUP_PAIRS']==g+row['GROUP_UNMERGED']
        assert bu+large==g and bu==(g if 2*(1+part//B)<=32 else 0)
    else:assert not any(row[k] for k in ('EPOCH_GROUPS','EPOCH_MEMBERS','MULTIOWNER_GROUPS','BUNDLE_GROUPS','BUNDLE_LARGE','GROUP_PAIRS','GROUP_ATTEMPTED','GROUP_COMMITTED','GROUP_UNMERGED','GROUP_SOLO'))
    if mode not in ('fixed','packed','highwater','fuse','highfuse','prepared','highprep'):assert not any(hist) and not any(row[k] for k in ('QUEUE_FALLBACK','QUEUE_TERMINAL','MAX_READY','MAX_ACTIVE','TICKET_WAITS'))
    assert not any(row[k] for k in FIELDS if k.startswith(('BIO_','VECTOR_')))
    if mode in ('packed','highwater','fuse','highfuse','prepared','highprep'):
        pe,pm,pp,ep,headers,payload,retires=(row[k] for k in ('PACK_PEAK_EPOCHS','PACK_PEAK_MEMBERS','PACK_PEAK_PAYLOAD','PACK_EPOCHS','PACK_HEADERS','PACK_PAYLOAD','PACK_RETIRES'))
        assert 0<pe<=14 and 0<pm<=112 and 0<pp<=258 and ep==sum(hist)+n*18-seen
        assert headers==ep and payload==headers+n*18*(part//B) and 0<retires<=ep
        assert (row['PACK_HIGHWATER'],row['PACK_DIR_TRIGGER'],row['PACK_PAYLOAD_TRIGGER'])==((1,12,193) if mode in ('highwater','highfuse','highprep') else (0,7,129))
        assert 0<=row['PACK_FUSIONS']<=retires and (mode in ('fuse','highfuse','prepared','highprep') or row['PACK_FUSIONS']==0)
        offers,claims,pf,declined=(row['PACK_PREP_'+k] for k in ('OFFERS','CLAIMS','FUSED','DECLINED'))
        if mode in ('prepared','highprep'):assert offers==claims+declined and pf<=claims and pf==row['PACK_FUSIONS']
        else:assert not any((offers,claims,pf,declined))
    else:assert not any(row[k] for k in FIELDS if k.startswith('PACK_'))

def wanted(old,work):
    n,part,multi=WORK_INFO[work];data={name:bytearray(b) for name,b in old.items()}
    for i in range(n):
        name=a.C if multi and i>=4 else a.A;off=(i%4)*(q.SIZE//4) if multi else i*(q.SIZE//n);data[name][off:off+part]=q.payload(i,17,part)
    return {name:bytes(b) for name,b in data.items()}

def main():
    if os.geteuid()==0:raise RuntimeError('No host root tests')
    p=argparse.ArgumentParser();p.add_argument('--rounds',type=int,default=6);p.add_argument('--modes',nargs='+',choices=MODES,default=MODES);p.add_argument('--layouts',nargs='+',choices=(1,32),type=int,default=(1,32));p.add_argument('--workloads',nargs='+',choices=WORKS,default=('small','wide8'));o=p.parse_args()
    assert 1<=o.rounds<=6 and all(len(set(xs))==len(xs) for xs in (o.modes,o.layouts,o.workloads))
    os.chdir(vm.ROOT);frag.guard();root=pathlib.Path(tempfile.mkdtemp(prefix='packed-bench-suite-',dir=vm.TMP));module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes()
    assert not any(x in mod for x in (b'RNTFS_TEST_EPOCH_QUEUE_DELAY',b'RNTFS_REDO_TEST_SNAPSHOT_DELAY',b'RNTFS_TEST_PACKED_FUSION',b'RNTFS_TEST_PREPARED_FUSION_READY'))
    fixed=vm.regular(vm.TMP/'packed-fixed-baseline.ko');fixed_sha='2b3b1a699beb8ad50969fbe6a114367997a9207888d7f14f86595d46a70a8b3c';assert vm.sha(fixed)==fixed_sha and not any(x in fixed.read_bytes() for x in (b'RNTFS_TEST_EPOCH_QUEUE_DELAY',b'RNTFS_REDO_TEST_SNAPSHOT_DELAY',b'RNTFS_TEST_PACKED_FUSION',b'RNTFS_TEST_PREPARED_FUSION_READY'))
    print('PRIVATE_PACKED_BENCH',root,'MODULE_SHA',module,flush=True)
    seeds={}
    for work in o.workloads:
        multi=WORK_INFO[work][2]
        for layout in o.layouts:
            if (layout,multi) in seeds:continue
            src=SOURCES[multi]/f'seed-{layout}/volume.img';assert vm.sha(vm.regular(src))==HASHES[multi][layout];raw=src.read_bytes();names=a.NAMES if multi else (a.A,)
            owners={name:a.owner(src,name) for name in names};old={name:a.OLD[name] for name in names};assert len(owners[a.A][3])==layout
            if multi:assert set(owners[a.A][2]).isdisjoint(owners[a.C][2])
            for name in names:assert a.raw_data(raw,owners[name])==old[name]
            jr=m2.mapping(src,m2.JNAME);base=jr[0][1];assert jr==[(0,base,m2.JLEN)] and not any(raw[base:base+m2.JLEN]);volume,_,_,_=frag.layout_info(src,old[a.A])
            seeds[layout,multi]=(src,raw,base,owners,old,volume)
    rng=random.Random(92083);output=root/'matrix.csv'
    with output.open('x',newline='') as out:
        writer=csv.DictWriter(out,fieldnames=('round','runs','workload','mode')+FIELDS);writer.writeheader()
        for r in range(1,o.rounds+1):
            order=[(layout,w,m) for layout in o.layouts for w in o.workloads for m in o.modes];rng.shuffle(order)
            for layout,work,mode in order:
                n,part,multi=WORK_INFO[work];src,seed,base,owners,old,orig=seeds[layout,multi];want=wanted(old,work)
                img=m2.clone(root,f'bench-{r}-{layout}-{work}-{mode}',src);s=guest(mode,work,img);row=values(s);verify_row(row,mode,work,n,part,multi)
                raw=img.read_bytes()
                if mode=='native':
                    for name,owner in owners.items():assert a.owner(img,name)==owner and a.raw_data(raw,owner)==want[name]
                    assert raw[base:base+m2.JLEN]==seed[base:base+m2.JLEN];volume,_,_,_=frag.layout_info(img,want[a.A]);assert volume.total==orig.total and all(volume.bit(i)==orig.bit(i) for i in range(orig.total))
                else:
                    a.exact_data(seed,raw,base,owners,want);assert (pck.tail(raw,base)[2] if mode in ('packed','highwater','fuse','highfuse','prepared','highprep') else q.e.tail(raw,base)[1])==n*18
                    for name,owner in owners.items():assert a.owner(img,name)==owner
                assert m2.mapping(img,m2.JNAME)==[(0,base,m2.JLEN)] and vm.sha(src)==HASHES[multi][layout] and vm.sha(vm.ROOT/'rust_ntfs.ko')==module and vm.sha(fixed)==fixed_sha
                print('PACKED_MATCHED_EXACT',r,layout,work,mode,flush=True);writer.writerow(dict(round=r,runs=layout,workload=work,mode=mode,**row));out.flush();shutil.rmtree(img.parent)
    print('PACKED_MATCHED_MATRIX',output,flush=True)
if __name__=='__main__':main()
