#!/usr/bin/env python3
"""Private native-created 64MiB fixture with 6000 ordinary resident files.
Profile the actual read-only VFS path in the isolated guest, no host profiling.
"""
import pathlib,tempfile
import run as vm

def seed():
    p=vm.IMAGES/'readprofile.img'
    if not p.exists():
        with tempfile.TemporaryDirectory(prefix='prepare-readprofile-',dir=vm.TMP) as path:
            d=pathlib.Path(path);new=d/'volume.img';vm.format_image(new,64*1024**2)
            log=d/'prepare.log';vm.qemu(vm.initramfs('prepare-dirperf',d),[new],log,writable=True)
            assert 'DIRPERF_PREP=PASS' in log.read_text()
            vm.os.link(new,p);new.unlink();vm.persist(log,'readprofile-prep')
    return vm.regular(p)

def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.TMP,vm.IMAGES):
        if p.is_symlink():raise RuntimeError('no symlink')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2')
    img=seed();before=vm.sha(img)
    with tempfile.TemporaryDirectory(prefix='readprofile-',dir=vm.TMP) as path:
        d=pathlib.Path(path);log=d/'profile.log';vm.qemu(vm.initramfs('readprofile',d),[img],log,writable=False)
        assert 'READPROFILE_GUEST=PASS' in log.read_text();assert vm.sha(img)==before
        vm.persist(log,'readprofile')
    print('READPROFILE_SUITE=PASS: all synthetic images unchanged.')
if __name__=='__main__':main()
