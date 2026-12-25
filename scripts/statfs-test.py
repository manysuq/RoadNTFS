#!/usr/bin/env python3
"""Independent raw BPB/MFT runlist/bitmap oracle; all images disposable."""
import argparse,pathlib,tempfile,struct,importlib.util,re
import run as vm
spec=importlib.util.spec_from_file_location('at',pathlib.Path(__file__).with_name('attrlist-test.py'));at=importlib.util.module_from_spec(spec);spec.loader.exec_module(at)
spec=importlib.util.spec_from_file_location('ml',pathlib.Path(__file__).with_name('mftlist-test.py'));ml=importlib.util.module_from_spec(spec);spec.loader.exec_module(ml)
def read_at(f,off,n):f.seek(off);data=f.read(n);assert len(data)==n;return data
def write_at(f,off,data):f.seek(off);assert f.write(data)==len(data)
def runlist(a,cluster):
    assert a[8]==1 and at.u64(a,16)==0
    data=a[at.u16(a,32):];atp=0;logical=0;lcn=0;out=[]
    while data[atp]:
        tag=data[atp];atp+=1;nb=tag&15;ob=tag>>4
        n=int.from_bytes(data[atp:atp+nb],'little');atp+=nb;assert n and ob
        lcn+=int.from_bytes(data[atp:atp+ob],'little',signed=True);atp+=ob;assert lcn>=0
        out.append((logical,lcn*cluster,n*cluster));logical+=n*cluster
    return out

def physical(runs,off,n):
    for logical,disk,length in runs:
        if logical<=off and off+n<=logical+length:return disk+off-logical
    raise ValueError(f'not contiguous {off} {n}')
def read_runs(f,runs,off,n):
    data=bytearray()
    for logical,disk,length in runs:
        end=logical+length
        if off>=end:continue
        assert off>=logical
        take=min(n,end-off);data+=read_at(f,disk+off-logical,take);off+=take;n-=take
        if not n:return data
    raise ValueError('truncated runlist')
def attr(rec,typ):
    a=[a for a in at.attrs(rec) if at.u32(a,0)==typ and not a[9]];assert len(a)==1;return a[0]
def header(f):
    b=read_at(f,0,512);sector=at.u16(b,11);cluster=sector*b[13];blocks=at.u64(b,40)*sector//cluster
    code=struct.unpack_from('<b',b,64)[0];rs=(1<<-code) if code<0 else code*cluster;mft=at.u64(b,48)*cluster;mirror=at.u64(b,56)*cluster
    rec=at.decoded(read_at(f,mft,rs),0,rs);d=attr(rec,0x80);records=at.u64(d,56)//rs;mft_runs=runlist(d,cluster)
    return cluster,blocks,records,rs,mft_runs,mirror,at.u64(b,72)
def record(f,h,num):
    c,b,n,rs,runs,mirror,serial=h;return at.decoded(read_runs(f,runs,num*rs,rs),0,rs)
def bitmap(f,h,num,typ,bits):
    a=attr(record(f,h,num),typ);required=(bits+7)//8
    if not a[8]:data=bytes(a[at.u16(a,20):at.u16(a,20)+required]);assert len(data)==required and at.u32(a,16)>=required
    else:assert at.u64(a,56)>=required;data=read_runs(f,runlist(a,h[0]),0,required)
    whole,tail=divmod(bits,8);used=sum(x.bit_count() for x in data[:whole]);used+=(data[whole]&((1<<tail)-1)).bit_count() if tail else 0
    return bits-used

def oracle(path):
    with path.open('rb') as f:
        h=header(f);c,blocks,records,_,_,_,serial=h
        return dict(bsize=c,frsize=c,blocks=blocks,free=bitmap(f,h,6,0x80,blocks),avail=bitmap(f,h,6,0x80,blocks),files=records,ffree=bitmap(f,h,0,0xb0,records),namelen=255,fsidlo=serial&0xffffffff,fsidhi=serial>>32)
def flip_padding(seed,out):
    vm.clone(seed,out)
    with out.open('r+b') as f:
        h=header(f);bits=h[1];assert bits%8;rec=record(f,h,6);a=attr(rec,0x80);off=physical(runlist(a,h[0]),bits//8,1);old=read_at(f,off,1)[0];write_at(f,off,bytes([old^(1<<(bits%8))]))
    assert oracle(seed)==oracle(out)
def truncate_bitmap(seed,out,num,typ):
    vm.clone(seed,out)
    with out.open('r+b') as f:
        h=header(f);bits=h[1] if num==6 else h[2];rec=record(f,h,num);attrs=list(at.attrs(rec));a=next(a for a in attrs if at.u32(a,0)==typ and not a[9]);short=(bits+7)//8-1
        if a[8]:at.p64(a,48,short);at.p64(a,56,short)
        else:at.p32(a,16,short)
        sealed=at.install(rec,attrs);write_at(f,physical(h[4],num*h[3],h[3]),sealed)
        if num==0:write_at(f,h[5],sealed)
def report(log,expected):
    seen={};native=[]
    for line in log.read_text().splitlines():
        if not line.startswith('STATFS driver='):continue
        a=dict(x.split('=',1) for x in line.split()[1:]);name=a.pop('driver');dev=a.pop('dev');phase=a.pop('phase');vals={k:int(v) for k,v in a.items()}
        if name=='rustntfs':
            target=expected.get((dev,phase),expected.get(dev));assert vals==target,(vals,target,dev,phase);seen[(dev,phase)]=vals
        else:
            target=expected.get((dev,phase),expected.get(dev));assert all(vals[k]==target[k] for k in ('bsize','frsize','blocks','free','avail','namelen','fsidlo','fsidhi')),(vals,target)
            native.append((dev,phase,vals));print('STOCK_STATFS',dev,phase,vals)
    assert seen;print('Raw bitmap oracle exact for',len(seen),'Rust statfs reports')
    return native

def geometry(d,sector,cluster,size):
    d.mkdir();p=d/'volume.img';vm.exclusive(p,size=size)
    vm.run('mkntfs','-F','-Q','-s',str(sector),'-c',str(cluster),p);vm.run('ntfscp','-f',p,vm.IMAGES/'large.bin','/large.bin')
    raw=oracle(p);before=vm.sha(p);log=d/'guest.log';vm.qemu(vm.initramfs('statfs-geometry',d),[p],log,logical_sector=sector)
    assert 'STATFS_GUEST=PASS' in log.read_text() and vm.sha(p)==before;report(log,{'/dev/vda':raw});vm.persist(log,'statfs-geometry');print('GEOMETRY_ORACLE',sector,cluster,raw)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--skip-rw',action='store_true');args=ap.parse_args()
    vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple();vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='statfs-',dir=vm.TMP) as path:
        d=pathlib.Path(path);good=vm.IMAGES/'good.img';padding=d/'padding.img';flip_padding(good,padding)
        second=d/'second.img';vm.format_image(second,64*1024**2);vm.run('ntfscp','-f',second,vm.IMAGES/'large.bin','/large.bin');vm.run('ntfscp','-f',second,vm.IMAGES/'hello.txt','/hello.txt')
        for i in range(20):vm.run('ntfscp','-f',second,vm.IMAGES/'hello.txt',f'/entry-{i}')
        shortvol=d/'short-volume-bitmap.img';truncate_bitmap(good,shortvol,6,0x80)
        shortmft=d/'short-mft-bitmap.img';truncate_bitmap(good,shortmft,0,0xb0)
        listed=d/'listed-mft.img';ml.build(good,listed,'resident')
        paths=[good,padding,second,shortvol,shortmft,listed];before=[vm.sha(p) for p in paths];expected={f'/dev/vd{chr(97+i)}':oracle(p) for i,p in enumerate(paths[:3])}
        log=d/'guest.log';vm.qemu(vm.initramfs('statfs',d),paths,log);assert 'STATFS_GUEST=PASS' in log.read_text();assert [vm.sha(p) for p in paths]==before;report(log,expected);vm.persist(log,'statfs');print('ORACLES',expected)
        geometry(d/'small-cluster',512,512,512*1024**2) # 131072 bitmap bytes exceeds the 64KiB scan window
        geometry(d/'large-sector',4096,4096,64*1024**2)
        if not args.skip_rw:
            vm.complex_images();prep=d/'rw-prep';prep.mkdir();seed=vm.clone(vm.IMAGES/'complex.img',prep/'volume.img');log=prep/'guest.log';vm.qemu(vm.initramfs('ns-prep',prep),[seed],log,writable=True);assert 'NS_PREP=PASS' in log.read_text()
            raw=oracle(seed);rw=d/'rw';rw.mkdir();clone=vm.clone(seed,rw/'volume.img');log=rw/'guest.log';vm.qemu(vm.initramfs('statfs-rw',rw),[clone],log,writable=True);assert 'STATFS_GUEST=PASS' in log.read_text();assert oracle(clone)==raw
            changed=raw.copy();changed['ffree']-=1;report(log,{'/dev/vda':raw,('/dev/vda','after-create'):changed});vm.persist(log,'statfs-rw')
if __name__=='__main__':main()
