#!/usr/bin/env python3
"""Fair same-QEMU durable write benchmark; unsorted vs sorted at 32/64/128 and stock ntfs3."""
import os,pathlib,tempfile,importlib.util,re
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+".py");sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
jt=load("journal-test");B=4096;LEN=1024*B
def offset(m,i,rep):
    if m in (0,5):return i*B
    if m==1:return ((i//32)*32+(i*13)%32)*B+1024*1024
    if m==2:return ((i*37+rep*19)%512)*B
    if m in (3,7):return i*512+123
    if m==4:return ((i*7+rep*13)%512)*B
    if m==6:return ((i*37+rep*19)%1024)*B
    if m==8:return (((i*13+rep*19)%64)*7)*B
    raise AssertionError(m)
def main():
    if os.geteuid()==0:raise RuntimeError("no root")
    os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True)
    if vm.TMP.is_symlink():raise RuntimeError("no symlink")
    vm.run("make","-j2")
    # The separate stable checkout is a known local experimental build,
    # not a system module. Verify source identity and fresh object mtime.
    stable=vm.ROOT.parent/"rust-ntfs-kernel-scatterwide"
    vm.run("git","-C",stable,"merge-base","--is-ancestor","e6198ff","HEAD")
    vm.run("git","-C",stable,"diff","--quiet","e6198ff","--","vfs.c","parser.rs","journal.rs","Makefile")
    ko=vm.regular(stable/"rust_ntfs.ko")
    assert ko.stat().st_mtime_ns>=max((stable/n).stat().st_mtime_ns for n in ("vfs.c","parser.rs","journal.rs","Makefile"))
    print("Exact unsorted baseline source e6198ff module SHA256:",vm.sha(ko))
    with tempfile.TemporaryDirectory(prefix="scattersortbench-",dir=vm.TMP) as path:
        root=pathlib.Path(path);source=root/"source.img";vm.format_image(source,64*1024**2)
        data=bytes((i*37+(i>>9)+13)%251 for i in range(LEN));vm.exclusive(root/"payload",data=data);vm.run("ntfscp","-f",source,root/"payload","/bench.bin")
        runs=jt.mapping(source,"bench.bin");expected=bytearray(source.read_bytes());payload=bytearray(data)
        for rep in range(7):
            for mode,count in enumerate((256,256,128,128,64,1024,512,1024,1024)):
                length=257 if mode in (3,7) else B
                for i in range(count):
                    off=offset(mode,i,rep);payload[off:off+length]=bytes((j*7+i*19+mode*23+rep*11)%251 for j in range(length))
        jt.payload_at(expected,runs,0,payload);sha=vm.sha(source)
        vm.exclusive(root/"baseline-rust_ntfs.ko",data=ko.read_bytes())
        images=[vm.clone(source,root/(n+".img")) for n in ("unsorted32","sorted32","unsorted64","sorted64","unsorted128","sorted128","native")]
        log=root/"bench.log";vm.qemu(vm.initramfs("scattersortbench",root),images,log,writable=True)
        text=log.read_text();assert "SORTBENCH_GUEST=PASS" in text
        rows=re.findall(r"^SORTBENCH driver=(\S+) workload=(\S+) rep=(\d+) ms=([\d.]+) bytes=(\d+)$",text,re.M)
        assert len(rows)==441 and len({tuple(r[:3]) for r in rows})==441
        for img in images[:6]:assert img.read_bytes()==expected
        for img in images:assert vm.run("ntfscat",img,"/bench.bin",capture_output=True).stdout==payload
        assert vm.sha(source)==sha;vm.persist(log,"scattersortbench")
    print("SORTBENCH_SUITE=PASS: all exact data, raw custom volumes byte-exact and untouched original seed.")
if __name__=="__main__":main()
