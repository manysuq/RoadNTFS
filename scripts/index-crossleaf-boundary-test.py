#!/usr/bin/env python3
"""Actual boundary refusals: last source key and full destination."""
import pathlib,tempfile,importlib.util
import run as vm
s=importlib.util.spec_from_file_location('ic',pathlib.Path(__file__).with_name('index-create-test.py'))
ic=importlib.util.module_from_spec(s);s.loader.exec_module(ic);B=4096
def guest(variant,disk):
    d=disk.parent;log=d/(variant+'.log')
    vm.qemu(vm.initramfs('index-crossleaf-'+variant,d),[disk],log,writable=True);assert 'INDEX_CROSSLEAF_GUEST=PASS' in log.read_text()
    vm.persist(log,'index-crossleaf-'+variant)
def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    with tempfile.TemporaryDirectory(prefix='crossleaf-boundary-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-split-prep',d),[seed],log,writable=True);assert 'SPLIT_PREP=PASS' in log.read_text()
        original=vm.sha(seed);ic.DIR='sandbox'
        for variant in ('last','full'):
            d,base=ic.jt.new_guest_dir(root,variant+'-prep',seed);guest(variant+'-prep',base)
            p,_,_,_,src,*_=ic.route(base,'item-00.txt',require_room=False);q,_,_,_,dst,*_=ic.route(base,'item-99.txt',require_room=False);assert p==q and src!=dst
            raw=base.read_bytes();sl=ic.node_entries(ic.decode(raw[src:src+B],b'INDX'),24);dl=ic.node_entries(ic.decode(raw[dst:dst+B],b'INDX'),24)
            if variant=='last':assert len(sl[4])==2
            else:assert dl[1]+104>dl[2]
            d,disk=ic.jt.new_guest_dir(root,variant+'-refuse',base);before=vm.sha(disk);guest(variant+'-refuse',disk);assert vm.sha(disk)==before
            print('Actual crossleaf '+variant+' boundary refused, independent exact raw image and journal unchanged.')
        assert vm.sha(seed)==original
    print('INDEX_CROSSLEAF_BOUNDARY=PASS')
if __name__=='__main__':main()
