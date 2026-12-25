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
    with tempfile.TemporaryDirectory(prefix="deferredbench-",dir=vm.TMP) as path:
        root=pathlib.Path(path);source=root/"source.img"
        vm.format_image(source,32*1024**2)
        data=bytes((i*37+(i>>9)+13)%251 for i in range(2*1024**2))
        vm.exclusive(root/"payload",data=data);vm.exclusive(root/"zeros",data=b"\0"*jt.JLEN)
        vm.run("ntfscp","-f",source,root/"payload","/bench.bin")
        vm.run("ntfscp","-f",source,root/"zeros","/"+jt.JNAME)
        runs=jt.mapping(source,jt.JNAME)
        assert len(runs)==1 and runs[0][0]==0 and runs[0][2]==jt.JLEN
        jbase=runs[0][1];druns=jt.mapping(source,"bench.bin")
        expected=jt.normalized(source,jbase);payload=bytearray(data)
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
        vm.qemu(vm.initramfs("deferredbench",root),[sync,deferred,native],log,writable=True)
        assert "DBENCH_GUEST=PASS" in log.read_text()
        generations=[]
        for img in (sync,deferred):
            st=jt.latest(img,jbase);assert st[1]==0
            generations.append(st[0])
            assert jt.normalized(img,jbase)==expected
        assert generations[1]<generations[0],generations
        print("Independent durable custom transaction counts (sync, deferred):",[(g-2)//2 for g in generations])
        for img in (sync,deferred,native):
            assert vm.run("ntfscat",img,"/bench.bin",capture_output=True).stdout==payload
        assert vm.sha(source)==before
        vm.persist(log,"deferredbench")
    print("DBENCH_SUITE=PASS: all exact data, fewer journal transactions, untouched original seed.")
if __name__=="__main__":main()
