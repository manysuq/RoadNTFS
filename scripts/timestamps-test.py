#!/usr/bin/env python3
"""Independent raw SI timestamp oracle (not stale FILE_NAME), real statx/lstat."""
import pathlib,tempfile,struct,importlib.util,re,statistics,collections
import run as vm
def load(name):
    s=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
sf=load('statfs-test');at=sf.at;dl=load('dirlist-test')
EPOCH=11644473600;HZ=10000000;MAX=(1<<63)-1
ATIME=0x20;MTIME=0x40;CTIME=0x80;BTIME=0x800
# statx bit order above from Linux UAPI, SI on-disk order birth/mtime/ctime/atime.
# Parent directory/file lookup only identifies inode number; raw SI oracle independently reads attr.
def inode(p,path):
    if path=='/':return 5
    result=vm.run('ntfsinfo','-F',path,p,capture_output=True,text=True);m=re.search(r'Dumping Inode (\d+)',result.stdout);assert m,(p,path,result.stdout,result.stderr);return int(m[1])
def raw_times(p,path,source=None):
    with p.open('rb') as f:
        h=sf.header(f);r=sf.record(f,h,inode(source or p,path));attrs=[a for a in at.attrs(r) if at.u32(a,0)==0x10]
        if len(attrs)!=1 or attrs[0][8] or attrs[0][9] or at.u16(attrs[0],12) or at.u32(attrs[0],16)<48:return [None]*4
        a=attrs[0];off=at.u16(a,20);raw=struct.unpack_from('<QQQQ',a,off)
        return [(t//HZ-EPOCH,(t%HZ)*100) if t<=MAX else None for t in raw]
def edit(path,file,op):
    n=inode(path,file)
    with path.open('r+b') as f:
        h=sf.header(f);r=sf.record(f,h,n);attrs=list(at.attrs(r));si=next(a for a in attrs if at.u32(a,0)==0x10);op(r,attrs,si)
        sf.write_at(f,sf.physical(h[4],n*h[3],h[3]),at.install(r,attrs))
def ticks(sec,nsec=0):assert nsec%100==0;return (sec+EPOCH)*HZ+nsec//100
def set_times(vals):
    def op(r,attrs,si):struct.pack_into('<QQQQ',si,at.u16(si,20),*vals)
    return op
def parse(log,expect):
    samples=collections.defaultdict(dict);sums=set();counts=collections.Counter();native_differences=[]
    for line in log.read_text().splitlines():
        if line.startswith('TIME_BENCH '):
            info=dict(x.split('=',1) for x in line.split()[1:]);samples[(info['driver'],info['cache'])][int(info['rep'])]=float(info['ms']);sums.add(info['size_sum'])
        if not line.startswith('STAT_TIME '):continue
        a=dict(x.split('=',1) for x in line.split()[1:]);fs=a['fs'];dev=a['dev'];path=a['path'];mask=int(a['mask'],16);vals=expect[(dev,path)];counts[fs]+=1
        for key,want,bit in zip(('bt','mt','ct','at'),vals,(BTIME,MTIME,CTIME,ATIME)):
            got=tuple(map(int,a[key].split(':')))
            if fs=='rustntfs':
                assert bool(mask&bit)==(want is not None),(dev,path,key,mask,want)
                assert got==(want if want is not None else (0,0)),(dev,path,key,got,want)
            else:
                if mask&bit and want is not None and got!=want:native_differences.append((dev,path,key,got,want))
                if key!='bt':assert mask&bit,(dev,path,key,mask)
    assert counts['rustntfs']==26 and counts['ntfs3']==22,counts
    print('RAW_TIMESTAMP_ORACLE',dict(counts),'Rust exact; native differences:',native_differences)
    # Native 7.3.8 truncates fractional pre-1970 seconds toward zero and
    # exports the negative remainder as unsigned nanoseconds. Accept only
    # that precise independently identified divergence on our crafted dates.
    for dev,path,key,got,want in native_differences:
        assert dev=='/dev/vdb' and want[0]<0 and want[1]>0 and got==(want[0]+1,(want[1]-1000000000)&0xffffffff),(dev,path,key,got,want)
    assert len(samples)==4 and all(set(x)=={0,1,2} for x in samples.values()) and len(sums)==1
    for cache in ('cold','warm'):
        r=[samples[('rustntfs',cache)][i] for i in range(3)];n=[samples[('ntfs3',cache)][i] for i in range(3)]
        print(f'STATX_BENCH {cache} Rust {statistics.median(r):.3f} ms {r}; stock {statistics.median(n):.3f} ms {n}')
def main():
    vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple();vm.complex_images();vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='timestamps-',dir=vm.TMP) as path:
        d=pathlib.Path(path);good=vm.IMAGES/'good.img';complex=vm.IMAGES/'complex.img';craft=vm.clone(good,d/'crafted.img')
        # Distinct clocks incl pre-1970 fractional second and exact epoch.
        edit(craft,'/hello.txt',set_times([ticks(-631152000,100),ticks(-1,999999900),ticks(1600000000,123456700),ticks(0,0)]))
        edit(craft,'/large.bin',set_times([ticks(-11644473600),MAX,ticks(2147483648,999999900),ticks(-2208988800,500000000)]))
        prep=d/'link';prep.mkdir();links=vm.clone(good,prep/'volume.img');log=prep/'prepare.log';vm.qemu(vm.initramfs('link-prepare',prep),[links],log,writable=True);assert 'LINK_PREP=PASS' in log.read_text()
        bad=vm.clone(good,d/'bad-time.img');edit(bad,'/hello.txt',set_times([1<<63,ticks(0),MAX+1,ticks(123456,100)]))
        edit(bad,'/large.bin',lambda r,attrs,si:attrs.remove(si))
        def duplicate(r,attrs,si):
            x=bytearray(si);at.p16(x,14,at.u16(r,40));at.p16(r,40,at.u16(r,40)+1);attrs.insert(1,x)
        edit(bad,'/Привет.txt',duplicate)
        listed=d/'listed-root.img';dl.build(complex,listed,'root')
        paths=[good,craft,complex,links,bad,listed];before=[vm.sha(p) for p in paths]
        regular=['/mnt','/mnt/hello.txt','/mnt/large.bin','/mnt/Привет.txt'];dirs=['/mnt','/mnt/docs','/mnt/docs/子目录','/mnt/wide','/mnt/wide/entry-179-long-name.txt','/mnt/docs/Grüße.txt'];symlinks=['/mnt/link','/mnt/unicode-link']
        expect={}
        for i,(p,names) in enumerate(zip(paths,[regular,regular,dirs,symlinks,regular,dirs])):
            for name in names:expect[(f'/dev/vd{chr(97+i)}',name)]=raw_times(p,name.removeprefix('/mnt') or '/',good if i in (1,4) else complex if i==5 else p)
        log=d/'guest.log';vm.qemu(vm.initramfs('timestamps',d),paths,log);assert 'TIMES_GUEST=PASS' in log.read_text() and [vm.sha(p) for p in paths]==before;parse(log,expect);vm.persist(log,'timestamps')
if __name__=='__main__':main()
