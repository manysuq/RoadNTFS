#!/usr/bin/env python3
"""Actual 500-file depth2 growth and all index bitmap bits/raw routing."""
import pathlib,tempfile,importlib.util
import run as vm
s=importlib.util.spec_from_file_location('dg',pathlib.Path(__file__).with_name('index-deepgrow-test.py'))
dg=importlib.util.module_from_spec(s);s.loader.exec_module(dg)
def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    with tempfile.TemporaryDirectory(prefix='deepgrow-mass-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,128*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-deepgrow-mass-prep',d),[seed],log,writable=True);assert 'DEEPGROW_MASS_PREP=PASS' in log.read_text()
        original=vm.sha(seed);d,disk=dg.jt.new_guest_dir(root,'mass',seed);dg.guest('mass',disk)
        keys,nodes,depth=dg.all_tree(disk);assert len(keys)==500 and len(nodes)>=25 and depth=={2}
        assert vm.sha(seed)==original
        print('INDEX_DEEPGROW_MASS=PASS: 500 files, allocated nodes',len(nodes),'all bitmap/reachability, native reopen and raw source hash exact.')
        d,full=dg.jt.new_guest_dir(root,'limit-prep',seed);dg.guest('limit-prep',full)
        keys,nodes,depth=dg.all_tree(full);assert len(keys)==575 and len(nodes)==32 and depth=={2}
        d,disk=dg.jt.new_guest_dir(root,'limit-refuse',full);before=vm.sha(disk);dg.guest('limit-refuse',disk);assert vm.sha(disk)==before
        assert vm.sha(seed)==original
        print('INDEX_DEEPGROW_LIMIT=PASS: 575 files, 32 nodes, next create refused unchanged and native remount exact.')

if __name__=='__main__':main()
