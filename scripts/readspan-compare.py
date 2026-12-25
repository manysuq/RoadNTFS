#!/usr/bin/env python3
"""Same guest, exact baseline/new modules + native rotated order. RO only."""
import importlib.util,pathlib,tempfile,os,statistics,collections,hashlib
import run as vm
spec=importlib.util.spec_from_file_location('lr',pathlib.Path(__file__).with_name('large-runs-test.py'))
lr=importlib.util.module_from_spec(spec);spec.loader.exec_module(lr)
def main():
    if os.geteuid()==0:raise RuntimeError('Never host root')
    os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.run('make','-j2')
    old=vm.TMP/'readspan-old.ko';assert old.is_file() and not old.is_symlink()
    print("EXACT_MODULE_SHA",vm.sha(old),vm.sha(vm.ROOT/'rust_ntfs.ko'),flush=True)
    with tempfile.TemporaryDirectory(prefix='readspan-compare-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,128*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('large-runs-prepare',d),[seed],log,writable=True);assert 'LARGE_RUN_PREP=PASS' in log.read_text()
        payload=bytes((i*37+(i>>9)+13)%251 for i in range(lr.SIZE));src=root/'payload';vm.exclusive(src,data=payload);vm.run('ntfscp','-f',seed,src,'/heavy.bin')
        paths=[]
        for mode,count in [('single',81),('max',4096)]:
            p=root/(mode+'.img');assert lr.build(seed,p,payload,mode)==count;paths.append(p)
        d=root/'bench';d.mkdir();log=d/'guest.log';before=[vm.sha(p) for p in paths]
        vm.qemu(vm.initramfs('readspan-compare',d,old_module=old),paths,log)
        output=log.read_text();assert 'LARGE_RUN_BENCH=PASS' in output;assert [vm.sha(p) for p in paths]==before
        samples=collections.defaultdict(dict);sums=collections.defaultdict(set)
        for line in output.splitlines():
            if line.startswith('LARGE_BENCH '):
                dct=dict(x.split('=',1) for x in line.split()[1:]);k=(dct['dataset'],dct['workload'],dct['cache'],dct['driver'])
                rep=int(dct['rep']);assert rep not in samples[k];samples[k][rep]=float(dct['ms']);sums[k[:2]].add((dct['sum'],dct['units']))
        assert len(samples)==36 and all(set(x)==set(range(6)) for x in samples.values()) and all(len(x)==1 for x in sums.values())
        for ds,work,cache in sorted(set(k[:3] for k in samples)):
            old_ms=[samples[(ds,work,cache,'rust-old')][i] for i in range(6)]
            new_ms=[samples[(ds,work,cache,'rust-new')][i] for i in range(6)]
            stock=[samples[(ds,work,cache,'ntfs3')][i] for i in range(6)]
            om,nm,sm=map(statistics.median,(old_ms,new_ms,stock))
            print(f"READSPAN_COMPARE {ds} {work} {cache}: old {om:.3f} {old_ms}; new {nm:.3f} {new_ms}; native {sm:.3f} {stock}; own {om/nm:.3f}x stock/new {sm/nm:.3f}x",flush=True)
        vm.persist(log,'readspan-compare')
if __name__=="__main__":main()
