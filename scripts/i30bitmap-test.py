#!/usr/bin/env python3
"""Move a native directory bitmap to a free allocated nonresident cluster."""
import pathlib,tempfile,struct,re,importlib.util
import run as vm
spec=importlib.util.spec_from_file_location("at",pathlib.Path(__file__).with_name("attrlist-test.py"))
at=importlib.util.module_from_spec(spec);spec.loader.exec_module(at)
def build(seed,out,bad=False):
    raw=bytearray(seed.read_bytes());mft=at.u64(raw,48)*4096;rs=2**-struct.unpack_from("<b",raw,64)[0]
    n=int(re.search(r"Dumping Inode (\d+)",vm.run("ntfsinfo","-F","/wide",seed,capture_output=True,text=True).stdout)[1])
    loc=mft+n*rs;r=at.decoded(raw,loc,rs);attrs=list(at.attrs(r))
    bitmap=next(a for a in attrs if at.u32(a,0)==0xb0)
    assert bitmap[8]==0 and bitmap[9]==4
    size=at.u32(bitmap,16);off=at.u16(bitmap,20);value=bitmap[off:off+size]
    lcn=at.allocate_cluster(raw,seed);raw[lcn*4096:lcn*4096+size]=value if not bad else bytes(size)
    a=bytearray(80);at.p32(a,0,0xb0);at.p32(a,4,len(a));a[8]=1;a[9]=4;at.p16(a,10,64);at.p16(a,14,at.u16(bitmap,14))
    at.p16(a,32,72);at.p64(a,40,4096);at.p64(a,48,size);at.p64(a,56,size)
    a[64:72]="$I30".encode("utf-16le");run=at.runpair(lcn,1);a[72:72+len(run)]=run
    attrs[attrs.index(bitmap)]=a
    raw[loc:loc+rs]=at.install(r,attrs);vm.exclusive(out,data=raw)
def main():
    vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple();vm.complex_images();vm.run("make","-j2")
    with tempfile.TemporaryDirectory(prefix="i30bitmap-",dir=vm.TMP) as path:
        d=pathlib.Path(path);good=d/"good.img";bad=d/"bad.img";seed=vm.IMAGES/"complex.img"
        build(seed,good);build(seed,bad,True)
        names=vm.run("ntfsls","-p","/wide",good,capture_output=True,text=True).stdout.splitlines()
        assert set(names)-{".",".."}=={f"entry-{i:03d}-long-name.txt" for i in range(180)}
        before=[vm.sha(good),vm.sha(bad)]
        log=d/"guest.log";vm.qemu(vm.initramfs("i30bitmap",d),[good,bad],log)
        assert "I30BITMAP_GUEST=PASS" in log.read_text()
        assert [vm.sha(good),vm.sha(bad)]==before
        vm.persist(log,"i30bitmap")
if __name__=="__main__":main()
