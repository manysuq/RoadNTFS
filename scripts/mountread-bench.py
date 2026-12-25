#!/usr/bin/env python3
"""One readonly synthetic fixture; matched mount and ordinary metadata/read timings."""
import collections,pathlib,tempfile,statistics,shutil,importlib.util
import run as vm
spec=importlib.util.spec_from_file_location('prefix_seed',pathlib.Path(__file__).with_name('prefix-bench.py'));mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)

def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT);vm.run('make','-j2');img=mod.seed();before=vm.sha(img)
    with tempfile.TemporaryDirectory(prefix='mountreadbench-',dir=vm.TMP) as path:
        d=pathlib.Path(path)
        for n in ('baseline-rust_ntfs.ko','single-rust_ntfs.ko'):shutil.copyfile(vm.regular(vm.TMP/n),d/n)
        log=d/'bench.log';vm.qemu(vm.initramfs('mountreadbench',d),[img],log,writable=False)
        output=log.read_text();assert 'MOUNTREAD_GUEST=PASS' in output;samples=collections.defaultdict(dict);sums=collections.defaultdict(set);ios=collections.defaultdict(dict)
        for line in output.splitlines():
            if line.startswith('MOUNTBENCH '):
                t=dict(x.split('=',1) for x in line.split()[1:]);key=(t['workload'],t['driver']);rep=int(t['rep']);assert rep not in samples[key];samples[key][rep]=float(t['ms']);ios[key][rep]=int(t['sectors']);sums[t['workload']].add(t['sum'])
        assert len(samples)==12 and all(set(t)==set(range(8)) for t in samples.values());assert len(sums)==3 and all(len(s)==1 for s in sums.values())
        for key,v in sorted(samples.items()):print(*key,statistics.median(v.values()),'samples',v,'read sectors',ios[key])
        assert vm.sha(img)==before;vm.persist(log,'mountreadbench')
    print('MOUNTREAD_SUITE=PASS: all synthetic images unchanged.')
if __name__=='__main__':main()
