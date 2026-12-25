#!/usr/bin/env python3
"""Matched ordinary directory lookups: common prefix plus diverse/long controls."""
import collections,pathlib,tempfile,statistics,shutil
import run as vm
from readprofile import seed as original_seed

def seed():
    p=vm.IMAGES/'prefixbench.img';src=original_seed();before=vm.sha(src)
    if not p.exists():
        with tempfile.TemporaryDirectory(prefix='prepare-prefixmix-',dir=vm.TMP) as path:
            d=pathlib.Path(path);new=vm.clone(src,d/'volume.img');log=d/'prepare.log';vm.qemu(vm.initramfs('prepare-prefixmix',d),[new],log,writable=True)
            assert 'PREFIXMIX_PREP=PASS' in log.read_text();assert vm.sha(src)==before;vm.os.link(new,p);new.unlink();vm.persist(log,'prefixmix-prep')
    return vm.regular(p)

def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.TMP,vm.IMAGES):
        if p.is_symlink():raise RuntimeError('no symlink')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2');img=seed();before=vm.sha(img)
    with tempfile.TemporaryDirectory(prefix='prefixbench-',dir=vm.TMP) as path:
        d=pathlib.Path(path);shutil.copyfile(vm.regular(vm.TMP/'baseline-rust_ntfs.ko'),d/'baseline-rust_ntfs.ko');log=d/'bench.log'
        vm.qemu(vm.initramfs('prefixbench',d),[img],log,writable=False)
        output=log.read_text();assert 'PREFIXBENCH_GUEST=PASS' in output
        samples=collections.defaultdict(dict);sums=collections.defaultdict(set)
        for line in output.splitlines():
            if line.startswith('DIRBENCH '):
                t=dict(x.split('=',1) for x in line.split()[1:]);key=(t['workload'],t['cache'],t['driver']);rep=int(t['rep']);assert rep not in samples[key];samples[key][rep]=float(t['ms']);sums[t['workload']].add((t['units'],t['sum']))
        assert len(samples)==48 and all(set(t)==set(range(6)) for t in samples.values())
        assert len(sums)==8 and all(len(s)==1 for s in sums.values())
        for key,v in sorted(samples.items()):print(*key,statistics.median(v.values()),'samples',v)
        assert vm.sha(img)==before;vm.persist(log,'prefixbench')
    print('PREFIXBENCH_SUITE=PASS: all synthetic images unchanged.')
if __name__=='__main__':main()
