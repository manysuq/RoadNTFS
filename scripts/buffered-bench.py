#!/usr/bin/env python3
"""Compare buffered pwrite + final fsync of sync/deferred custom and native."""
import os,pathlib,tempfile,importlib.util
import run as vm
def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+".py"))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod
jt=load("journal-test")
def main():
    if os.geteuid()==0:raise RuntimeError("no root")
    os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True)
    if vm.TMP.is_symlink():raise RuntimeError("no symlink")
    vm.run("make","-j2")
    with tempfile.TemporaryDirectory(prefix="bufferedbench-",dir=vm.TMP) as path:
        root=pathlib.Path(path);source=root/"source.img"
        vm.format_image(source,32*1024**2)
        data=bytes((i*37+(i>>9)+13)%251 for i in range(2*1024**2))
        vm.exclusive(root/"payload",data=data)
        vm.run("ntfscp","-f",source,root/"payload","/bench.bin")
        druns=jt.mapping(source,"bench.bin")
        expected=bytearray(source.read_bytes());payload=bytearray(data)
        for rep in range(3):
            for mode,count in enumerate((256,256,128,128,64)):
                length=257 if mode==3 else 4096
                for i in range(count):
                    if mode==0:off=i*4096
                    elif mode==1:off=((i//32)*32+(i*13)%32)*4096+1024*1024
                    elif mode==2:off=((i*37+rep*19)%512)*4096
                    elif mode==3:off=i*512+123
                    else:off=((i*7+rep*13)%512)*4096
                    payload[off:off+length]=bytes((j*7+i*19+mode*23+rep*11)%251 for j in range(length))
        jt.payload_at(expected,druns,0,payload)
        before=vm.sha(source)
        sync=vm.clone(source,root/"sync.img");deferred=vm.clone(source,root/"deferred.img");native=vm.clone(source,root/"native.img")
        log=root/"bench.log"
        vm.qemu(vm.initramfs("bufferedbench",root),[sync,deferred,native],log,writable=True)
        assert "BBENCH_GUEST=PASS" in log.read_text()
        for img in (sync,deferred):
            assert img.read_bytes()==expected
        for img in (sync,deferred,native):
            assert vm.run("ntfscat",img,"/bench.bin",capture_output=True).stdout==payload
        assert vm.sha(source)==before
        vm.persist(log,"bufferedbench")
    print("BBENCH_SUITE=PASS: all exact data and raw custom volumes, untouched original seed.")
if __name__=="__main__":main()
