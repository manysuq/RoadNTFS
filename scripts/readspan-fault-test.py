#!/usr/bin/env python3
"""Real QEMU read-only clone fault inside one of several direct BIO subspans."""
import importlib.util, pathlib, tempfile, os, re
import run as vm
spec=importlib.util.spec_from_file_location('lr',pathlib.Path(__file__).with_name('large-runs-test.py'))
lr=importlib.util.module_from_spec(spec);spec.loader.exec_module(lr)
def main():
    if os.geteuid()==0:raise RuntimeError('Never host root')
    os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='readspan-fault-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,128*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('large-runs-prepare',d),[seed],log,writable=True);assert 'LARGE_RUN_PREP=PASS' in log.read_text()
        payload=bytes((i*37+(i>>9)+13)%251 for i in range(lr.SIZE));src=root/'payload';vm.exclusive(src,data=payload);vm.run('ntfscp','-f',seed,src,'/heavy.bin')
        image=root/'single.img';assert lr.build(seed,image,payload,'middle')==82
        runs=lr.runs_text(vm.run('ntfscluster','-F','/heavy.bin',image,capture_output=True,text=True).stdout,0x80)
        sector=lr.physical(runs,(1024+3)*4096)//512
        original=vm.sha(image)
        for once in (False,True):
            mode='readspan-once' if once else 'readspan-fault';d=root/mode;d.mkdir()
            vol=vm.clone(image,d/'volume.img');conf=d/'fault.conf';log=d/'guest.log'
            vm.exclusive(conf,data=f'[inject-error]\nevent = "read_aio"\nerrno = "5"\nonce = "{"on" if once else "off"}"\nimmediately = "on"\nsector = "{sector}"\n'.encode())
            vm.qemu(vm.initramfs(mode,d),[vol],log,writable=False,fault_config=conf)
            out=log.read_text()
            assert 'READSPAN_FAULT_GUEST=PASS' in out and 'I/O error' in out
            traces=re.findall(r"multi-folio submitted pos=(\d+) bytes=(\d+) spans=(\d+)",out)
            vm.persist(log,mode)
            assert any(int(pos)<=(1024+3)*4096<int(pos)+int(n) and int(spans)>1 for pos,n,spans in traces),traces
            assert vm.sha(vol)==original
            print(mode,'actual multi-BIO covering injected logical 3rd cluster confirmed, image SHA unchanged.')
        assert vm.sha(image)==original
    print('READSPAN_FAULT_SUITE=PASS')
if __name__=='__main__':main()
