#!/usr/bin/env python3
"""Independent raw verification of discontiguous journal data plans."""
import pathlib,tempfile,os
import run as vm
from importlib.machinery import SourceFileLoader
jt=SourceFileLoader("journal_test",str(vm.ROOT/"scripts/journal-test.py")).load_module()
def main():
    if os.geteuid()==0:raise RuntimeError("no root")
    os.chdir(vm.ROOT)
    vm.TMP.mkdir(exist_ok=True)
    if vm.TMP.is_symlink():raise RuntimeError("no symlink")
    vm.run("make","-j2")
    vm.IMAGES.mkdir(exist_ok=True)
    vm.complex_images()
    seed=vm.IMAGES/"complex.img";before=vm.sha(seed)
    with tempfile.TemporaryDirectory(prefix="journalfrag-",dir=vm.TMP) as path:
        root=pathlib.Path(path)
        disk=vm.clone(seed,root/"volume.img")
        vm.exclusive(root/"zeros",data=b"\0"*jt.JLEN)
        vm.run("ntfscp","-f",disk,root/"zeros","/"+jt.JNAME)
        runs=jt.mapping(disk,jt.JNAME)
        assert len(runs)==1 and runs[0][0]==0 and runs[0][2]==jt.JLEN
        jbase=runs[0][1]
        druns=jt.mapping(disk,"fragment.bin")
        assert len(druns)>1
        print("Independent fragmented file map:",druns)
        expected=jt.normalized(disk,jbase)
        payload=bytearray(vm.run("ntfscat",disk,"/fragment.bin",capture_output=True).stdout)
        assert len(payload)==96*jt.B
        for x,(off,length) in enumerate(((17,32*jt.B-34),(31*jt.B,32*jt.B),(64*jt.B+123,32*jt.B-123))):
            patch=bytes((i*19+x*37+73)%251 for i in range(length))
            payload[off:off+length]=patch
            jt.payload_at(expected,druns,off,patch)
        log=root/"frag.log"
        vm.qemu(vm.initramfs("journalfrag",root),[disk],log,writable=True)
        assert "JFRAG_GUEST=PASS" in log.read_text()
        assert jt.latest(disk,jbase)[1]==0
        assert jt.normalized(disk,jbase)==expected
        assert vm.run("ntfscat",disk,"/fragment.bin",capture_output=True).stdout==payload
        vm.persist(log,"journalfrag")
    assert vm.sha(seed)==before
    print("JFRAG_SUITE=PASS: every raw non-journal byte exactly expected; seed unchanged")
if __name__=="__main__":main()
