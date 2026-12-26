#!/usr/bin/env python3
"""Matched ordinary O_RDWR pwrite acceptance + explicit final fsync and drain.
Private synthetic regular images only; strict control still commits each call.
"""
import argparse,csv,importlib.util,os,pathlib,random,re,shutil,tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
a=load('redo-epoch-multiowner-test');q=load('redo-epoch-queue-test');pck=load('redo-packed-test');m2=a.m2;frag=a.frag;B=m2.B
MODES=('strict','buffered','native');WORKS=('small','wide8','partial','serial','walk','multi');REPEAT=128;STEPS=REPEAT+2
WORK_INFO={'small':(8,B,False),'wide8':(8,4*B,False),'partial':(8,B+17,False),'serial':(1,32*B,False),'walk':(1,B,False),'multi':(8,B,True)}
IO=('READ_IOS','WRITE_IOS','WRITE_SECTORS','FLUSH_IOS');LAT=('PWRITE_P50_NS','PWRITE_P95_NS','PWRITE_MAX_NS')
FIELDS=('ORDINARY_FLAGS','CALLS','ACCEPTED_BYTES','FIRST_WRITE_NS','WARM_WRITE_NS','SUSTAIN_WRITE_NS','FENCE_NS','DRAIN_NS','SUSTAIN_TOTAL_NS')+tuple(f'{p}_{k}' for p in ('FIRST','WARM','SUSTAIN_WRITE','FENCE','DRAIN','SUSTAIN') for k in IO)+tuple(f'{p}_{k}' for p in ('FIRST','WARM','SUSTAIN') for k in LAT)+('PACK_EPOCHS','PACK_HEADERS','PACK_PAYLOAD','PACK_RETIRES','PACK_PEAK_EPOCHS','PACK_PEAK_MEMBERS','PACK_PEAK_PAYLOAD','EPOCH_GROUPS','EPOCH_MEMBERS','WB_CALLS','WB_BYTES','WB_EPOCHS','WB_MEMBERS','WB_PAGES','WB_ERRORS','WB_MAX_PAGES','WB_MAX_MEMBERS')
BASE=pathlib.Path.home()/'projects';SOURCES={False:BASE/'rust-ntfs-kernel-redo/tmp/redo-bench-suite-2r3xgr9j',True:BASE/'rust-ntfs-kernel-epoch-multiowner/tmp/redo-multiowner-suite-r2skah6q'}
HASHES={False:{1:'d5de620a1a875105d0ff4407c05342da74276f3d27c266ef37a9ca5b272103b8',32:'3ece80993a7f427064e2cad6c4e40665cb492d5afef63316c21302629d648961'},True:{1:'ff28db6a036c3b956ac49aadbb9c4f5739b6a492f33ac113826b8f5ce9d8b027',32:'45d9857a8eb72517ad7af3a618ac019e5688a2f2d754b8707c0c29e31203866e'}}
PINNED=vm.TMP/'binaries'/'strict-v1-control.ko';PINNED_SHA='231d05cebe07f0052ae1c02e9077b1e90750b4859749e3350cb2ced63c044632'
def guest(mode,work,img,module):
    frag.guard();d=img.parent;kind='packed-buffered-bench-'+mode+'-'+work;arc=vm.initramfs(kind,d);assert vm.sha(d/'root'/'rust_ntfs.ko')==module
    log=d/(mode+'.log');vm.qemu(arc,[img],log,writable=True)
    s=log.read_text();assert 'PACKED_BUFFERED_BENCH_GUEST=PASS' in s,s[-3000:];vm.persist(log,kind);return s

def values(s):
    out={}
    for k in FIELDS:
        m=re.findall(r'^'+re.escape(k)+r'=(\d+)\s*$',s,re.M);assert len(m)==1,(k,m);out[k]=int(m[0])
    return out

def verify_row(row,mode,work,n,part):
    assert row['ORDINARY_FLAGS']==1 and row['CALLS']==n*REPEAT and row['ACCEPTED_BYTES']==n*REPEAT*part
    assert row['SUSTAIN_TOTAL_NS']==row['SUSTAIN_WRITE_NS']+row['FENCE_NS']+row['DRAIN_NS']
    for phase in ('FIRST','WARM','SUSTAIN'):
        vals=[row[f'{phase}_{k}'] for k in LAT];assert 0<vals[0]<=vals[1]<=vals[2]<=row[phase+'_WRITE_NS']
    for k in IO:assert row['SUSTAIN_'+k]==sum(row[p+'_'+k] for p in ('SUSTAIN_WRITE','FENCE','DRAIN'))
    ep=row['PACK_EPOCHS'];hdr=row['PACK_HEADERS'];pl=row['PACK_PAYLOAD'];ret=row['PACK_RETIRES'];pe=row['PACK_PEAK_EPOCHS'];pm=row['PACK_PEAK_MEMBERS'];pp=row['PACK_PEAK_PAYLOAD'];g=row['EPOCH_GROUPS'];members=row['EPOCH_MEMBERS']
    wb=tuple(row['WB_'+k] for k in ('CALLS','BYTES','EPOCHS','MEMBERS','PAGES','ERRORS','MAX_PAGES','MAX_MEMBERS'))
    if mode=='native':assert not any((ep,hdr,pl,ret,pe,pm,pp,g,members,*wb));return
    assert 0<pe<=14 and 0<pm<=112 and 0<pp<=258 and hdr>=ep>0 and 0<ret<=ep
    if mode=='strict':
        rounded=3 if work=='partial' else part//B;assert ep==STEPS*n and not g and not members and pl==hdr+STEPS*n*rounded and not any(wb)
    else:
        calls,bytes_,epochs,nm,pages,errors,mp,mm=wb;assert calls==STEPS*n and bytes_==STEPS*n*part and epochs==ep and not errors and not g and not members and 0<mp<=32 and 0<mm<=8 and nm>=ep and pages>=nm and pl==hdr+pages

def entropy(i,step,part):
    mask=(1<<64)-1;x=(0xd6e8feb86659fd93^((step+1)*0x9e3779b97f4a7c15)^((i+1)*0xa0761d6478bd642f))&mask;out=bytearray()
    while len(out)<part:
        x=(x+0x9e3779b97f4a7c15)&mask;z=x;z=((z^(z>>30))*0xbf58476d1ce4e5b9)&mask;z=((z^(z>>27))*0x94d049bb133111eb)&mask;out+=(z^(z>>31)).to_bytes(8,'little')
    return bytes(out[:part])
def wanted(old,work):
    n,part,multi=WORK_INFO[work];data={name:bytearray(b) for name,b in old.items()};files=2 if multi else 1
    for step in (range(STEPS-32,STEPS) if work=='walk' else (STEPS-1,)):
        for i in range(n):
            name=a.C if multi and i>=n//2 else a.A
            off=(step%32)*B if work=='walk' else (i%(n//files))*(q.SIZE//(n//files))+(B-7 if work=='partial' else 0)
            data[name][off:off+part]=entropy(i,step,part)
    return {name:bytes(b) for name,b in data.items()}
def main():
    if os.geteuid()==0:raise RuntimeError('No host root tests')
    p=argparse.ArgumentParser();p.add_argument('--rounds',type=int,default=6);p.add_argument('--modes',nargs='+',choices=MODES,default=MODES);p.add_argument('--layouts',nargs='+',choices=(1,32),type=int,default=(1,32));p.add_argument('--workloads',nargs='+',choices=WORKS,default=('small','wide8','partial','serial','walk','multi'));o=p.parse_args()
    assert 1<=o.rounds<=6 and all(len(set(xs))==len(xs) for xs in (o.modes,o.layouts,o.workloads))
    os.chdir(vm.ROOT);frag.guard();root=pathlib.Path(tempfile.mkdtemp(prefix='packed-buffered-bench-suite-',dir=vm.TMP));module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes()
    assert vm.sha(vm.regular(PINNED))==PINNED_SHA and not any(x in mod for x in (b'RNTFS_TEST_EPOCH_QUEUE_DELAY',b'RNTFS_REDO_TEST_SNAPSHOT_DELAY',b'RNTFS_TEST_PACKED_BUFFERED'))
    print('PRIVATE_BUFFERED_BENCH',root,'MODULE_SHA',module,flush=True)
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
                img=m2.clone(root,f'bench-{r}-{layout}-{work}-{mode}',src);s=guest(mode,work,img,module);row=values(s);verify_row(row,mode,work,n,part)
                raw=img.read_bytes()
                if mode=='native':
                    for name,owner in owners.items():assert a.owner(img,name)==owner and a.raw_data(raw,owner)==want[name]
                    assert raw[base:base+m2.JLEN]==seed[base:base+m2.JLEN];volume,_,_,_=frag.layout_info(img,want[a.A]);assert volume.total==orig.total and all(volume.bit(i)==orig.bit(i) for i in range(orig.total))
                else:
                    a.exact_data(seed,raw,base,owners,want);tail=pck.tail(raw,base);assert tail[2]>0
                    if mode=='strict':assert tail[2]==n*STEPS
                    else:assert tail[2]==row['WB_MEMBERS']
                    for name,owner in owners.items():assert a.owner(img,name)==owner
                assert m2.mapping(img,m2.JNAME)==[(0,base,m2.JLEN)] and vm.sha(src)==HASHES[multi][layout] and vm.sha(vm.ROOT/'rust_ntfs.ko')==module and vm.sha(PINNED)==PINNED_SHA
                print('PACKED_BUFFERED_MATCHED_EXACT',r,layout,work,mode,flush=True);writer.writerow(dict(round=r,runs=layout,workload=work,mode=mode,**row));out.flush();shutil.rmtree(img.parent)
    print('PACKED_BUFFERED_MATCHED_MATRIX',output,flush=True)
if __name__=='__main__':main()
