#!/usr/bin/env python3
"""Read fault injection and pagecache-lifetime stress on disposable RO clones."""
import pathlib
import tempfile
import re
import run as vm

def data_sector(seed):
    text=vm.run("ntfscluster","-F","/bench.bin",seed,capture_output=True,text=True).stdout
    first=re.search(r"^\s*0\s+(\d+)\s+(\d+)\s*$",text,re.M)
    assert first and int(first[2])>=2
    return int(first[1])*8

def mft_sector(seed):
    text=vm.run("ntfsinfo","-F","/bench.bin",seed,capture_output=True,text=True).stdout
    number=int(re.search(r"Dumping Inode (\d+)",text)[1])
    raw=seed.open("rb").read(512)
    import struct
    cluster=struct.unpack_from("<H",raw,11)[0]*raw[13]
    descriptor=struct.unpack_from("<b",raw,64)[0]
    rs=1<<(-descriptor) if descriptor<0 else cluster*descriptor
    logical=number*rs
    text=vm.run("ntfscluster","-I","0",seed,capture_output=True,text=True).stdout
    data=text.split("0x80 - non-resident")[1].split("0xb0")[0]
    for v,l,count in re.findall(r"^\s*(\d+)\s+(\d+)\s+(\d+)\s*$",data,re.M):
        lo=int(v)*cluster;hi=lo+int(count)*cluster
        if lo<=logical and logical+rs<=hi:
            phys=int(l)*cluster+logical-lo
            return (phys//4096)*8
    raise RuntimeError("Cannot map requested MFT record")

def main():
    if vm.os.geteuid()==0:raise RuntimeError("Do not run host script as root")
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError("Refusing symlink directory")
        p.mkdir(exist_ok=True)
    vm.simple();vm.complex_images();vm.run("make","-j2")
    seed=vm.IMAGES/"complex.img";before=vm.sha(seed)
    data=data_sector(seed);mft=mft_sector(seed)
    for kind,sector,once in (("readstress",None,False),("readfault",data,False),
                             ("readfault-once",data,True),("mftfault",mft,False)):
        with tempfile.TemporaryDirectory(prefix=kind+"-",dir=vm.TMP) as path:
            d=pathlib.Path(path);disk=vm.clone(seed,d/"ro.img")
            conf=None
            if sector is not None:
                conf=d/"fault.conf"
                vm.exclusive(conf,data=f'[inject-error]\nevent = "read_aio"\nerrno = "5"\nonce = "{"on" if once else "off"}"\nimmediately = "on"\nsector = "{sector}"\n'.encode())
            log=d/"guest.log"
            vm.qemu(vm.initramfs(kind,d),[disk],log,writable=False,fault_config=conf)
            output=log.read_text()
            assert "READSTRESS_GUEST=PASS" in output
            if sector is not None:assert "I/O error" in output, "fault must really occur"
            assert vm.sha(disk)==before
            vm.persist(log,kind)
    assert vm.sha(seed)==before
    print("READSTRESS_SUITE=PASS: all original/read-only clones unchanged.")

if __name__=="__main__":main()
