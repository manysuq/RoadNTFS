#!/usr/bin/env python3
"""Native compressed image produced by mkntfs/ntfscp; read-only VM comparisons."""
import pathlib,tempfile,re,shutil,argparse,importlib.util,struct
import run as vm
spec=importlib.util.spec_from_file_location("at",pathlib.Path(__file__).with_name("attrlist-test.py"))
at=importlib.util.module_from_spec(spec);spec.loader.exec_module(at)
def edit_data(seed,out,cluster,op):
    raw=bytearray(seed.read_bytes());n=int(re.search(r"Dumping Inode (\d+)",vm.run("ntfsinfo","-F","/compressed.bin",seed,capture_output=True,text=True).stdout)[1]);code=struct.unpack_from("<b",raw,64)[0];rs=(1<<-code) if code<0 else code*cluster;loc=at.u64(raw,48)*cluster+n*rs
    r=at.decoded(raw,loc,rs);attrs=list(at.attrs(r));a=next(x for x in attrs if at.u32(x,0)==0x80);op(a);raw[loc:loc+rs]=at.install(r,attrs);vm.exclusive(out,data=raw)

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
        data=(b"A"*32768+bytes(32768) if cluster==512 else b"A"*65536)+bytes(range(256))*256+bytes(65536)+random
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
        token=d/"bad-token.img";shutil.copyfile(p,token)
        with token.open("r+b") as f:f.seek(lcn*cluster);f.write(b"\x02\xb0\x01\x00\x00")
        exponent=d/"bad-exponent.img";edit_data(p,exponent,cluster,lambda a:at.p16(a,34,3))
        alloc=d/"bad-alloc.img";edit_data(p,alloc,cluster,lambda a:at.p64(a,64,at.u64(a,64)+cluster))
        # Re-encode physical run pairs: move final allocated run over the first.
        # VCN/byte counts stay unchanged, but two logical runs alias physical space.
        overlap=d/"bad-overlap.img"
        parsed=[tuple(map(int,m)) for m in re.findall(r"^\s*(\d+)\s+(-?\d+)\s+(\d+)\s*$",runs,re.M)]
        assert parsed[-1][1]>=0;v,_,n=parsed[-1];parsed[-1]=(v,lcn,n)
        def alias(a):
            pairs=at.native_pairs(parsed,0,at.u64(a,24));off=at.u16(a,32);assert len(pairs)<=len(a)-off;a[off:]=pairs+bytes(len(a)-off-len(pairs))
        edit_data(p,overlap,cluster,alias)
        tail=d/"init-tail.img";edit_data(p,tail,cluster,lambda a:at.p64(a,56,204000))
        assert vm.run("ntfscat",tail,"/compressed.bin",capture_output=True).stdout==data[:204000]+bytes(len(data)-204000)
        paths=[p,bad,token,exponent,alloc,overlap,tail]
        if cluster==512:
            limit=d/"over-limit.img";shutil.copyfile(p,limit);long=d/"long";vm.exclusive(long,data=b"A"*65536+data[65536:])
            vm.run("ntfscp","-f",limit,long,"/compressed.bin");assert vm.run("ntfscat",limit,"/compressed.bin",capture_output=True).stdout==b"A"*65536+data[65536:];paths.append(limit)
        before=[vm.sha(x) for x in paths]
        archive=vm.initramfs("compression-small" if cluster==512 else "compression",d)
        log=d/"guest.log";vm.qemu(archive,paths,log)
        assert "COMPRESSION_GUEST=PASS" in log.read_text()
        assert [vm.sha(x) for x in paths]==before
        vm.persist(log,"compression")
if __name__=="__main__":main()
