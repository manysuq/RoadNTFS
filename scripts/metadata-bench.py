#!/usr/bin/env python3
"""Real metadata transactions and native durable-operation latency, private VM."""
import os,pathlib,tempfile
import run as vm
import importlib.util
def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+".py"))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod
jt=load("journal-test")
def expected(i):
    data=bytearray(96)
    for j in range(16,48):data[j]=(i*19+(j-16)*7+13)%251
    for j in range(24,48):data[j]=(i*11+7*23+(j-24)*5+31)%251
    return bytes(data)
def main():
    if os.geteuid()==0:raise RuntimeError("no root")
    os.chdir(vm.ROOT)
    for p in (vm.TMP,vm.IMAGES):
        if p.is_symlink():raise RuntimeError("no symlink")
        p.mkdir(exist_ok=True)
    vm.run("make","-j2")
    vm.complex_images()
    original=vm.IMAGES/"complex.img";before=vm.sha(original)
    with tempfile.TemporaryDirectory(prefix="metabench-",dir=vm.TMP) as path:
        root=pathlib.Path(path)
        prep=root/"prep";prep.mkdir()
        source=vm.clone(original,prep/"source.img")
        log=prep/"prep.log"
        vm.qemu(vm.initramfs("metaprep",prep),[source],log,writable=True)
        assert "META_PREP=PASS" in log.read_text()
        runs=jt.mapping(source,jt.JNAME)
        assert len(runs)==1 and runs[0][0]==0 and runs[0][2]==jt.JLEN
        jbase=runs[0][1]
        seedsha=vm.sha(source)
        rust=vm.clone(source,root/"rust.img")
        native=vm.clone(source,root/"native.img")
        log=root/"bench.log"
        vm.qemu(vm.initramfs("metabench",root),[rust,native],log,writable=True)
        assert "MBENCH_GUEST=PASS" in log.read_text()
        assert jt.latest(rust,jbase)[1]==0
        for img in (rust,native):
            for i in range(18):
                nameedit=os.environ.get("RNTFS_META_NAMEEDIT")=="1"
                p=f"/meta-{i:02d}/"+("renamed.bin" if nameedit else "file.bin")
                if nameedit:
                    original_name=f"/meta-{i:02d}/file.bin"
                    assert vm.sp.run(["ntfscat",str(img),original_name],capture_output=True).returncode!=0
                    if i%6>=3:
                        assert vm.sp.run(["ntfscat",str(img),p],capture_output=True).returncode!=0
                        continue
                assert vm.run("ntfscat",img,p,capture_output=True).stdout==expected(i),p
        assert vm.sha(source)==seedsha
        vm.persist(log,"metabench")
    assert vm.sha(original)==before
    print("MBENCH_SUITE=PASS: independent native reopen/ntfscat for every created file, untouched original seed.")
if __name__=="__main__":main()
