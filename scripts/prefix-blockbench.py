#!/usr/bin/env python3
"""Warm block cache / reclaimed dentry control, actual guest disk counters."""
import collections,pathlib,tempfile,statistics,shutil,importlib.util
import run as vm
spec=importlib.util.spec_from_file_location('prefix_seed',pathlib.Path(__file__).with_name('prefix-bench.py'));mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)

def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT);vm.run('make','-j2');img=mod.seed();before=vm.sha(img)
    with tempfile.TemporaryDirectory(prefix='prefixblockbench-',dir=vm.TMP) as path:
        d=pathlib.Path(path);shutil.copyfile(vm.regular(vm.TMP/'baseline-rust_ntfs.ko'),d/'baseline-rust_ntfs.ko');log=d/'bench.log';vm.qemu(vm.initramfs('prefixblockbench',d),[img],log,writable=False)
        output=log.read_text();assert 'PREFIXBLOCKBENCH_GUEST=PASS' in output;samples=collections.defaultdict(dict);sums=collections.defaultdict(set);io=0
        for line in output.splitlines():
            if line.startswith('BLOCKBENCH '):
                t=dict(x.split('=',1) for x in line.split()[1:]);key=(t['workload'],t['driver']);rep=int(t['rep']);assert rep not in samples[key];samples[key][rep]=float(t['ms']);sums[t['workload']].add((t['units'],t['sum']));io+=int(t['read_sectors']);assert int(t['dentries_before'])-int(t['dentries_after'])>=int(t['units'])//2
        assert len(samples)==9 and all(set(t)==set(range(6)) for t in samples.values());assert len(sums)==3 and all(len(s)==1 for s in sums.values())
        for key,v in sorted(samples.items()):print(*key,statistics.median(v.values()),'samples',v)
        print('Actual sectors read in all timed phases:',io);assert vm.sha(img)==before;vm.persist(log,'prefixblockbench')
    print('PREFIXBLOCKBENCH_SUITE=PASS: all synthetic images unchanged.')
if __name__=='__main__':main()
