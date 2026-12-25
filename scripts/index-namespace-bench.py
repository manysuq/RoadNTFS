#!/usr/bin/env python3
"""Matched explicit fsync+syncfs namespace operations on disposable images."""
import pathlib,tempfile,statistics,re,importlib.util,sys
import run as vm
s=importlib.util.spec_from_file_location('jt',pathlib.Path(__file__).with_name('journal-test.py'))
jt=importlib.util.module_from_spec(s);s.loader.exec_module(jt)
def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2')
    rows={}
    with tempfile.TemporaryDirectory(prefix='index-nsbench-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,128*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-deepgrow-mass-prep',d),[seed],log,writable=True);assert 'DEEPGROW_MASS_PREP=PASS' in log.read_text()
        original=vm.sha(seed)
        for rep in range(5):
            d=root/('round-%d'%rep);d.mkdir();rust=vm.clone(seed,d/'rust.img');native=vm.clone(seed,d/'native.img')
            variant='index-namespace-bench-native-first' if rep%2 else 'index-namespace-bench-rust-first'
            log=d/'guest.log';vm.qemu(vm.initramfs(variant,d),[rust,native],log,writable=True)
            out=log.read_text();assert 'INDEX_NS_BENCH=PASS' in out and 'VERIFY rust PASS' in out and 'VERIFY ntfs3 PASS' in out,log
            vm.persist(log,'index-namespace-bench-'+str(rep))
            hits=re.findall(r'^BENCH (rust|ntfs3) (\w+) (\d+) (\d+)$',out,re.M)
            assert len(hits)==14
            for driver,phase,n,ns in hits:
                ms=int(ns)/int(n)/1e6;rows.setdefault((driver,phase),[]).append(ms)
                print(f'round {rep} {driver} {phase} {ms:.6f} ms/op')
            assert vm.sha(seed)==original
    print('MATCHED INDEX NAMESPACE BENCH, 5 paired rounds, median/min/max ms per explicit operation')
    for phase in sorted({p for d,p in rows}):
        ru=rows['rust',phase];nt=rows['ntfs3',phase];a=statistics.median(ru);b=statistics.median(nt)
        print(f'{phase:30} Rust {a:9.3f} [{min(ru):.3f},{max(ru):.3f}] ntfs3 {b:9.3f} [{min(nt):.3f},{max(nt):.3f}] Rust/native time {a/b:.3f}x')
    print('INDEX_NS_BENCH_SUITE=PASS; source hash unchanged; both native remounts exact in every round.')
if __name__=='__main__':main()
