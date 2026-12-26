#!/usr/bin/env python3
"""Matched strict packed v2 CPU tuning, old verified normal module vs candidate and stock native; private regular QEMU clones only."""
import argparse,csv,importlib.util,os,pathlib,random,re,shutil,tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
a=load('redo-epoch-multiowner-test');q=load('redo-epoch-queue-test');pck=load('redo-packed-shadow-test');e=load('epoch-bench');m2=a.m2;frag=a.frag;B=m2.B
MODES=('adaptive','shadow','shadowasync','native');WORKS=('small','wide8','partial','serial','walk')
WORK_INFO={'small':(8,B,False),'wide8':(8,4*B,False),'partial':(8,B+17,False),'serial':(1,32*B,False),'walk':(1,B,False)}
PHASE=('TOTAL_NS','READ_IOS','WRITE_IOS','WRITE_SECTORS','FLUSH_IOS','ACK_P50_NS','ACK_P95_NS','ACK_MAX_NS','PWRITE_P50_NS','PWRITE_P95_NS','PWRITE_MAX_NS')
FIELDS=tuple(p+'_'+k for p in ('FIRST','WARM') for k in PHASE)+('SUSTAIN_WRITE_NS','DRAIN_NS','SUSTAIN_TOTAL_NS','SUSTAIN_WRITE_IOS','SUSTAIN_WRITE_SECTORS','SUSTAIN_FLUSH_IOS','SUSTAIN_ACK_P50_NS','SUSTAIN_ACK_P95_NS','SUSTAIN_ACK_MAX_NS','SUSTAIN_PWRITE_P50_NS','SUSTAIN_PWRITE_P95_NS','SUSTAIN_PWRITE_MAX_NS','EPOCH_GROUPS','EPOCH_MEMBERS')+tuple(f'QH{i}' for i in range(1,9))+('QUEUE_FALLBACK','QUEUE_TERMINAL','MAX_READY','MAX_ACTIVE','TICKET_WAITS','PACK_PEAK_EPOCHS','PACK_PEAK_MEMBERS','PACK_PEAK_PAYLOAD','PACK_EPOCHS','PACK_HEADERS','PACK_PAYLOAD','PACK_RETIRES','PARTIAL_MEMBERS','RMW_BLOCKS','ADAPT_DIRECT','ADAPT_GATHER','ADAPT_HINT','PACK_HIGHWATER','PACK_DIR_TRIGGER','PACK_PAYLOAD_TRIGGER','PACK_FUSIONS','PACK_POOL_CALLS','PACK_POOL_BLOCKS','PACK_POOL_WRAPS','PACK_POOL_FAILED','SHADOW_RETIRES','SHADOW_BLOCKS','SHADOW_FUSIONS','SHADOW_ASYNC_CAPTURES','SHADOW_ASYNC_RETIRES','SHADOW_ASYNC_FALLBACKS','SHADOW_ASYNC_PROOF_ACKS','CRC_NATIVE','CRC_OPTIMIZED','CRC_FLAGS','DSYNC_ONLY')
BASE=pathlib.Path.home()/"projects"
OLD=vm.TMP/'packed-v2-rust-crc-control.ko'
OLD_SHA='3c794739fef7e72d330a7bd9f5e585ea35c12e95e3424d282d11ff58c7f04e82'
SOURCES={False:BASE/'rust-ntfs-kernel-redo/tmp/redo-bench-suite-2r3xgr9j',True:BASE/'rust-ntfs-kernel-epoch-multiowner/tmp/redo-multiowner-suite-r2skah6q'}
HASHES={False:{1:'d5de620a1a875105d0ff4407c05342da74276f3d27c266ef37a9ca5b272103b8',32:'3ece80993a7f427064e2cad6c4e40665cb492d5afef63316c21302629d648961'},True:{1:'ff28db6a036c3b956ac49aadbb9c4f5739b6a492f33ac113826b8f5ce9d8b027',32:'45d9857a8eb72517ad7af3a618ac019e5688a2f2d754b8707c0c29e31203866e'}}

def guest(mode,work,img,dsync=False):
    assert dsync;frag.guard();d=img.parent;kind='packed-tuned-dsync-'+mode+'-'+work;old=vm.regular(OLD) if mode.startswith('ref') else None
    if old is not None:assert vm.sha(old)==OLD_SHA
    arc=vm.initramfs(kind,d,old);assert vm.sha(d/'root'/'rust_ntfs.ko')==(OLD_SHA if old is not None else vm.sha(vm.ROOT/'rust_ntfs.ko'));log=d/(mode+'.log');vm.qemu(arc,[img],log,writable=True)
    s=log.read_text();assert 'EPOCH_QUEUE_BENCH_GUEST=PASS' in s,s[-3000:];vm.persist(log,kind);return s

def values(s):
    out={}
    for k in FIELDS:
        m=re.findall(r'^'+re.escape(k)+r'=(\d+)\s*$',s,re.M);assert len(m)==1,(k,m);out[k]=int(m[0])
    return out

def verify_row(row,mode,work,n,part,multi):
    expected_crc=int(not mode.startswith('ref') and mode!='native');assert row['CRC_NATIVE']==expected_crc and row['CRC_OPTIMIZED']==int(bool(row['CRC_FLAGS']&4))
    if not expected_crc:assert not row['CRC_FLAGS']
    mode=mode.removeprefix('ref')
    for phase in ('FIRST','WARM','SUSTAIN'):
        for k in ('ACK','PWRITE'):
            vals=[row[f'{phase}_{k}_{x}_NS'] for x in ('P50','P95','MAX')]
            assert 0<vals[0]<=vals[1]<=vals[2]<=row[phase+'_TOTAL_NS']
        for x in ('P50','P95','MAX'):assert row[f'{phase}_PWRITE_{x}_NS']<=row[f'{phase}_ACK_{x}_NS']
    assert row['SUSTAIN_TOTAL_NS']==row['SUSTAIN_WRITE_NS']+row['DRAIN_NS']
    g=row['EPOCH_GROUPS'];members=row['EPOCH_MEMBERS'];hist=[row[f'QH{i}'] for i in range(1,9)];seen=sum((i+1)*v for i,v in enumerate(hist));count=n*18
    if mode=='native':
        assert not any(row[k] for k in FIELDS if k.startswith(('EPOCH_','QH','QUEUE_','MAX_','TICKET_','PACK_','PARTIAL_','RMW_','ADAPT_','SHADOW_')))
        return
    pe,pm,pp,ep,headers,payload,retires=(row[k] for k in ('PACK_PEAK_EPOCHS','PACK_PEAK_MEMBERS','PACK_PEAK_PAYLOAD','PACK_EPOCHS','PACK_HEADERS','PACK_PAYLOAD','PACK_RETIRES'))
    rounded=3 if work=='partial' else part//B;assert 0<pe<=14 and 0<pm<=112 and 0<pp<=258 and headers==ep and payload==headers+count*rounded and 0<retires<=ep
    assert (row['PACK_HIGHWATER'],row['PACK_DIR_TRIGGER'],row['PACK_PAYLOAD_TRIGGER'])==(1,12,193)
    assert 0<=row['PACK_FUSIONS']<=retires and (mode=='fusedadaptive' or row['PACK_FUSIONS']==0)
    calls,blocks,wraps,failed=(row['PACK_POOL_'+k] for k in ('CALLS','BLOCKS','WRAPS','FAILED'))
    assert not any((calls,blocks,wraps,failed))
    sr,sb,sf=(row['SHADOW_'+k] for k in ('RETIRES','BLOCKS','FUSIONS'));assert 0<=sr<=retires and 0<=sb<=count*rounded and 0<=sf<=sr
    if mode=='adaptive' or work=='walk':assert not any((sr,sb,sf))
    elif mode in ('shadow','shadowasync'):assert sf==0
    caps,ret,fall,acks=(row['SHADOW_ASYNC_'+x] for x in ('CAPTURES','RETIRES','FALLBACKS','PROOF_ACKS'))
    if mode=='shadowasync':assert caps==ret+fall and ret<=sr and acks<=ep
    else:assert not any((caps,ret,fall,acks))
    if mode=='single':assert ep==count and seen==g==members==0
    else:assert seen==count and ep==sum(hist) and g==sum(hist[1:]) and members==sum((i+1)*v for i,v in enumerate(hist) if i>0) and row['MAX_READY']<=16 and row['MAX_ACTIVE']<=16 and not row['QUEUE_FALLBACK'] and not row['QUEUE_TERMINAL']
    assert (row['PARTIAL_MEMBERS'],row['RMW_BLOCKS'])==((members,2*members) if work=='partial' else (0,0))
    if mode in ('adaptive','shadow','shadowfuse','shadowasync'):
        assert row['ADAPT_DIRECT']+row['ADAPT_GATHER']==ep and row['ADAPT_HINT']<=row['ADAPT_GATHER']
        if n==1:assert (row['ADAPT_DIRECT'],row['ADAPT_GATHER'],row['ADAPT_HINT'])==(18,0,0)
    else:assert not any(row[k] for k in ('ADAPT_DIRECT','ADAPT_GATHER','ADAPT_HINT'))

def entropy(i,step,part):
    mask=(1<<64)-1;x=(0xd6e8feb86659fd93^((step+1)*0x9e3779b97f4a7c15)^((i+1)*0xa0761d6478bd642f))&mask;out=bytearray()
    while len(out)<part:
        x=(x+0x9e3779b97f4a7c15)&mask;z=x;z=((z^(z>>30))*0xbf58476d1ce4e5b9)&mask;z=((z^(z>>27))*0x94d049bb133111eb)&mask;out+=(z^(z>>31)).to_bytes(8,'little')
    return bytes(out[:part])

def wanted(old,work):
    n,part,multi=WORK_INFO[work];data={name:bytearray(b) for name,b in old.items()}
    for step in (range(18) if work=='walk' else (17,)):
        for i in range(n):
            name=a.C if multi and i>=4 else a.A;off=step*B if work=='walk' else i*(q.SIZE//n)+(B-7 if work=='partial' else 0);data[name][off:off+part]=entropy(i,step,part)
    return {name:bytes(b) for name,b in data.items()}

def main():
    if os.geteuid()==0:raise RuntimeError('No host root tests')
    p=argparse.ArgumentParser();p.add_argument('--rounds',type=int,default=6);p.add_argument('--modes',nargs='+',choices=MODES,default=MODES);p.add_argument('--layouts',nargs='+',choices=(1,32),type=int,default=(1,32));p.add_argument('--workloads',nargs='+',choices=WORKS,default=WORKS);p.add_argument('--dsync-only',action='store_true',required=True);o=p.parse_args()
    assert 1<=o.rounds<=6 and all(len(set(xs))==len(xs) for xs in (o.modes,o.layouts,o.workloads))
    os.chdir(vm.ROOT);frag.guard();root=pathlib.Path(tempfile.mkdtemp(prefix='packed-shadow-async-'+('dsync' if o.dsync_only else 'entropy')+'-bench-suite-',dir=vm.TMP));module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes()
    assert b'RNTFS_PACKED_NATIVE_CRC32C' in mod and vm.sha(vm.regular(OLD))==OLD_SHA
    assert not any(x in mod for x in (b'RNTFS_TEST_EPOCH_QUEUE_DELAY',b'RNTFS_REDO_TEST_SNAPSHOT_DELAY',b'RNTFS_TEST_PACKED_SHADOW',b'RNTFS_TEST_PACKED_SHADOW_ASYNC_CAPTURE'))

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
                img=m2.clone(root,f'bench-{r}-{layout}-{work}-{mode}',src);s=guest(mode,work,img,o.dsync_only);row=values(s);assert row['DSYNC_ONLY']==int(o.dsync_only);verify_row(row,mode,work,n,part,multi)
                raw=img.read_bytes()
                if mode=='native':
                    for name,owner in owners.items():assert a.owner(img,name)==owner and a.raw_data(raw,owner)==want[name]
                    assert raw[base:base+m2.JLEN]==seed[base:base+m2.JLEN];volume,_,_,_=frag.layout_info(img,want[a.A]);assert volume.total==orig.total and all(volume.bit(i)==orig.bit(i) for i in range(orig.total))
                else:
                    a.exact_data(seed,raw,base,owners,want);t=pck.tail(raw,base);assert t[2]==n*18 and t[5]==(0,0,0)
                    for name,owner in owners.items():assert a.owner(img,name)==owner
                assert m2.mapping(img,m2.JNAME)==[(0,base,m2.JLEN)] and vm.sha(src)==HASHES[multi][layout] and vm.sha(vm.ROOT/'rust_ntfs.ko')==module and vm.sha(OLD)==OLD_SHA
                print('PACKED_ADAPTIVE_MATCHED_EXACT',r,layout,work,mode,flush=True);writer.writerow(dict(round=r,runs=layout,workload=work,mode=mode,**row));out.flush();shutil.rmtree(img.parent)
    print('PACKED_ADAPTIVE_MATCHED_MATRIX',output,flush=True)
if __name__=='__main__':main()
