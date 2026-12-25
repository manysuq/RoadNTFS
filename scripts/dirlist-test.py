#!/usr/bin/env python3
"""Independent extension-record directory and FILE_NAME fixture generator."""
import pathlib,tempfile,struct,re,importlib.util
import run as vm
spec=importlib.util.spec_from_file_location("at",pathlib.Path(__file__).with_name("attrlist-test.py"))
at=importlib.util.module_from_spec(spec);spec.loader.exec_module(at)
B=4096
def entry(a,number,seq):
    name_len=a[9];name=bytes(a[at.u16(a,10):at.u16(a,10)+2*name_len]) if name_len else b""
    n=(26+len(name)+7)&~7;e=bytearray(n)
    at.p32(e,0,at.u32(a,0));at.p16(e,4,n);e[6]=name_len;e[7]=26
    at.p64(e,8,at.u64(a,16) if a[8] else 0);at.p64(e,16,number|(seq<<48));at.p16(e,24,at.u16(a,14));e[26:26+len(name)]=name
    return e
def split_i30_attribute(a,cut):
    assert a[8]==1 and a[9]==4 and at.u64(a,16)==0
    runoff=at.u16(a,32);raw=a[runoff:];tag=raw[0]
    nb=tag&15;ob=tag>>4
    count=int.from_bytes(raw[1:1+nb],"little")
    lcn=int.from_bytes(raw[1+nb:1+nb+ob],"little",signed=True)
    assert raw[1+nb+ob]==0 and 0<cut<count
    def segment(start,end,base):
        run=at.native_pairs([(0,lcn,count)],start,end)
        x=bytearray(a[:72]);n=(72+len(run)+7)&~7;x+=bytes(n-72);x[72:72+len(run)]=run
        at.p32(x,4,n);at.p64(x,16,start);at.p64(x,24,end);at.p16(x,32,72)
        if not base:
            for off in (40,48,56):at.p64(x,off,0)
        return x
    return segment(0,cut-1,True),segment(cut,count-1,False)
def move(raw,seed,number,types,nonresident=False,bad=False,split=False):
    mft=at.u64(raw,48)*B;rs=2**-struct.unpack_from("<b",raw,64)[0]
    mft0=at.decoded(raw,mft,rs);data=next(a for a in at.attrs(mft0) if at.u32(a,0)==0x80)
    count=at.u64(data,56)//rs
    text=vm.run("ntfscluster","-I","0",seed,capture_output=True,text=True).stdout
    bmp_lcn=int(re.search(r"0xb0 - non-resident[\s\S]*?^\s*0\s+(\d+)\s+\d+\s*$",text,re.M)[1]);bmp=bmp_lcn*B
    ex=next(i for i in range(24,count) if not raw[bmp+i//8]&(1<<(i%8)))
    loc=mft+number*rs;xl=mft+ex*rs
    r=at.decoded(raw,loc,rs);seq=at.u16(r,16);exseq=(at.u16(raw,xl+16)+1)&65535 or 1
    attrs=list(at.attrs(r))
    stay=None
    if split:
        original=next(a for a in attrs if at.u32(a,0)==0xa0)
        first,rest=split_i30_attribute(original,6)
        index=attrs.index(original);attrs[index:index+1]=[first,rest];stay=first
    move_attrs=[a for a in attrs if at.u32(a,0) in types and a is not stay];assert move_attrs
    listing=b"".join(entry(a,ex,exseq+1 if bad else exseq) if a in move_attrs else entry(a,number,seq) for a in attrs)
    ident=at.u16(r,40);at.p16(r,40,ident+1)
    keep=[a for a in attrs if a not in move_attrs]
    if nonresident:
        lc=at.allocate_cluster(raw,seed);raw[lc*B:(lc+1)*B]=listing+bytes(B-len(listing))
        keep.insert(1,at.nonresident_list(listing,ident,lc))
    else:keep.insert(1,at.listattr(listing,ident))
    raw[loc:loc+rs]=at.install(r,keep)
    x=bytearray(rs);x[:at.u16(r,20)]=r[:at.u16(r,20)]
    at.p16(x,16,exseq);at.p16(x,18,0);at.p16(x,22,1);at.p64(x,32,number|(seq<<48));at.p16(x,40,max(at.u16(a,14) for a in move_attrs)+1);at.p32(x,44,ex)
    raw[xl:xl+rs]=at.install(x,move_attrs);raw[bmp+ex//8]|=1<<(ex%8)
    print("Moved",types,"from record",number,"to",ex)
def inode(img,name):
    text=vm.run("ntfsinfo","-F",name,img,capture_output=True,text=True).stdout
    return int(re.search(r"Dumping Inode (\d+)",text)[1])
def build(seed,out,mode):
    raw=bytearray(seed.read_bytes())
    if mode=="root":
        move(raw,seed,5,{0x90,0xa0,0xb0})
    else:
        wide=inode(seed,"/wide")
        move(raw,seed,wide,{0x90,0xa0,0xb0},True,bad=mode=="bad-dir",split=mode=="split")
        if mode!="bad-dir":
            n=inode(seed,"/wide/entry-179-long-name.txt")
            move(raw,seed,n,{0x30},False,bad=mode=="bad-name")
    vm.exclusive(out,data=raw)
def main():
    vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple();vm.complex_images();vm.run("make","-j2")
    with tempfile.TemporaryDirectory(prefix="dirlist-",dir=vm.TMP) as path:
        d=pathlib.Path(path);paths=[]
        for mode in ("good","root","bad-dir","bad-name"):
            p=d/(mode+".img");build(vm.IMAGES/"complex.img",p,mode);paths.append(p)
        spec=importlib.util.spec_from_file_location("ib",pathlib.Path(__file__).with_name("i30bitmap-test.py"))
        ib=importlib.util.module_from_spec(spec);spec.loader.exec_module(ib)
        bm=d/"bitmap-seed.img";ib.build(vm.IMAGES/"complex.img",bm)
        extra=d/"split.img";build(bm,extra,"split");paths.append(extra)
        for p in (paths[0],paths[1],paths[4]):
            names=vm.run("ntfsls","-p","/wide",p,capture_output=True,text=True).stdout.splitlines()
            assert set(names)-{".",".."}=={f"entry-{i:03d}-long-name.txt" for i in range(180)}
            assert vm.run("ntfscat",p,"/wide/entry-179-long-name.txt",capture_output=True).stdout==b"Indexed directory record 179\n"
        before=[vm.sha(p) for p in paths]
        log=d/"guest.log";vm.qemu(vm.initramfs("dirlist",d),paths,log)
        assert "DIRLIST_GUEST=PASS" in log.read_text()
        assert [vm.sha(p) for p in paths]==before;vm.persist(log,"dirlist")
        rw=d/"rw";rw.mkdir();clone=vm.clone(paths[1],rw/"volume.img")
        log=rw/"guest.log";vm.qemu(vm.initramfs("dirlist-rw-refuse",rw),[clone],log,writable=True)
        assert "DIRLIST_GUEST=PASS" in log.read_text() and vm.sha(clone)==before[1];vm.persist(log,"dirlist-rw-refuse")
if __name__=="__main__":main()
