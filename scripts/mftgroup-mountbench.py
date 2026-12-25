#!/usr/bin/env python3
"""Clean journal mount ownership cost: matched immutable clones, warm/cold cache."""
import pathlib,tempfile,statistics,re
import run as vm

def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    for d in (vm.IMAGES,vm.TMP):
        if d.is_symlink():raise RuntimeError('No symlink directories')
        d.mkdir(exist_ok=True)
    old=vm.regular(vm.TMP/'mftgroup-old.ko');vm.run('make','-j2');rows={}
    with tempfile.TemporaryDirectory(prefix='mftgroup-mountbench-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,128*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-deepgrow-mass-prep',d),[seed],log,writable=True);assert 'DEEPGROW_MASS_PREP=PASS' in log.read_text()
        d=root/'init';d.mkdir();clean=vm.clone(seed,d/'volume.img');log=d/'init.log';vm.qemu(vm.initramfs('mftgroup-mount-init',d),[clean],log,writable=True);assert 'MFTGROUP_MOUNT_GUEST=PASS' in log.read_text()
        h=vm.sha(clean)
        for rep in range(3):
            d=root/('round-%d'%rep);d.mkdir();imgs=[vm.clone(clean,d/(n+'.img')) for n in ('grouped','baseline')]
            log=d/'guest.log';vm.qemu(vm.initramfs('mftgroup-mountbench',d,old_module=old),imgs,log,writable=True)
            out=log.read_text();assert 'MFTGROUP_MOUNT_GUEST=PASS' in out
            vm.persist(log,'mftgroup-mountbench-'+str(rep))
            hits=re.findall(r'^MOUNT (grouped|baseline) (cold|repeat) (\d+) (\d+)$',out,re.M);assert len(hits)==48
            for driver,mode,n,ns in hits:
                ms=int(ns)/1e6;rows.setdefault((driver,mode),[]).append(ms);print(f'round {rep} {driver} {mode} #{n} {ms:.6f} ms',flush=True)
            assert vm.sha(clean)==h and all(vm.sha(img)==h for img in imgs),'Clean mount or native RO altered image'
    for mode in ('repeat','cold'):
        a,b=rows['grouped',mode],rows['baseline',mode];med_a,med_b=statistics.median(a),statistics.median(b)
        print(f'{mode} 36 matched mounts each: grouped {med_a:.3f} [{min(a):.3f},{max(a):.3f}] baseline {med_b:.3f} [{min(b):.3f},{max(b):.3f}], grouped/baseline {med_a/med_b:.3f}x')
    print('MFTGROUP_MOUNTBENCH_SUITE=PASS; exact source and both clone hashes after every round.')
if __name__=='__main__':main()
