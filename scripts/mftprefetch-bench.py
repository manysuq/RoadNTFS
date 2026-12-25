#!/usr/bin/env python3
"""Matched ordinary sequential/random MFT access with actual guest read sectors."""
import collections,pathlib,tempfile,statistics,shutil,importlib.util
import run as vm
spec=importlib.util.spec_from_file_location('prefix_seed',pathlib.Path(__file__).with_name('prefix-bench.py'));mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)

def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT);vm.run('make','-j2');img=mod.seed();before=vm.sha(img)
    with tempfile.TemporaryDirectory(prefix='mftprefetchbench-',dir=vm.TMP) as path:
        d=pathlib.Path(path);shutil.copyfile(vm.regular(vm.TMP/'baseline-rust_ntfs.ko'),d/'baseline-rust_ntfs.ko');log=d/'bench.log';vm.qemu(vm.initramfs('mftprefetchbench',d),[img],log,writable=False)
        output=log.read_text();assert 'MFTPREFETCH_GUEST=PASS' in output;samples=collections.defaultdict(dict);sums=collections.defaultdict(set);ios=collections.defaultdict(dict)
        for line in output.splitlines():
            if line.startswith('MFTBENCH '):
                t=dict(x.split('=',1) for x in line.split()[1:]);key=(t['workload'],t['cache'],t['driver']);rep=int(t['rep']);assert rep not in samples[key];samples[key][rep]=float(t['ms']);ios[key][rep]=int(t['sectors']);sums[t['workload']].add((t['units'],t['sum']))
        assert len(samples)==48 and all(set(t)==set(range(6)) for t in samples.values());assert len(sums)==8 and all(len(s)==1 for s in sums.values())
        for key,v in sorted(samples.items()):print(*key,statistics.median(v.values()),'samples',v,'read sectors',ios[key])
        assert vm.sha(img)==before;vm.persist(log,'mftprefetchbench')
    print('MFTPREFETCH_SUITE=PASS: all synthetic images unchanged.')
if __name__=='__main__':main()
