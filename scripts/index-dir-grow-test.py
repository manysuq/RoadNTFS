#!/usr/bin/env python3
"""Actual mkdir-triggered promotion/split and native empty-dir tree read."""
import tempfile,pathlib,struct,importlib.util
import run as vm
s=importlib.util.spec_from_file_location('ic',pathlib.Path(__file__).with_name('index-create-test.py'))
ic=importlib.util.module_from_spec(s);s.loader.exec_module(ic)
def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    with tempfile.TemporaryDirectory(prefix='index-dir-grow-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-split-prep',d),[seed],log,writable=True);assert 'SPLIT_PREP=PASS' in log.read_text()
        original=vm.sha(seed);d,disk=ic.jt.new_guest_dir(root,'grow',seed);log=d/'grow.log'
        vm.qemu(vm.initramfs('index-dir-grow',d),[disk],log,writable=True);assert 'INDEX_DIR_GUEST=PASS' in log.read_text()
        vm.persist(log,'index-dir-grow');ic.DIR='sandbox';runs=ic.mapped_runs(disk);assert len(runs)==2
        n=ic.rt.inode(disk,'sandbox');loc,rs=ic.rt.record_loc(disk,n);r=ic.decode(disk.read_bytes()[loc:loc+rs],b'FILE')
        rt=next(ic.value(r,a) for t,a,l in ic.attrs(r) if t==0x90);assert ic.node_entries(rt,16)[3] and len(ic.node_entries(rt,16)[4])==2
        assert vm.sha(seed)==original
        print('INDEX_DIR_GROW=PASS: mkdir-triggered promotion + split, 38 surviving directories native, source unchanged.')
if __name__=='__main__':main()
