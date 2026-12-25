#!/usr/bin/env python3
"""Synthetic format-correct split named DATA extents, independent native oracle."""
import tempfile,pathlib,re,struct,importlib.util
import run as vm

def import_script(name,alias):
    spec=importlib.util.spec_from_file_location(alias,pathlib.Path(__file__).with_name(name+'.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
at=import_script('attrlist-test','at');st=import_script('streams-test','st');lr=import_script('large-runs-test','lr')
def phys(runs,off,n,cluster):
    for v,l,count in runs:
        start=v*cluster;end=(v+count)*cluster
        if start<=off and off+n<=end:
            assert l>=0;return l*cluster+off-start
    raise ValueError(f'not mapped {off}')
def pairs(a):
    raw=a[at.u16(a,32):];result=[];v=at.u64(a,16);lcn=0;pos=0
    while raw[pos]:
        tag=raw[pos];pos+=1;nb=tag&15;ob=tag>>4
        n=int.from_bytes(raw[pos:pos+nb],'little');pos+=nb
        if ob:lcn+=int.from_bytes(raw[pos:pos+ob],'little',signed=True);l=lcn
        else:l=-1
        pos+=ob;result.append((v,l,n));v+=n
    return result

def extent(a,begin,end,runlist,base):
    flags=at.u16(a,12);name=bytes(a[at.u16(a,10):at.u16(a,10)+2*a[9]])
    header=72 if base and flags&0x8001 else 64;runoff=(header+len(name)+7)&~7
    enc=at.native_pairs(runlist,begin,end);length=(runoff+len(enc)+7)&~7
    b=bytearray(length);b[:header]=a[:header];b[header:header+len(name)]=name;b[runoff:runoff+len(enc)]=enc
    at.p32(b,4,length);at.p16(b,10,header);at.p64(b,16,begin);at.p64(b,24,end);at.p16(b,32,runoff)
    if not base:
        at.p16(b,14,0);at.p16(b,34,0)
        for off in (40,48,56):at.p64(b,off,0)
    return b

def entry(a,num,seq):
    name=bytes(a[at.u16(a,10):at.u16(a,10)+2*a[9]]) if a[9] else b'';n=(26+len(name)+7)&~7;e=bytearray(n)
    at.p32(e,0,at.u32(a,0));at.p16(e,4,n);e[6]=a[9];e[7]=26;at.p64(e,8,at.u64(a,16) if a[8] else 0);at.p64(e,16,num|(seq<<48));at.p16(e,24,at.u16(a,14));e[26:26+len(name)]=name;return e

def split(seed,out,file,name,cut,mode,nonresident=False):
    raw=bytearray(seed.read_bytes());cluster=at.u16(raw,11)*raw[13];code=struct.unpack_from('<b',raw,64)[0];rs=(1<<-code) if code<0 else code*cluster
    mft_text=vm.run('ntfscluster','-I','0',seed,capture_output=True,text=True).stdout;mft=lr.runs_text(mft_text,0x80);bitmap=lr.runs_text(mft_text,0xb0)
    mft0=at.decoded(raw,phys(mft,0,rs,cluster),rs);mftdata=next(a for a in at.attrs(mft0) if at.u32(a,0)==0x80);count=at.u64(mftdata,56)//rs
    num=int(re.search(r'Dumping Inode (\d+)',vm.run('ntfsinfo','-F',file,seed,capture_output=True,text=True).stdout)[1]);loc=phys(mft,num*rs,rs,cluster);base=at.decoded(raw,loc,rs);seq=at.u16(base,16);attrs=list(at.attrs(base));a=st.named(attrs,name)
    ex=next(i for i in range(24,count) if not raw[phys(bitmap,i//8,1,cluster)]&(1<<(i%8)))
    xloc=phys(mft,ex*rs,rs,cluster);xseq=(at.u16(raw,xloc+16)+1)&65535 or 1
    runlist=pairs(a);end=at.u64(a,24);assert 0<cut<end
    first=extent(a,0,cut-1,runlist,True)
    if mode=='bad-map-overlap':
        # Continuation physically aliases the first segment; VCN headers and
        # name/ref remain format-correct. Allocation proof must reject get.
        original=runlist[0][1];runlist=[(cut,original,end-cut+1)]
    rest=extent(a,cut,end,runlist,False);xentry=entry(rest,ex,xseq)
    if mode=='bad-sequence':at.p64(xentry,16,ex|(((xseq+1)&65535 or 1)<<48))
    if mode=='bad-name':xentry[26:34]='blop'.encode('utf-16-le')
    if mode=='bad-vcn':at.p64(xentry,8,cut+1)
    new=[];listing=b''
    for x in attrs:
        if x is a:
            new.append(first)
            if mode!='omitted-base':listing+=entry(first,num,seq)
            listing+=xentry
        else:new.append(x);listing+=entry(x,num,seq)
    ident=at.u16(base,40);at.p16(base,40,ident+1)
    if nonresident:
        assert cluster==4096;lc=at.allocate_cluster(raw,seed);raw[lc*cluster:(lc+1)*cluster]=listing+bytes(cluster-len(listing));new.insert(1,at.nonresident_list(listing,ident,lc))
    else:new.insert(1,at.listattr(listing,ident))
    raw[loc:loc+rs]=at.install(base,new)
    x=bytearray(rs);x[:at.u16(base,20)]=base[:at.u16(base,20)];at.p16(x,16,xseq);at.p16(x,18,0);at.p16(x,22,1);at.p64(x,32,num|(seq<<48));at.p16(x,40,1);at.p32(x,44,ex)
    raw[xloc:xloc+rs]=at.install(x,[rest]);raw[phys(bitmap,ex//8,1,cluster)]|=1<<(ex%8)
    vm.exclusive(out,data=raw);print(mode, 'split',name, 'at VCN',cut,'base',num,'extension',ex)
def prep(d,cluster,compressed=False):
    d.mkdir();p=d/'volume.img';vm.exclusive(p,size=32*1024**2)
    vm.run('mkntfs','-F','-Q',*(['-C'] if compressed else []),'-s','512','-c',str(cluster),p)
    log=d/'prepare.log';vm.qemu(vm.initramfs('attrlist-prepare',d),[p],log,writable=True);assert 'ATTRLIST_PREP=PASS' in log.read_text()
    return p

def main():
    vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='listed-streams-',dir=vm.TMP) as path:
        d=pathlib.Path(path);plain=prep(d/'plain',4096);blob=bytes((i*37+(i>>9)+13)%251 for i in range(42000));st.put(plain,d,'/data.bin',None,b'base');st.put(plain,d,'/data.bin','blob',blob)
        sparse=d/'sparse-seed.img';st.make_sparse(plain,sparse);sparsedata=blob[:4096]+bytes(4096)+blob[8192:]
        comp=prep(d/'compressed',1024,True);st.put(comp,d,'/compressed.bin',None,b'base');st.put(comp,d,'/compressed.bin','zip',b'A'*60000)
        paths=[]
        for seed,file,name,cut,mode,nr,expected in [(plain,'/data.bin','blob',4,'plain',False,blob),(sparse,'/data.bin','blob',4,'sparse',True,sparsedata),(comp,'/compressed.bin','zip',16,'compressed',False,b'A'*60000)]:
            p=d/(mode+'.img');split(seed,p,file,name,cut,mode,nr);assert vm.run('ntfscat','-n',name,p,file,capture_output=True).stdout==expected;paths.append(p)
        for mode in ('bad-sequence','bad-name','bad-vcn','omitted-base','bad-map-overlap'):
            p=d/(mode+'.img');split(plain,p,'/data.bin','blob',4,mode);paths.append(p)
        before=[vm.sha(p) for p in paths];log=d/'guest.log';vm.qemu(vm.initramfs('streams-listed',d),paths,log)
        assert 'LISTED_STREAM_GUEST=PASS' in log.read_text();assert [vm.sha(p) for p in paths]==before;vm.persist(log,'streams-listed')
if __name__=='__main__':main()
