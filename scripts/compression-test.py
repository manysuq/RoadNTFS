#!/usr/bin/env python3
"""Native compressed image produced by mkntfs/ntfscp; read-only VM comparisons."""
import pathlib,tempfile,re,shutil,argparse
import run as vm
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--cluster",type=int,choices=(512,1024,2048,4096),default=4096);cluster=ap.parse_args().cluster
    vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True)
    vm.run("make","-j2")
    with tempfile.TemporaryDirectory(prefix="compression-",dir=vm.TMP) as path:
        d=pathlib.Path(path);p=d/"compressed.img";payload=d/"payload"
        vm.exclusive(p,data=b"")
        with p.open("r+b") as f:f.truncate(64*1024**2)
        vm.run("mkntfs","-F","-Q","-C","-s","512","-c",str(cluster),p)
        x=0x12345678;random=bytearray()
        for _ in range(65536):
            x=(x^(x<<13))&0xffffffff;x^=x>>17;x=(x^(x<<5))&0xffffffff
            random.append(x&255)
        data=b"A"*65536+bytes(range(256))*256+bytes(65536)+random
        vm.exclusive(payload,data=data)
        vm.run("ntfscp","-f",p,payload,"/compressed.bin")
        assert vm.run("ntfscat",p,"/compressed.bin",capture_output=True).stdout==data
        part=d/"partial";vm.exclusive(part,data=b"Z"*7777)
        vm.run("ntfscp","-f",p,part,"/partial.bin")
        assert vm.run("ntfscat",p,"/partial.bin",capture_output=True).stdout==b"Z"*7777
        tiny=d/"tiny";vm.exclusive(tiny,data=b"tiny")
        vm.run("ntfscp","-f",p,tiny,"/tiny.txt")
        assert vm.run("ntfscat",p,"/tiny.txt",capture_output=True).stdout==b"tiny"
        runs=vm.run("ntfscluster","-F","/compressed.bin",p,capture_output=True,text=True).stdout
        print(runs)
        assert re.search(r"^\s*0\s+(\d+)\s+1\s*$",runs,re.M)
        lcn=int(re.search(r"^\s*0\s+(\d+)\s+1\s*$",runs,re.M)[1])
        bad=d/"malformed.img";shutil.copyfile(p,bad)
        with bad.open("r+b") as f:f.seek(lcn*cluster);f.write(b"\x02\x20")
        bad_before=vm.sha(bad)
        before=vm.sha(p)
        archive=vm.initramfs("compression",d)
        log=d/"guest.log";vm.qemu(archive,[p,bad],log)
        assert "COMPRESSION_GUEST=PASS" in log.read_text()
        assert vm.sha(p)==before and vm.sha(bad)==bad_before
        vm.persist(log,"compression")
if __name__=="__main__":main()
