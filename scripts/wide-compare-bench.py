#!/usr/bin/env python3
"""Randomly interleaved narrow/wide32 strict queue and matching native controls.
Each module runs only in its own existing guarded experimental checkout on
fresh private regular synthetic clones; identical guest benchmark source.
"""
import argparse,csv,hashlib,importlib.util,os,pathlib,random,re,shutil,tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
w=load('redo-wide-test');b=w.oldbench;m2=w.m2;a=w.a;frag=w.frag;B=w.B
NROOT=pathlib.Path.home()/'projects/rust-ntfs-kernel-tailguard';nsp=importlib.util.spec_from_file_location('narrow_run',NROOT/'scripts/run.py');nv=importlib.util.module_from_spec(nsp);nsp.loader.exec_module(nv)
N_SHA='2b3b1a699beb8ad50969fbe6a114367997a9207888d7f14f86595d46a70a8b3c';W_SHA='526d188d979e201468b0cf305cd07a9de91f7b9d7b048bb6a1cc9c8d07f05e05'
MODES=('narrow','wide','native-narrow','native-wide');WORKS=('small','wide8','serial')
EXTRA=('HOME_APPS','HOME_ACKS','HOME_PREFIXES','HOME_SUFFIX','HOME_WAITS','HOME_OMITTED','HOME_BATCHES','HOME_SKIPPED','WIDE_SLOTS','WIDE_TRIGGER','WIDE_PEAK');FIELDS=b.FIELDS+EXTRA

def values(s):
    d=b.values(s)
    for k in EXTRA:
        m=re.findall(r'^'+re.escape(k)+r'=(\d+)\s*$',s,re.M);assert len(m)==1,(k,m);d[k]=int(m[0])
    return d

def verify(row,mode,work):
    n,part,multi=b.WORK_INFO[work];native=mode.startswith('native');b.verify_row(row,'native' if native else 'queuemulti',work,n,part,multi)
    if native:assert not any(row[k] for k in EXTRA)
    else:
        assert row['HOME_BATCHES']>0 and row['HOME_PREFIXES']<=row['HOME_BATCHES'] and row['HOME_ACKS']<=row['HOME_APPS']
        if mode=='wide':assert row['WIDE_SLOTS']==32 and row['WIDE_TRIGGER']==16 and 0<row['WIDE_PEAK']<=32
        else:assert not any(row[k] for k in ('WIDE_SLOTS','WIDE_TRIGGER','WIDE_PEAK'))

def narrow_info(layout):
    p=vm.regular(w.SOURCES[False]/f'seed-{layout}/volume.img');assert vm.sha(p)==w.HASHES[False][layout];raw=p.read_bytes();base=m2.mapping(p,m2.JNAME)[0][1];assert m2.mapping(p,m2.JNAME)==[(0,base,m2.JLEN)] and not any(raw[base:base+m2.JLEN]);owners={a.A:a.owner(p,a.A)};old={a.A:a.OLD[a.A]};assert a.raw_data(raw,owners[a.A])==old[a.A] and len(owners[a.A][3])==layout
    return p,raw,base,owners,old

def main():
    if os.geteuid()==0:raise RuntimeError('No host root tests')
    p=argparse.ArgumentParser();p.add_argument('--seeds',type=pathlib.Path,required=True);p.add_argument('--rounds',type=int,default=6);p.add_argument('--layouts',nargs='+',choices=(1,32),type=int,default=(1,32));p.add_argument('--workloads',nargs='+',choices=WORKS,default=('small','wide8'));args=p.parse_args();assert 1<=args.rounds<=6 and len(set(args.layouts))==len(args.layouts) and len(set(args.workloads))==len(args.workloads)
    os.chdir(vm.ROOT);frag.guard();seeds=args.seeds.resolve();assert seeds.parent==vm.TMP.resolve() and seeds.name.startswith('redo-wide-seeds-')
    assert vm.sha(vm.ROOT/'rust_ntfs.ko')==W_SHA and nv.sha(nv.ROOT/'rust_ntfs.ko')==N_SHA
    for v in (vm,nv):assert not any(k in (v.ROOT/'rust_ntfs.ko').read_bytes() for k in (b'RNTFS_TEST_EPOCH_QUEUE_DELAY',b'RNTFS_REDO_TEST_SNAPSHOT_DELAY',b'RNTFS_REDO_TEST_WIDE_DELAY'))
    assert (vm.ROOT/'guest/wide_compare_bench.c').read_bytes()==(nv.ROOT/'guest/wide_compare_bench.c').read_bytes();srcsha=vm.sha(vm.ROOT/'guest/wide_compare_bench.c')
    root=pathlib.Path(tempfile.mkdtemp(prefix='wide-compare-suite-',dir=vm.TMP));nroot=pathlib.Path(tempfile.mkdtemp(prefix='wide-compare-narrow-',dir=nv.TMP));(root/'logs').mkdir();print('WIDE_COMPARE_ROOT',root,'narrow root',nroot,'same guest source SHA',srcsha,flush=True)
    infos={};volume={};hashes={}
    for layout in args.layouts:
        narrow=narrow_info(layout);wide=w.info(seeds,layout);assert narrow[3]==wide[3] and narrow[4]==wide[4]
        for geom,info in [('narrow',narrow),('wide',wide)]:
            infos[geom,layout]=info;volume[geom,layout]=frag.layout_info(info[0],info[4][a.A])[0];hashes[geom,layout]=vm.sha(info[0])
    rng=random.Random(92083);csvfile=root/'matrix.csv'
    with csvfile.open('x',newline='') as out:
        writer=csv.DictWriter(out,fieldnames=('round','runs','workload','mode','seed_sha','module_sha')+FIELDS);writer.writeheader()
        for round in range(1,args.rounds+1):
            jobs=[(layout,work,mode) for layout in args.layouts for work in args.workloads for mode in MODES];rng.shuffle(jobs)
            for layout,work,mode in jobs:
                geom='wide' if mode.endswith('wide') else 'narrow';native=mode.startswith('native');v=vm if geom=='wide' else nv;parent=root if geom=='wide' else nroot;info=infos[geom,layout];src,seed,base,owners,old=info;want=b.wanted(old,work);tag=f'bench-{round}-{layout}-{work}-{mode}';d=parent/tag;d.mkdir();img=v.clone(src,d/'volume.img');kind=f'wide-compare-{"native" if native else geom}-{work}';arc=v.initramfs(kind,d);log=d/'guest.log';v.qemu(arc,[img],log,writable=True)
                s=log.read_text();assert 'EPOCH_QUEUE_BENCH_GUEST=PASS' in s,s[-3000:];row=values(s);verify(row,mode,work);raw=img.read_bytes();n,part,multi=b.WORK_INFO[work];jlen=w.JLEN if geom=='wide' else m2.JLEN
                if native:
                    assert a.owner(img,a.A)==owners[a.A] and a.raw_data(raw,owners[a.A])==want[a.A] and raw[base:base+jlen]==seed[base:base+jlen]
                    orig=volume[geom,layout];z=frag.layout_info(img,want[a.A])[0];assert z.total==orig.total and all(z.bit(i)==orig.bit(i) for i in range(orig.total))
                elif geom=='wide':w.exact(info,img,want,n*18)
                else:a.exact_data(seed,raw,base,owners,want);assert w.e.tail(raw,base)[1]==n*18 and a.owner(img,a.A)==owners[a.A]
                assert m2.mapping(img,m2.JNAME)==[(0,base,jlen)] and vm.sha(src)==hashes[geom,layout] and vm.sha(vm.ROOT/'rust_ntfs.ko')==W_SHA and nv.sha(nv.ROOT/'rust_ntfs.ko')==N_SHA
                logcopy=root/'logs'/(tag+'.log');vm.exclusive(logcopy,data=log.read_bytes());writer.writerow(dict(round=round,runs=layout,workload=work,mode=mode,seed_sha=hashes[geom,layout],module_sha=W_SHA if geom=='wide' else N_SHA,**row));out.flush();print('WIDE_MATCHED_EXACT',round,layout,work,mode,flush=True);shutil.rmtree(d)
    print('WIDE_COMPARE_MATRIX',csvfile,flush=True)
if __name__=='__main__':main()
