#!/usr/bin/env python3
"""Native-created ordinary prefix/Unicode lookup correctness in guest only."""
import pathlib,tempfile,struct
import run as vm

def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True)
    if vm.TMP.is_symlink():raise RuntimeError('no symlink')
    vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='prefixedge-',dir=vm.TMP) as path:
        d=pathlib.Path(path);prep=d/'prep';prep.mkdir();src=prep/'volume.img';vm.format_image(src,32*1024**2)
        log=prep/'prep.log';vm.qemu(vm.initramfs('prefixedge-prep',prep),[src],log,writable=True)
        assert 'PREFIXEDGE_GUEST=PASS' in log.read_text()
        table=vm.run('ntfscat','-f','-i','10',src,capture_output=True).stdout
        assert struct.unpack_from('<H',table,0x250*2)[0]==0x2c6f,'fixture must have cross-length UpCase mapping'
        before=vm.sha(src);test=d/'test';test.mkdir();log=test/'edge.log';vm.qemu(vm.initramfs('prefixedge',test),[src],log,writable=False)
        assert 'PREFIXEDGE_GUEST=PASS' in log.read_text();assert vm.sha(src)==before;vm.persist(log,'prefixedge')
    print('PREFIXEDGE_SUITE=PASS: all synthetic readonly bytes unchanged.')
if __name__=='__main__':main()
