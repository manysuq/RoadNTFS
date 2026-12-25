#!/usr/bin/env python3
"""Matched ordinary RO workloads, table baseline/compact/native stock.
One immutable same-device synthetic image; six balanced module rotations.
"""
import collections,pathlib,tempfile,statistics,shutil
import run as vm
from readprofile import seed

def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.TMP,vm.IMAGES):
        if p.is_symlink():raise RuntimeError('no symlink')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2');img=seed();before=vm.sha(img)
    with tempfile.TemporaryDirectory(prefix='readcompactbench-',dir=vm.TMP) as path:
        d=pathlib.Path(path);shutil.copyfile(vm.regular(vm.TMP/'baseline-rust_ntfs.ko'),d/'baseline-rust_ntfs.ko');log=d/'bench.log'
        vm.qemu(vm.initramfs('readcompactbench',d),[img],log,writable=False)
        output=log.read_text();assert 'READCOMPACTBENCH_GUEST=PASS' in output
        samples=collections.defaultdict(dict);sums=collections.defaultdict(set)
        for line in output.splitlines():
            if line.startswith('DIRBENCH '):
                t=dict(x.split('=',1) for x in line.split()[1:]);key=(t['workload'],t['cache'],t['driver']);rep=int(t['rep']);assert rep not in samples[key];samples[key][rep]=float(t['ms']);sums[t['workload']].add((t['units'],t['sum']))
        assert len(samples)==24 and all(set(t)==set(range(6)) for t in samples.values())
        assert len(sums)==4 and all(len(s)==1 for s in sums.values())
        for key,v in sorted(samples.items()):print(*key,statistics.median(v.values()),'samples',v)
        assert vm.sha(img)==before;vm.persist(log,'readcompactbench')
    print('READCOMPACTBENCH_SUITE=PASS: all synthetic images unchanged.')
if __name__=='__main__':main()
