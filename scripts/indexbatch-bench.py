#!/usr/bin/env python3
"""Matched strict index creates before/after payload batching and stock NTFS3."""
import argparse,pathlib,tempfile,statistics,re
import run as vm

def main():
    p=argparse.ArgumentParser();p.add_argument('--rounds',type=int,default=9);args=p.parse_args()
    if vm.os.geteuid()==0 or not 1<=args.rounds<=12:raise RuntimeError('No host root, bounded rounds')
    for d in (vm.IMAGES,vm.TMP):
        if d.is_symlink():raise RuntimeError('No symlink directories')
        d.mkdir(exist_ok=True)
    old=vm.regular(vm.TMP/'indexbatch-old.ko');vm.run('make','-j2');rows={}
    with tempfile.TemporaryDirectory(prefix='indexbatch-bench-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,128*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-deepgrow-mass-prep',d),[seed],log,writable=True);assert 'DEEPGROW_MASS_PREP=PASS' in log.read_text()
        original=vm.sha(seed)
        for rep in range(args.rounds):
            d=root/('round-%d'%rep);d.mkdir();images=[vm.clone(seed,d/(n+'.img')) for n in ('batched','baseline','native')]
            log=d/'guest.log';vm.qemu(vm.initramfs('indexbatch-bench-'+str(rep%3),d,old_module=old),images,log,writable=True)
            out=log.read_text();assert 'INDEXBATCH_BENCH=PASS' in out and all('VERIFY '+n+' PASS' in out for n in ('batched','baseline','ntfs3'))
            vm.persist(log,'indexbatch-bench-'+str(rep))
            hits=re.findall(r'^BENCH (batched|baseline|ntfs3) (\w+) (\d+) (\d+)$',out,re.M);assert len(hits)==24,hits
            for driver,phase,n,ns in hits:
                ms=int(ns)/int(n)/1e6;rows.setdefault((driver,phase),[]).append(ms);print(f'round {rep} {driver} {phase} {ms:.6f} ms/op',flush=True)
            assert vm.sha(seed)==original
    for phase in sorted({p for d,p in rows}):
        a,b,n=(rows[d,phase] for d in ('batched','baseline','ntfs3'));med_a,med_b,med_n=map(statistics.median,(a,b,n))
        paired=statistics.geometric_mean([x/y for x,y in zip(a,b)]);wins=sum(x<y for x,y in zip(a,b))
        print(f'{phase:24} batched {med_a:.3f} [{min(a):.3f},{max(a):.3f}] baseline {med_b:.3f} [{min(b):.3f},{max(b):.3f}] ntfs3 {med_n:.3f} [{min(n):.3f},{max(n):.3f}] batched/base {med_a/med_b:.3f}x paired-geomean {paired:.3f}x wins {wins}/{len(a)} batched/native {med_a/med_n:.3f}x',flush=True)
    print('INDEXBATCH_BENCH_SUITE=PASS; source hash unchanged; all native remounts exact.')
if __name__=='__main__':main()
