#!/usr/bin/env python3
"""Real nested mixed-size read tree, native-created private image. No host loads."""
import collections,pathlib,tempfile,statistics,sys,shutil
import run as vm

def seed():
    img=vm.IMAGES/'readmixed.img'
    if not img.exists():
        with tempfile.TemporaryDirectory(prefix='prepare-readmixed-',dir=vm.TMP) as path:
            d=pathlib.Path(path);new=d/'volume.img';vm.format_image(new,192*1024**2)
            log=d/'prepare.log';vm.qemu(vm.initramfs('readmixed-prep',d),[new],log,writable=True)
            assert 'READMIXED_GUEST=PASS' in log.read_text();vm.persist(log,'readmixed-prep')
            vm.os.link(new,img);new.unlink()
    return vm.regular(img)

def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.TMP,vm.IMAGES):
        if p.is_symlink():raise RuntimeError('no symlink')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2');img=seed();before=vm.sha(img)
    with tempfile.TemporaryDirectory(prefix='readmixedbench-',dir=vm.TMP) as path:
        d=pathlib.Path(path);log=d/'mixed.log'
        compare='--compare' in sys.argv
        if compare:shutil.copyfile(vm.regular(vm.TMP/'readmixed-baseline.ko'),d/'baseline-rust_ntfs.ko')
        vm.qemu(vm.initramfs('readmixed-compare' if compare else 'readmixed',d),[img],log,writable=False)
        output=log.read_text();assert 'READMIXED_GUEST=PASS' in output
        samples=collections.defaultdict(dict);sums=collections.defaultdict(set);verify=[]
        for line in output.splitlines():
            if line.startswith(('MIXEDBENCH ','MIXEDVERIFY ','MIXEDPROFILE ')):
                t=dict(x.split('=',1) for x in line.split()[1:]);key=(t['mode'],t['cache'],t['threads'],t['driver']);rep=int(t['rep'])
                if line.startswith('MIXEDBENCH '):
                    assert rep not in samples[key];samples[key][rep]=t;sums[t['mode'],rep].add((t['files'],t['bytes'],t['sum']))
                if line.startswith('MIXEDVERIFY '):verify.append((t['files'],t['bytes'],t['sum']))
                print(line)
        assert len(samples)==(36 if compare else 24) and all(set(t)==set(range(6 if compare else 4)) for t in samples.values())
        assert len(sums)==(18 if compare else 12) and all(len(s)==1 for s in sums.values())
        assert len(verify)==(3 if compare else 2) and len(set(verify))==1 and verify[0] in sums['1',0]
        for key,v in sorted(samples.items()):
            print('MEDIAN',*key,*[f'{k}={statistics.median(float(t[k]) for t in v.values()):.3f}' for k in ('ms','sectors','list_ms','stat_ms','open_ms','read_ms','user_ms','kernel_ms')])
        assert vm.sha(img)==before;vm.persist(log,'readmixedbench')
    print('READMIXED_SUITE=PASS: all synthetic images unchanged.')
if __name__=='__main__':main()
