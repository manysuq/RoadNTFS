#!/usr/bin/env python3
"""Actual guest error on required $UpCase sectors, only synthetic readonly fixture."""
import pathlib,tempfile,re,importlib.util
import run as vm
spec=importlib.util.spec_from_file_location('prefix_seed',pathlib.Path(__file__).with_name('prefix-bench.py'));mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)

def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT);vm.run('make','-j2');img=mod.seed();before=vm.sha(img)
    text=vm.run('ntfscluster','-I','10',img,capture_output=True,text=True).stdout;runs=[tuple(map(int,m)) for m in re.findall(r'^\s*(\d+)\s+(\d+)\s+(\d+)\s*$',text,re.M)];assert runs==[(0,runs[0][1],32)]
    with tempfile.TemporaryDirectory(prefix='mountreadfault-',dir=vm.TMP) as path:
        root=pathlib.Path(path)
        for off in (0,15,31):
            for once in (True,False):
                d=root/f'{off}-{once}';d.mkdir();conf=d/'fault.conf';sector=(runs[0][1]+off)*8
                vm.exclusive(conf,data=f'[inject-error]\nevent = "read_aio"\nerrno = "5"\nonce = "{"on" if once else "off"}"\nimmediately = "on"\nsector = "{sector}"\n'.encode());log=d/'fault.log'
                vm.qemu(vm.initramfs('mountreadfault',d),[img],log,writable=False,fault_config=conf)
                t=log.read_text();assert 'MOUNTREAD_FAULT_GUEST=PASS' in t and 'I/O error' in t;assert vm.sha(img)==before;vm.persist(log,f'mountreadfault-{off}-{once}')
                print(f'MOUNTREAD_FAULT offset={off} once={once}: actual required table EIO mount refused, original SHA identical',flush=True)
    print('MOUNTREAD_FAULT_SUITE=PASS')
if __name__=='__main__':main()
