#!/usr/bin/env python3
"""Build a format-correct split DATA record from a stock-created NTFS seed.
No host filesystem mounts; native ntfscat/ntfs3 independently read the result.
"""
import pathlib,tempfile,struct,re,shutil
import run as vm
B=4096
def u16(b,p):return struct.unpack_from("<H",b,p)[0]
def u32(b,p):return struct.unpack_from("<I",b,p)[0]
def u64(b,p):return struct.unpack_from("<Q",b,p)[0]
def p16(b,p,x):struct.pack_into("<H",b,p,x)
def p32(b,p,x):struct.pack_into("<I",b,p,x)
def p64(b,p,x):struct.pack_into("<Q",b,p,x)
def decoded(raw,at,rs):
    r=bytearray(raw[at:at+rs]);assert r[:4]==b"FILE"
    usa,n=u16(r,4),u16(r,6)
    for i in range(1,n):
        end=i*512-2;assert r[end:end+2]==r[usa:usa+2]
        r[end:end+2]=r[usa+i*2:usa+i*2+2]
    return r
def seal(r):
    usa,n=u16(r,4),u16(r,6);mark=(u16(r,usa)+1)&65535 or 1
    for i in range(1,n):
        end=i*512-2;r[usa+i*2:usa+i*2+2]=r[end:end+2];p16(r,end,mark)
    p16(r,usa,mark);return r
def attrs(r):
    p=u16(r,20)
    while u32(r,p)!=0xffffffff:
        n=u32(r,p+4);assert n>=24;yield bytearray(r[p:p+n]);p+=n
def install(r,attrs):
    off=u16(r,20);r[off:]=b"\x00"*(len(r)-off)
    for a in attrs:r[off:off+len(a)]=a;off+=len(a)
    p32(r,off,0xffffffff);off+=8
    assert off<=len(r);p32(r,24,off);return seal(r)
def runpair(lcn,clusters):
    # positive absolute first LCN; each separate attribute starts with zero accumulator
    n=clusters.to_bytes(4,"little").rstrip(b"\0");o=lcn.to_bytes(8,"little",signed=True).rstrip(b"\0")
    if o[-1]&0x80:o+=b"\0"
    return bytes([len(o)*16+len(n)])+n+o+b"\0"
def native_pairs(runs,start,end):
    result=bytearray();last=0
    for v,l,n in runs:
        first=max(v,start);stop=min(v+n,end+1)
        if first>=stop:continue
        length=(stop-first).to_bytes(8,"little").rstrip(b"\0")
        if l<0:offs=b""
        else:
            now=l+first-v;delta=now-last;last=now
            size=1
            while not -(1<<(8*size-1))<=delta<(1<<(8*size-1)):size+=1
            offs=delta.to_bytes(size,"little",signed=True)
        result+=bytes([len(offs)*16+len(length)])+length+offs
    return bytes(result)+b"\0"
def extent(template,start,end,runs,base):
    header=72 if base and u16(template,12)&1 else 64
    a=bytearray(template[:header]);pairs=native_pairs(runs,start,end)
    n=(header+len(pairs)+7)&~7;a+=bytes(n-header);a[header:header+len(pairs)]=pairs
    p32(a,4,n);p64(a,16,start);p64(a,24,end);p16(a,32,header)
    if not base:
        p16(a,34,0)
        for i in range(40,header,8):p64(a,i,0)
    return a
def entry(a,number,seq,vcn=0):
    assert a[9]==0
    e=bytearray(32);p32(e,0,u32(a,0));p16(e,4,32);e[7]=26;p64(e,8,vcn);p64(e,16,number|(seq<<48));p16(e,24,u16(a,14));return e
def listattr(value,ident):
    a=bytearray((24+len(value)+7)&~7);p32(a,0,0x20);p32(a,4,len(a));p16(a,14,ident);p32(a,16,len(value));p16(a,20,24);a[24:24+len(value)]=value;return a
def allocate_cluster(raw,seed):
    pairs=vm.run("ntfscluster","-I","6",seed,capture_output=True,text=True).stdout
    bmp_lcn=int(re.search(r"0x80 - non-resident[\s\S]*?^\s*0\s+(\d+)\s+\d+\s*$",pairs,re.M)[1]);bmp=bmp_lcn*B
    clusters=u64(raw,40)//(B//512)
    chosen=next(x for x in range(6000,clusters) if not raw[bmp+x//8]&(1<<(x%8)))
    raw[bmp+chosen//8]|=1<<(chosen%8)
    return chosen
def nonresident_list(value,ident,lcn):
    a=bytearray(72);p32(a,0,0x20);p32(a,4,72);a[8]=1;p16(a,14,ident);p16(a,32,64)
    p64(a,40,B);p64(a,48,len(value));p64(a,56,len(value))
    runs=runpair(lcn,1);a[64:64+len(runs)]=runs
    return a
def build(seed,out,mode="good"):

    raw=bytearray(seed.read_bytes());cluster=u16(raw,11)*raw[13];assert cluster==B
    mft=u64(raw,48)*B;rs=2**-struct.unpack_from("<b",raw,64)[0];assert rs==1024
    mft0=decoded(raw,mft,rs);mft_attrs=list(attrs(mft0))
    mftdata=next(a for a in mft_attrs if u32(a,0)==0x80)
    count=u64(mftdata,56)//rs
    bitmap=next(a for a in mft_attrs if u32(a,0)==0xb0)
    text=vm.run("ntfscluster","-I","0",seed,capture_output=True,text=True).stdout
    bmp_lcn=int(re.search(r"0xb0 - non-resident[\s\S]*?^\s*0\s+(\d+)\s+\d+\s*$",text,re.M)[1]);bmp=bmp_lcn*B
    n=int(re.search(r"Dumping Inode (\d+)",vm.run("ntfsinfo","-F","/large.bin",seed,capture_output=True,text=True).stdout)[1])
    ex=next(i for i in range(16,count) if not raw[bmp+i//8]&(1<<(i%8)) and i>=24)
    loc=mft+n*rs;xl=mft+ex*rs
    r=decoded(raw,loc,rs);seq=u16(r,16)
    # Allocate an already initialized free MFT record, no MFT or bitmap growth.
    old=raw[xl:xl+rs];exseq=(u16(old,16)+1)&65535 or 1
    old_attrs=list(attrs(r));data=next(a for a in old_attrs if u32(a,0)==0x80)
    run_text=vm.run("ntfscluster","-F","/large.bin",seed,capture_output=True,text=True).stdout
    runs=[tuple(map(int,m)) for m in re.findall(r"^\s*(\d+)\s+(-?\d+)\s+(\d+)\s*$",run_text,re.M)]
    cut=32 if mode=="compressed" else 31
    total=runs[-1][0]+runs[-1][2]
    first=extent(data,0,cut-1,runs,True)
    rest=extent(data,cut,total-1,runs,False);p16(rest,14,0)
    base_attrs=[a for a in old_attrs if u32(a,0)!=0x80]
    if mode=="external-base":
        p16(first,14,0);p16(rest,14,1)
        listing=b"".join(entry(a,n,seq) for a in base_attrs)+entry(first,ex,exseq)
        ext_attrs=[first,rest]
    else:
        base_attrs.append(first)
        listing=b"".join(entry(a,n,seq) for a in base_attrs)
        ext_attrs=[rest]
    ext_entry=entry(rest,ex,exseq,cut)
    if mode=="bad-sequence":p64(ext_entry,16,ex|(((exseq+1)&65535)<<48))
    if mode=="bad-vcn":p64(ext_entry,8,32)
    listing+=ext_entry
    ident=u16(r,40);p16(r,40,ident+1)
    if mode=="nonresident-list":
        list_lcn=allocate_cluster(raw,seed)
        raw[list_lcn*B:(list_lcn+1)*B]=listing+bytes(B-len(listing))
        base_attrs.insert(1,nonresident_list(listing,ident,list_lcn))
    else:base_attrs.insert(1,listattr(listing,ident))
    raw[loc:loc+rs]=install(r,base_attrs)
    # Fresh extent record header assembled from validated base header geometry.
    x=bytearray(rs);x[:u16(r,20)]=r[:u16(r,20)]
    p16(x,16,exseq);p16(x,18,0);p16(x,22,1);p64(x,32,n|(seq<<48));p16(x,40,len(ext_attrs));p32(x,44,ex)
    if mode=="bad-base":p64(x,32,(n+1)|(seq<<48))
    raw[xl:xl+rs]=install(x,ext_attrs);raw[bmp+ex//8]|=1<<(ex%8)
    vm.exclusive(out,data=raw)
    return n,ex
def main():
    vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple()
    vm.run("make","-j2")
    with tempfile.TemporaryDirectory(prefix="attrlist-",dir=vm.TMP) as path:
        d=pathlib.Path(path);paths=[]
        prep=d/"prep";prep.mkdir();seed=vm.clone(vm.IMAGES/"good.img",prep/"seed.img")
        log=prep/"guest.log";vm.qemu(vm.initramfs("attrlist-prepare",prep),[seed],log,writable=True)
        assert "ATTRLIST_PREP=PASS" in log.read_text()
        for mode in ("good","bad-sequence","bad-vcn","bad-base","external-base","nonresident-list"):
            p=d/(mode+".img");print(mode,build(seed,p,mode));paths.append(p)
        # Native LZNT1 file split on a compression-unit boundary.
        comp=d/"compressed-seed.img";vm.exclusive(comp,size=64*1024**2)
        vm.run("mkntfs","-F","-Q","-C","-s","512","-c","4096",comp)
        vm.run("ntfscp","-f",comp,vm.IMAGES/"large.bin","/large.bin")
        p=d/"compressed.img";print("compressed",build(comp,p,"compressed"));paths.append(p)
        print(vm.run("ntfsinfo","-F","/large.bin",paths[0],capture_output=True,text=True).stdout)
        for index in (0,4,5,6):
            assert vm.run("ntfscat",paths[index],"/large.bin",capture_output=True).stdout==vm.PAYLOAD["large.bin"]
        before=[vm.sha(p) for p in paths]
        log=d/"guest.log";vm.qemu(vm.initramfs("attrlist",d),paths,log)
        assert "ATTRLIST_GUEST=PASS" in log.read_text()
        assert [vm.sha(p) for p in paths]==before
        vm.persist(log,"attrlist")
if __name__=="__main__":main()
