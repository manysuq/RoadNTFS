#!/usr/bin/env python3
"""Compare software-table and kernel CRC32C variants and native durable writes in one VM."""
import os,pathlib,tempfile
import run as vm
from importlib.machinery import SourceFileLoader
jt=SourceFileLoader("journal_test",str(vm.ROOT/"scripts/journal-test.py")).load_module()
def main():
    if os.geteuid()==0:raise RuntimeError("no root")
    os.chdir(vm.ROOT)
    vm.TMP.mkdir(exist_ok=True)
    if vm.TMP.is_symlink():raise RuntimeError("no symlink")
    vm.run("make","-j2")
    with tempfile.TemporaryDirectory(prefix="journalbench-",dir=vm.TMP) as path:
        root=pathlib.Path(path)
        source=root/"source.img"
        vm.format_image(source,32*1024**2)
        data=bytes((i*37+(i>>9)+13)%251 for i in range(4*1024**2))
        vm.exclusive(root/"payload",data=data)
        vm.exclusive(root/"zeros",data=b"\0"*jt.JLEN)
        vm.run("ntfscp","-f",source,root/"payload","/bench.bin")
        vm.run("ntfscp","-f",source,root/"zeros","/"+jt.JNAME)
        runs=jt.mapping(source,jt.JNAME)
        assert len(runs)==1 and runs[0][0]==0 and runs[0][2]==jt.JLEN
        jbase=runs[0][1]
        druns=jt.mapping(source,"bench.bin")
        expected=jt.normalized(source,jbase)
        payload=bytearray(data)
        for rep in range(6):
            for mode,(length,count) in enumerate(((131072,32),(16384,64),(4096,128),(257,128))):
                for i in range(count):
                    off=i*length if mode<2 else ((i*37+rep*19)%1024)*4096+(123 if mode==3 else 0)
                    payload[off:off+length]=bytes((j*7+i*19+mode*23+rep*11)%251 for j in range(length))
        jt.payload_at(expected,druns,0,payload)
        before=vm.sha(source)
        table=vm.clone(source,root/"table.img")
        kernel=vm.clone(source,root/"kernel.img")
        native=vm.clone(source,root/"native.img")
        baseline=vm.regular(vm.TMP/"baseline-rust_ntfs.ko")
        import shutil
        shutil.copyfile(baseline,root/"baseline-rust_ntfs.ko")
        log=root/"bench.log"
        vm.qemu(vm.initramfs("crcbench",root),[table,kernel,native],log,writable=True)
        assert "CRCBENCH_GUEST=PASS" in log.read_text()
        for img in (table,kernel):
            assert jt.latest(img,jbase)[1]==0
            assert jt.normalized(img,jbase)==expected
        for img in (table,kernel,native):
            assert vm.run("ntfscat",img,"/bench.bin",capture_output=True).stdout==payload
        assert vm.sha(source)==before
        vm.persist(log,"crcbench")
        print("CRCBENCH_SUITE=PASS: exact independently calculated bytes on all 3 drivers; both Rust raw images unchanged outside data/journal.")
if __name__=="__main__":main()
