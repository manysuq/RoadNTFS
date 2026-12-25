#!/usr/bin/env python3
"""Final actual concurrent ordinary reads vs stock ntfs3 in private guest."""
import collections,pathlib,tempfile,statistics
import run as vm

def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.TMP,vm.IMAGES):
        if p.is_symlink():raise RuntimeError('no symlink')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2');vm.complex_images();img=vm.regular(vm.IMAGES/'complex.img');before=vm.sha(img)
    with tempfile.TemporaryDirectory(prefix='readparallelbench-',dir=vm.TMP) as path:
        d=pathlib.Path(path);log=d/'bench.log';vm.qemu(vm.initramfs('readparallelbench',d),[img],log,writable=False)
        output=log.read_text();assert 'READPARALLEL_GUEST=PASS' in output;samples=collections.defaultdict(dict);sums=collections.defaultdict(set);ios=collections.defaultdict(dict)
        for line in output.splitlines():
            if line.startswith('PARBENCH '):
                t=dict(x.split('=',1) for x in line.split()[1:]);key=(t['workload'],t['cache'],int(t['threads']),t['driver']);rep=int(t['rep']);assert rep not in samples[key];samples[key][rep]=float(t['ms']);ios[key][rep]=int(t['sectors']);sums[t['workload'],rep].add((t['bytes'],t['sum']))
        assert len(samples)==24 and all(set(t)==set(range(4)) for t in samples.values());assert len(sums)==8 and all(len(s)==1 for s in sums.values())
        for key,v in sorted(samples.items()):print(*key,statistics.median(v.values()),'samples',v,'read sectors',ios[key])
        assert vm.sha(img)==before;vm.persist(log,'readparallelbench')
    print('READPARALLEL_SUITE=PASS: all synthetic images unchanged.')
if __name__=='__main__':main()
