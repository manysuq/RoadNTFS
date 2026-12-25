#!/usr/bin/env python3
"""Independent synthetic split-$MFT fixture with native verification."""
import pathlib,tempfile,struct,importlib.util,re
import run as vm
spec=importlib.util.spec_from_file_location("at",pathlib.Path(__file__).with_name("attrlist-test.py"))
at=importlib.util.module_from_spec(spec);spec.loader.exec_module(at)
B=4096
def build(seed,out,mode):
    raw=bytearray(seed.read_bytes());mft=at.u64(raw,48)*B;mirror=at.u64(raw,56)*B
    rs=2**-struct.unpack_from("<b",raw,64)[0];assert rs==1024
    r=at.decoded(raw,mft,rs);seq=at.u16(r,16)
    attrs=list(at.attrs(r));data=next(a for a in attrs if at.u32(a,0)==0x80)
    text=vm.run("ntfscluster","-I","0",seed,capture_output=True,text=True).stdout
    bmp_lcn=int(re.search(r"0xb0 - non-resident[\s\S]*?^\s*0\s+(\d+)\s+\d+\s*$",text,re.M)[1]);bmp=bmp_lcn*B
    count=at.u64(data,56)//rs;total=at.u64(data,40)//B;cut=8
    ex=next(i for i in range(40 if mode=="unreachable" else 24,count if mode=="unreachable" else cut*B//rs) if not raw[bmp+i//8]&(1<<(i%8)))
    xl=mft+ex*rs;exseq=(at.u16(raw,xl+16)+1)&65535 or 1
    runs=[(0,mft//B,total)]
    first=at.extent(data,0,cut-1,runs,True);rest=at.extent(data,cut,total-1,runs,False);at.p16(rest,14,0)
    base_attrs=[first if at.u32(a,0)==0x80 else a for a in attrs]
    listing=b""
    for a in base_attrs:
        listing+=at.entry(a,0,seq)
        if at.u32(a,0)==0x80:
            listing+=at.entry(rest,ex,exseq+1 if mode=="bad-sequence" else exseq,cut)
    ident=at.u16(r,40);at.p16(r,40,ident+1)
    if mode=="nonresident":
        lc=at.allocate_cluster(raw,seed);raw[lc*B:(lc+1)*B]=listing+bytes(B-len(listing))
        base_attrs.insert(1,at.nonresident_list(listing,ident,lc))
    else:base_attrs.insert(1,at.listattr(listing,ident))
    new=at.install(r,base_attrs);raw[mft:mft+rs]=new;raw[mirror:mirror+rs]=new
    x=bytearray(rs);x[:at.u16(r,20)]=r[:at.u16(r,20)]
    at.p16(x,16,exseq);at.p16(x,18,0);at.p16(x,22,1);at.p64(x,32,seq<<48);at.p16(x,40,1);at.p32(x,44,ex)
    raw[xl:xl+rs]=at.install(x,[rest]);raw[bmp+ex//8]|=1<<(ex%8)
    vm.exclusive(out,data=raw)
    print("MFT extent record",ex,mode)
def main():
    vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple();vm.run("make","-j2")
    with tempfile.TemporaryDirectory(prefix="mftlist-",dir=vm.TMP) as path:
        d=pathlib.Path(path);paths=[]
        for mode in ("resident","nonresident","unreachable","bad-sequence"):
            p=d/(mode+".img");build(vm.IMAGES/"good.img",p,mode);paths.append(p)
        for p in paths[:2]:
            assert vm.run("ntfscat",p,"/large.bin",capture_output=True).stdout==vm.PAYLOAD["large.bin"]
        before=[vm.sha(p) for p in paths]
        log=d/"guest.log";vm.qemu(vm.initramfs("mftlist",d),paths,log)
        assert "MFTLIST_GUEST=PASS" in log.read_text()
        assert [vm.sha(p) for p in paths]==before;vm.persist(log,"mftlist")
        rw=d/"rw";rw.mkdir();clone=vm.clone(paths[0],rw/"volume.img")
        log=rw/"guest.log";vm.qemu(vm.initramfs("mftlist-rw-refuse",rw),[clone],log,writable=True)
        assert "MFTLIST_GUEST=PASS" in log.read_text() and vm.sha(clone)==before[0]
        vm.persist(log,"mftlist-rw-refuse")
if __name__=="__main__":main()
