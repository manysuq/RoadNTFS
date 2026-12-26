#!/usr/bin/env python3
"""Matched actual v2/v3 singleton, v3 epoch, native durable nonadjacent pairs."""
import argparse,csv,importlib.util,os,pathlib,random,re,shutil,tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
e=load('redo-epoch-test');gc=e.gc;m2=e.m2;frag=e.frag;B=m2.B
MODES=('v2','v3','group','native','bundle')
FIELDS=tuple(p+'_'+k for p in ('FIRST','WARM') for k in ('TOTAL_NS','A_PWRITE_NS','B_PWRITE_NS','A_TOTAL_NS','B_TOTAL_NS','READ_IOS','WRITE_IOS','WRITE_SECTORS','FLUSH_IOS'))+('SUSTAIN_WRITE_NS','DRAIN_NS','SUSTAIN_TOTAL_NS','SUSTAIN_WRITE_IOS','SUSTAIN_WRITE_SECTORS','SUSTAIN_FLUSH_IOS','SUSTAIN_ACK_P50_NS','SUSTAIN_ACK_P95_NS','SUSTAIN_ACK_MAX_NS','EPOCH_GROUPS','EPOCH_MEMBERS','GROUP_PAIRS','GROUP_ATTEMPTED','GROUP_COMMITTED','GROUP_UNMERGED','GROUP_SOLO','EPOCH_BUNDLES','EPOCH_BUNDLE_LARGE')
SOURCE=pathlib.Path('/workspace/roadntfs-home/projects/rust-ntfs-kernel-redo/tmp/redo-bench-suite-2r3xgr9j')
HASHES={1:'d5de620a1a875105d0ff4407c05342da74276f3d27c266ef37a9ca5b272103b8',32:'3ece80993a7f427064e2cad6c4e40665cb492d5afef63316c21302629d648961'}

def guest(mode,img):
    frag.guard();d=img.parent;arc=vm.initramfs('epoch-bench-'+mode,d);log=d/(mode+'.log');vm.qemu(arc,[img],log,writable=True)
    s=log.read_text();assert 'EPOCH_BENCH_GUEST=PASS' in s,s[-3000:];vm.persist(log,'epoch-bench-'+mode);return s

def main():
    if os.geteuid()==0:raise RuntimeError('No host root tests')
    p=argparse.ArgumentParser();p.add_argument('--rounds',type=int,default=6);p.add_argument('--modes',nargs='+',choices=MODES,default=MODES[:4]);p.add_argument('--layouts',nargs='+',choices=(1,32),type=int,default=(1,32));o=p.parse_args()
    assert 1<=o.rounds<=6 and len(set(o.modes))==len(o.modes) and len(set(o.layouts))==len(o.layouts)
    os.chdir(vm.ROOT);frag.guard();root=pathlib.Path(tempfile.mkdtemp(prefix='epoch-bench-suite-',dir=vm.TMP));module=vm.sha(vm.ROOT/'rust_ntfs.ko');print('PRIVATE_EPOCH_BENCH',root,'MODULE_SHA',module,flush=True)
    assert b'RNTFS_REDO_TEST_SNAPSHOT_DELAY' not in (vm.ROOT/'rust_ntfs.ko').read_bytes()
    seeds={}
    for n in o.layouts:
        src=SOURCE/f'seed-{n}/volume.img';assert vm.sha(vm.regular(src))==HASHES[n]
        v,num,ds,runs=frag.layout_info(src,frag.oldbytes);assert len(runs)==n
        jr=m2.mapping(src,m2.JNAME);assert jr==[(0,jr[0][1],m2.JLEN)] and not any(src.read_bytes()[jr[0][1]:jr[0][1]+m2.JLEN]);seeds[n]=(src,jr[0][1],v,num,ds,runs)
    rng=random.Random(92081);output=root/'matrix.csv';want=e.want(17)
    with output.open('x',newline='') as out:
        writer=csv.DictWriter(out,fieldnames=('round','runs','mode')+FIELDS);writer.writeheader()
        for r in range(1,o.rounds+1):
            order=[(n,m) for n in o.layouts for m in o.modes];rng.shuffle(order)
            for n,m in order:
                src,base,v,num,ds,runs=seeds[n];img=m2.clone(root,f'bench-{r}-{n}-{m}',src);s=guest(m,img);row=gc.values(s,FIELDS)
                for phase in ('FIRST','WARM'):
                    for who in ('A','B'):
                        assert 0<row[phase+'_'+who+'_PWRITE_NS']<=row[phase+'_'+who+'_TOTAL_NS']<=row[phase+'_TOTAL_NS']
                assert row['SUSTAIN_TOTAL_NS']==row['SUSTAIN_WRITE_NS']+row['DRAIN_NS'] and 0<row['SUSTAIN_ACK_P50_NS']<=row['SUSTAIN_ACK_P95_NS']<=row['SUSTAIN_ACK_MAX_NS']
                if m in ('group','bundle'):assert row['EPOCH_GROUPS']==row['GROUP_COMMITTED']<=18 and row['EPOCH_MEMBERS']==2*row['EPOCH_GROUPS'] and row['GROUP_PAIRS']==row['GROUP_ATTEMPTED']+row['GROUP_UNMERGED'] and row['GROUP_ATTEMPTED']==row['GROUP_COMMITTED']
                else: assert not any(row[k] for k in FIELDS if k.startswith(('EPOCH_','GROUP_')))
                assert row['EPOCH_BUNDLES']==(row['EPOCH_GROUPS'] if m=='bundle' else 0) and row['EPOCH_BUNDLE_LARGE']==0
                z,nn,dd,rr=frag.layout_info(img,want);assert (nn,dd,rr)==(num,ds,runs);assert all(v.bit(i)==z.bit(i) for i in range(v.total));assert m2.mapping(src,m2.JNAME)==m2.mapping(img,m2.JNAME)
                raw=img.read_bytes()
                if m=='native':assert raw[base:base+m2.JLEN]==src.read_bytes()[base:base+m2.JLEN]
                else:
                    assert m2.norm(raw,base)==e.expected_raw(src,base,want)
                    retired=m2.latest(raw,base)[1] if m=='v2' else e.tail(raw,base)[1]
                    assert retired==36,(retired,r,n,m)
                assert vm.sha(vm.ROOT/'rust_ntfs.ko')==module and vm.sha(src)==HASHES[n]
                print('EPOCH_MATCHED_EXACT',r,n,m,flush=True);writer.writerow(dict(round=r,runs=n,mode=m,**row));out.flush();shutil.rmtree(img.parent)
    print('EPOCH_MATCHED_MATRIX',output,flush=True)
if __name__=='__main__':main()
