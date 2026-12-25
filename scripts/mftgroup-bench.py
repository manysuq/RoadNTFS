#!/usr/bin/env python3
"""Same-QEMU triplets, exact prior build vs grouped vs stock, synthetic only."""
import argparse,pathlib,tempfile,statistics,re,shutil
import run as vm

def main():
    p=argparse.ArgumentParser();p.add_argument('--rounds',type=int,default=6);args=p.parse_args()
    if vm.os.geteuid()==0 or not 1<=args.rounds<=12:raise RuntimeError('No host root, bounded rounds')
    for d in (vm.IMAGES,vm.TMP):
        if d.is_symlink():raise RuntimeError('No symlink directories')
        d.mkdir(exist_ok=True)
    old=vm.regular(vm.TMP/'mftgroup-old.ko')
    vm.run('make','-j2')
    rows={}
    with tempfile.TemporaryDirectory(prefix='mftgroup-bench-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,128*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-deepgrow-mass-prep',d),[seed],log,writable=True);assert 'DEEPGROW_MASS_PREP=PASS' in log.read_text()
        original=vm.sha(seed)
        for rep in range(args.rounds):
            d=root/('round-%d'%rep);d.mkdir();images=[vm.clone(seed,d/(n+'.img')) for n in ('grouped','baseline','native')]
            log=d/'guest.log';vm.qemu(vm.initramfs('mftgroup-bench-'+str(rep%3),d,old_module=old),images,log,writable=True)
            out=log.read_text();assert 'MFTGROUP_BENCH=PASS' in out and all('VERIFY '+n+' PASS' in out for n in ('grouped','baseline','ntfs3')),log
            vm.persist(log,'mftgroup-bench-'+str(rep))
            hits=re.findall(r'^BENCH (grouped|baseline|ntfs3) (\w+) (\d+) (\d+)$',out,re.M)
            assert len(hits)==21,hits
            for driver,phase,n,ns in hits:
                ms=int(ns)/int(n)/1e6;rows.setdefault((driver,phase),[]).append(ms)
                print(f'round {rep} {driver} {phase} {ms:.6f} ms/op',flush=True)
            assert vm.sha(seed)==original
    for phase in sorted({p for d,p in rows}):
        g,b,n=(rows[k,phase] for k in ('grouped','baseline','ntfs3'))
        a,base,stock=map(statistics.median,(g,b,n))
        print(f'{phase:30} grouped {a:9.3f} [{min(g):.3f},{max(g):.3f}] baseline {base:9.3f} [{min(b):.3f},{max(b):.3f}] ntfs3 {stock:9.3f} [{min(n):.3f},{max(n):.3f}] grouped/baseline {a/base:.3f}x grouped/native {a/stock:.3f}x',flush=True)
    print('MFTGROUP_BENCH_SUITE=PASS; source hash unchanged; all native remounts exact.')
if __name__=='__main__':main()
