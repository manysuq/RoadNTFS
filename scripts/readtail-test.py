#!/usr/bin/env python3
"""Known synthetic nonzero allocation slack, actual mapped EOF zeros, QEMU EIO."""
import argparse,importlib.util,pathlib,tempfile,os
import run as vm
spec=importlib.util.spec_from_file_location('lr',pathlib.Path(__file__).with_name('large-runs-test.py'))
lr=importlib.util.module_from_spec(spec);spec.loader.exec_module(lr)
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--sector",type=int,choices=(512,4096),default=512);logical=ap.parse_args().sector
    if os.geteuid()==0:raise RuntimeError('No host root')
    os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='readtail-',dir=vm.TMP) as path:
        root=pathlib.Path(path);image=root/'new.img';vm.exclusive(image,size=32*1024**2)
        vm.run('mkntfs','-F','-Q','-s',str(logical),'-c','4096',image)
        payload=bytes((off*37+off//512*11)%251 for off in range(5123));src=root/'payload';vm.exclusive(src,data=payload)
        vm.run('ntfscp','-f',image,src,'/tail.bin')
        runs=lr.runs_text(vm.run('ntfscluster','-F','/tail.bin',image,capture_output=True,text=True).stdout,0x80)
        # Fill ONLY this new file's allocated EOF slack with a known test
        # marker. The existing allocation and user-visible bytes do not change.
        tail=lr.physical(runs,5123,8192-5123);sector=lr.physical(runs,4096,1536)//512
        assert tail>0 and tail+8192-5123<=image.stat().st_size
        with vm.regular(image).open('r+b') as f:
            f.seek(tail);f.write(b'\x9b'*(8192-5123))
        assert vm.run('ntfscat',image,'/tail.bin',capture_output=True).stdout==payload
        original=vm.sha(image)
        for mode in ('readtail-native','readtail','readtail-once','readtail-perm'):
            d=root/mode;d.mkdir();log=d/'guest.log';conf=None
            if mode.endswith(('once','perm')):
                conf=d/'fault.conf'
                vm.exclusive(conf,data=f'[inject-error]\nevent = "read_aio"\nerrno = "5"\nonce = "{"on" if mode.endswith("once") else "off"}"\nimmediately = "on"\nsector = "{sector}"\n'.encode())
            vm.qemu(vm.initramfs(mode,d),[image],log,writable=False,fault_config=conf,logical_sector=logical)
            out=log.read_text();vm.persist(log,mode)
            assert 'READTAIL_GUEST=PASS' in out
            if conf:assert 'I/O error' in out
            assert vm.sha(image)==original
            print(mode,'verified native/EOF/EIO, same whole-image SHA256',original)
    print('READTAIL_SUITE=PASS')
if __name__=='__main__':main()
