#!/usr/bin/env python3
"""Real native 1/2/4 KiB logical sectors, matching virtual device geometry."""
import pathlib,tempfile,argparse
import run as vm
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--sector",type=int,choices=(1024,2048,4096),default=4096);sector=ap.parse_args().sector
    vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple();vm.run("make","-j2")
    with tempfile.TemporaryDirectory(prefix="sector-",dir=vm.TMP) as path:
        d=pathlib.Path(path);p=d/"volume.img";vm.exclusive(p,size=64*1024**2)
        vm.run("mkntfs","-F","-Q","-s",str(sector),"-c","4096",p)
        vm.run("ntfscp","-f",p,vm.IMAGES/"large.bin","/large.bin")
        resident=d/"resident.bin";payload=bytes(i*17%251 for i in range(2000));vm.exclusive(resident,data=payload)
        vm.run("ntfscp","-f",p,resident,"/resident.bin")
        tiny=d/"tiny";vm.exclusive(tiny,data=b"tiny")
        for i in range(80):vm.run("ntfscp","-f",p,tiny,f"/entry-{i:03d}")
        assert vm.run("ntfscat",p,"/large.bin",capture_output=True).stdout==vm.PAYLOAD["large.bin"]
        assert vm.run("ntfscat",p,"/resident.bin",capture_output=True).stdout==payload
        names=vm.run("ntfsls",p,capture_output=True,text=True).stdout.splitlines()
        assert {f"entry-{i:03d}" for i in range(80)}<=set(names)
        before=vm.sha(p);log=d/"guest.log";vm.qemu(vm.initramfs("sector",d),[p],log,logical_sector=sector)
        assert "SECTOR_GUEST=PASS" in log.read_text() and vm.sha(p)==before
        vm.persist(log,"sector")
        rw=d/"rw";rw.mkdir();clone=vm.clone(p,rw/"volume.img")
        log=rw/"guest.log";vm.qemu(vm.initramfs("sector-rw-refuse",rw),[clone],log,writable=True,logical_sector=sector)
        assert "SECTOR_GUEST=PASS" in log.read_text() and vm.sha(clone)==before;vm.persist(log,"sector-rw-refuse")
if __name__=="__main__":main()
