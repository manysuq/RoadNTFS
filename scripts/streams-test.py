#!/usr/bin/env python3
"""Native named DATA fixtures, independent ntfscat byte oracle, malformed clones."""
import tempfile,pathlib,re,struct,importlib.util
import run as vm
spec=importlib.util.spec_from_file_location('at',pathlib.Path(__file__).with_name('attrlist-test.py'))
at=importlib.util.module_from_spec(spec);spec.loader.exec_module(at)
B=4096
def put(p,d,file,name,data):
    with tempfile.NamedTemporaryFile(dir=d) as f:
        f.write(data);f.flush();args=['ntfscp','-f']
        if name is not None:args+=['-N',name]
        vm.run(*args,p,f.name,file)
        args=['ntfscat']
        if name is not None:args+=['-n',name]
        assert vm.run(*args,p,file,capture_output=True).stdout==data,(file,name)
def attr_name(a):return bytes(a[at.u16(a,10):at.u16(a,10)+a[9]*2]).decode('utf-16-le') if a[9] else ''
def change(seed,out,file,op):
    raw=bytearray(seed.read_bytes());n=int(re.search(r'Dumping Inode (\d+)',vm.run('ntfsinfo','-F',file,seed,capture_output=True,text=True).stdout)[1]);rs=2**-struct.unpack_from('<b',raw,64)[0];loc=at.u64(raw,48)*B+n*rs
    record=at.decoded(raw,loc,rs);attrs=list(at.attrs(record));op(raw,attrs);raw[loc:loc+rs]=at.install(record,attrs);vm.exclusive(out,data=raw)
def named(attrs,name):return next(a for a in attrs if at.u32(a,0)==0x80 and attr_name(a)==name)
def make_sparse(seed,out):
    def op(raw,attrs):
        a=named(attrs,'blob');off=at.u16(a,32);rawpairs=a[off:];tag=rawpairs[0];nb=tag&15;ob=tag>>4
        count=int.from_bytes(rawpairs[1:1+nb],'little');lcn=int.from_bytes(rawpairs[1+nb:1+nb+ob],'little',signed=True)
        assert rawpairs[1+nb+ob]==0 and count>=3
        pairs=at.native_pairs([(0,lcn,1),(1,-1,1),(2,lcn+2,count-2)],0,count-1)
        name=a[at.u16(a,10):at.u16(a,10)+2*a[9]];start=(72+len(name)+7)&~7;length=(start+len(pairs)+7)&~7
        b=bytearray(length);b[:64]=a[:64];at.p32(b,4,length);at.p16(b,10,72);at.p16(b,12,0x8000);at.p16(b,32,start);at.p16(b,34,4);at.p64(b,64,(count-1)*B);b[72:72+len(name)]=name;b[start:start+len(pairs)]=pairs;attrs[attrs.index(a)]=b
        bmp=vm.run('ntfscluster','-I','6',seed,capture_output=True,text=True).stdout
        blcn=int(re.search(r'0x80 - non-resident[\s\S]*?^\s*0\s+(\d+)\s+\d+\s*$',bmp,re.M)[1]);gone=lcn+1
        atb=blcn*B+gone//8;assert raw[atb]&(1<<(gone%8));raw[atb]&=~(1<<(gone%8))
    change(seed,out,'/data.bin',op)
def main():
    vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='streams-',dir=vm.TMP) as path:
        d=pathlib.Path(path);p=d/'plain.img';vm.format_image(p,32*1024**2)
        for file in ('/note.bin','/data.bin','/longname.bin','/plain.txt','/literal:colon.txt','/listed.bin','/boundary.bin'):put(p,d,file,None,b'base')
        for name,data in [('Meta',b'hello'),('Beta',b'beta'),('Привет.标签',b'unicode'),('empty',b'')]:put(p,d,'/note.bin',name,data)
        for i in range(10):put(p,d,'/listed.bin',f'stream-{i}',bytes([i])*200)
        assert '$ATTRIBUTE_LIST' in vm.run('ntfsinfo','-F','/listed.bin',p,capture_output=True,text=True).stdout
        blob=bytes((i*37+(i>>9)+13)%251 for i in range(42000));put(p,d,'/data.bin','blob',blob);put(p,d,'/data.bin','huge',b'H'*70000);put(p,d,'/longname.bin','x'*130,b'long');put(p,d,'/boundary.bin','n'*119,b'B'*65536)
        comp=d/'compressed.img';vm.exclusive(comp,size=32*1024**2);vm.run('mkntfs','-F','-Q','-C','-s','512','-c','4096',comp);put(comp,d,'/compressed.bin',None,b'base');put(comp,d,'/compressed.bin','zip',b'A'*60000)
        info=vm.run('ntfsinfo','-F','/compressed.bin',comp,capture_output=True,text=True).stdout;assert 'Compression unit:' in info and "'zip'" in info
        sparse=d/'sparse.img';make_sparse(p,sparse);assert vm.run('ntfscat','-n','blob',sparse,'/data.bin',capture_output=True).stdout==blob[:4096]+bytes(4096)+blob[8192:]
        duplicate=d/'duplicate.img';change(p,duplicate,'/note.bin',lambda raw,attrs: named(attrs,'Beta').__setitem__(slice(at.u16(named(attrs,'Beta'),10),at.u16(named(attrs,'Beta'),10)+8),'Meta'.encode('utf-16-le')))
        invalid=d/'invalid-utf16.img';change(p,invalid,'/note.bin',lambda raw,attrs:at.p16(named(attrs,'Meta'),at.u16(named(attrs,'Meta'),10),0xd800))
        overlap=d/'name-overlap.img';change(p,overlap,'/note.bin',lambda raw,attrs:at.p16(named(attrs,'Meta'),20,at.u16(named(attrs,'Meta'),10)))
        tail=d/'init-tail.img';change(p,tail,'/data.bin',lambda raw,attrs:at.p64(named(attrs,'blob'),56,8193))
        assert vm.run('ntfscat','-n','blob',tail,'/data.bin',capture_output=True).stdout==blob[:8193]+bytes(42000-8193)
        alloc=d/'bad-alloc.img';change(p,alloc,'/data.bin',lambda raw,attrs:at.p64(named(attrs,'blob'),40,at.u64(named(attrs,'blob'),40)+4096))
        paths=[p,comp,sparse,duplicate,invalid,overlap,tail,alloc];before=[vm.sha(x) for x in paths];log=d/'guest.log';vm.qemu(vm.initramfs('streams',d),paths,log)
        assert 'STREAM_GUEST=PASS' in log.read_text();assert [vm.sha(x) for x in paths]==before;vm.persist(log,'streams')
        rw=d/'rw';rw.mkdir();clone=vm.clone(p,rw/'volume.img');log=rw/'guest.log';vm.qemu(vm.initramfs('streams-rw',rw),[clone],log,writable=True)
        assert 'STREAM_GUEST=PASS' in log.read_text() and vm.sha(clone)==before[0];vm.persist(log,'streams-rw')
if __name__=='__main__':main()
