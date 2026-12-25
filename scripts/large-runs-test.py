#!/usr/bin/env python3
"""Large mapping-pairs matrix: native regular seed, safe synthetic relayout.
Existing allocated clusters are reordered, extents occupy native free MFT records;
real native ntfscat and stock ntfs3 validate all valid cases, no real devices.
"""
import tempfile,pathlib,re,struct,importlib.util,hashlib,argparse,statistics,collections
import run as vm
spec=importlib.util.spec_from_file_location('at',pathlib.Path(__file__).with_name('attrlist-test.py'))
at=importlib.util.module_from_spec(spec);spec.loader.exec_module(at)
B=4096;N=4200;SIZE=B*N
def runs_text(text,kind):
    m=re.search(rf'0x{kind:x} - non-resident\s+VCN\s+LCN\s+Length\n((?:\s*\d+\s+-?\d+\s+\d+\s*\n)+)',text)
    assert m, (kind,text)
    return [tuple(map(int,x)) for x in re.findall(r'^\s*(\d+)\s+(-?\d+)\s+(\d+)\s*$',m[1],re.M)]
def physical(runs,off,n=1):
    for v,l,count in runs:
        start=v*B;end=(v+count)*B
        if start<=off and off+n<=end:
            assert l>=0
            return l*B+off-start
    raise ValueError(f'not mapped: {off}')
def read_relayout(seed,out,baseline,raw):
    vm.clone(seed,out)
    # Only changed 1 MiB chunks written; preserve sparse/reflink storage.
    with out.open('r+b') as f:
        for off in range(0,len(raw),1024**2):
            end=min(len(raw),off+1024**2)
            if raw[off:end]!=baseline[off:end]:f.seek(off);f.write(raw[off:end])
def attr_extent(template,begin,end,pairs,base,sparse,used):
    header=72 if base and sparse else 64
    a=bytearray(template[:64])+bytes(header-64)
    encoded=at.native_pairs(pairs,begin,end)
    length=(header+len(encoded)+7)&~7;a+=bytes(length-header);a[header:header+len(encoded)]=encoded
    at.p32(a,4,length);at.p64(a,16,begin);at.p64(a,24,end);at.p16(a,32,header)
    at.p16(a,12,0x8000 if sparse else 0);at.p16(a,34,4 if base and sparse else 0)
    if base:
        at.p64(a,40,SIZE);at.p64(a,48,SIZE);at.p64(a,56,SIZE)
        if sparse:at.p64(a,64,used*B)
    else:
        for off in (40,48,56):at.p64(a,off,0)
        at.p16(a,14,0)
    return a
def build(seed,out,payload,mode):
    baseline=seed.read_bytes();raw=bytearray(baseline)
    mft_text=vm.run('ntfscluster','-I','0',seed,capture_output=True,text=True).stdout
    mft=runs_text(mft_text,0x80);mftbmp=runs_text(mft_text,0xb0)
    rs=2**-struct.unpack_from('<b',raw,64)[0];assert rs==1024
    mft0=at.decoded(raw,physical(mft,0,rs),rs);mftdata=next(a for a in at.attrs(mft0) if at.u32(a,0)==0x80)
    records=at.u64(mftdata,56)//rs
    number=int(re.search(r'Dumping Inode (\d+)',vm.run('ntfsinfo','-F','/heavy.bin',seed,capture_output=True,text=True).stdout)[1]);loc=physical(mft,number*rs,rs)
    record=at.decoded(raw,loc,rs);seq=at.u16(record,16);attrs=list(at.attrs(record));template=next(a for a in attrs if at.u32(a,0)==0x80)
    file_runs=runs_text(vm.run('ntfscluster','-F','/heavy.bin',seed,capture_output=True,text=True).stdout,0x80)
    lcns=[l+i for v,l,count in file_runs for i in range(count)];assert len(lcns)==N and all(l>=0 for l in lcns)
    sparse=mode=='sparse';split={'middle':80,'single':80,'listed':1500,'sparse':1600,'max':4095,'over':4200,'bad-vcn':1500,'bad-overlap':1500}[mode]
    if sparse:
        kept=[lcns[i] for i in range(0,split,2)][::-1]
        desired=[kept[i//2] if i%2==0 else -1 for i in range(split)]+lcns[split:]
        bitmap=runs_text(vm.run('ntfscluster','-I','6',seed,capture_output=True,text=True).stdout,0x80)
        for i in range(1,split,2):
            l=lcns[i];byte=physical(bitmap,l//8);assert raw[byte]&(1<<(l%8));raw[byte]&=~(1<<(l%8))
        si=next(a for a in attrs if at.u32(a,0)==0x10);off=at.u16(si,20)+32;at.p32(si,off,at.u32(si,off)|0x200)
        for a in attrs:
            if at.u32(a,0)==0x30:at.p64(a,at.u16(a,20)+40,(N-split//2)*B)
    elif mode=='middle':desired=lcns[:1024]+lcns[1024:1024+split][::-1]+lcns[1024+split:]
    else:desired=lcns[:split][::-1]+lcns[split:]
    # Reorder data into the selected physical clusters. Holes retain stale
    # backing bytes but are no longer in the data mapping or allocated bitmap.
    for v,l in enumerate(desired):
        if l>=0:raw[l*B:(l+1)*B]=payload[v*B:(v+1)*B]
    pairs=[]
    for v,l in enumerate(desired):
        if (mode=='middle' or v>=split) and pairs and pairs[-1][1]>=0 and pairs[-1][1]+pairs[-1][2]==l:
            pv,pl,n=pairs[-1];pairs[-1]=(pv,pl,n+1)
        else:pairs.append((v,l,1))
    if mode=='bad-overlap':v,l,n=pairs[-1];pairs[-1]=(v,pairs[0][1],n)
    count=len(pairs);used=sum(n for v,l,n in pairs if l>=0)
    print(mode, 'mapping pairs',count, 'physical allocated',used)
    assert count>32
    other=[a for a in attrs if at.u32(a,0)!=0x80]
    if mode in ('single','middle'):
        raw[loc:loc+rs]=at.install(record,other+[attr_extent(template,0,N-1,pairs,True,False,used)])
    else:
        # Base has 80 pairs, extensions up to 240. Each extent uses fresh
        # MFT record and sequence, bitmap bit, and restarts LCN delta.
        cuts=[0,80]+list(range(320,count,240))+[count]
        ranges=[]
        for lo,hi in zip(cuts,cuts[1:]):ranges.append((pairs[lo][0],pairs[hi-1][0]+pairs[hi-1][2]-1))
        assert len(ranges)>2
        ex=[]
        for i in range(24,records):
            byte=physical(mftbmp,i//8)
            if raw[byte]&(1<<(i%8))==0:
                xloc=physical(mft,i*rs,rs);exseq=(at.u16(raw,xloc+16)+1)&65535 or 1
                ex.append((i,xloc,exseq,byte));raw[byte]|=1<<(i%8)
                if len(ex)==len(ranges)-1:break
        assert len(ex)==len(ranges)-1,(records,len(ex),len(ranges))
        first=attr_extent(template,*ranges[0],pairs,True,sparse,used)
        listing=b''.join(at.entry(a,number,seq) for a in other)+at.entry(first,number,seq)
        for index,((start,end),(i,xloc,xseq,_)) in enumerate(zip(ranges[1:],ex)):
            a=attr_extent(template,start,end,pairs,False,sparse,used);entry=at.entry(a,i,xseq,start)
            if mode=='bad-vcn' and index==len(ex)-1:at.p64(entry,8,start+1)
            listing+=entry
            x=bytearray(rs);x[:at.u16(record,20)]=record[:at.u16(record,20)]
            at.p16(x,16,xseq);at.p16(x,18,0);at.p16(x,22,1);at.p64(x,32,number|(seq<<48));at.p16(x,40,1);at.p32(x,44,i)
            raw[xloc:xloc+rs]=at.install(x,[a])
        ident=at.u16(record,40);at.p16(record,40,ident+1)
        lcn=at.allocate_cluster(raw,seed);assert len(listing)<=B;raw[lcn*B:(lcn+1)*B]=listing+bytes(B-len(listing))
        other.insert(1,at.nonresident_list(listing,ident,lcn));raw[loc:loc+rs]=at.install(record,other+[first])
    read_relayout(seed,out,baseline,raw)
    return count

def bench(d,paths):
    sub=d/'bench';sub.mkdir();before=[vm.sha(p) for p in paths];log=sub/'guest.log'
    vm.qemu(vm.initramfs('large-runs-bench',sub),paths,log)
    assert 'LARGE_RUN_BENCH=PASS' in log.read_text();assert [vm.sha(p) for p in paths]==before
    samples=collections.defaultdict(dict);sums=collections.defaultdict(set)
    for line in log.read_text().splitlines():
        if line.startswith('LARGE_BENCH '):
            info=dict(x.split('=',1) for x in line.split()[1:]);key=(info['dataset'],info['workload'],info['cache'],info['driver']);rep=int(info['rep']);assert rep not in samples[key];samples[key][rep]=float(info['ms']);sums[(info['dataset'],info['workload'])].add((info['sum'],info['units']))
    assert len(samples)==24 and all(set(x)=={0,1,2} for x in samples.values()) and all(len(x)==1 for x in sums.values())
    for ds in ('81-runs','4096-runs'):
        for work in ('seq128K','random4K','mmap-page-touch'):
            for cache in ('cold','warm'):
                rust=[samples[(ds,work,cache,'rustntfs')][i] for i in range(3)];stock=[samples[(ds,work,cache,'ntfs3')][i] for i in range(3)]
                rm,sm=statistics.median(rust),statistics.median(stock)
                print(f'BENCH_SUMMARY {ds} {work} {cache}: Rust {rm:.3f}ms {rust}; stock {sm:.3f}ms {stock}; stock/Rust={sm/rm:.3f}x')
    vm.persist(log,'large-runs-bench')
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--bench",action="store_true");ap.add_argument("--bench-only",action="store_true");args=ap.parse_args()
    vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='large-runs-',dir=vm.TMP) as path:
        d=pathlib.Path(path);prep=d/'prep';prep.mkdir();seed=prep/'volume.img';vm.format_image(seed,128*1024**2)
        log=prep/'guest.log';vm.qemu(vm.initramfs('large-runs-prepare',prep),[seed],log,writable=True);assert 'LARGE_RUN_PREP=PASS' in log.read_text()
        payload=bytes((i*37+(i>>9)+13)%251 for i in range(SIZE));src=d/'payload';vm.exclusive(src,data=payload);vm.run('ntfscp','-f',seed,src,'/heavy.bin')
        paths=[]
        for mode in (('single','max') if args.bench_only else ('single','listed','sparse','max','over','bad-vcn','bad-overlap')):
            p=d/(mode+'.img');n=build(seed,p,payload,mode);paths.append(p)
            if mode=='max':assert n==4096
            if mode=='over':assert n>4096
            if not mode.startswith('bad'):
                expected=payload
                if mode=='sparse':
                    expected=bytearray(payload)
                    for i in range(1,1600,2):expected[i*B:(i+1)*B]=bytes(B)
                actual=vm.run('ntfscat',p,'/heavy.bin',capture_output=True).stdout
                assert actual==expected,(mode,len(actual),len(expected),next((i for i,(a,b) in enumerate(zip(actual,expected)) if a!=b),None))
                print(mode,'native ntfscat SHA256',hashlib.sha256(actual).hexdigest())
        if args.bench_only:bench(d,paths);return
        if args.bench:bench(d,[paths[0],paths[3]])
        before=[vm.sha(p) for p in paths];log=d/'guest.log';vm.qemu(vm.initramfs('large-runs',d),paths,log)
        assert 'LARGE_RUN_GUEST=PASS' in log.read_text();assert [vm.sha(p) for p in paths]==before;vm.persist(log,'large-runs')
        rw=d/'rw';rw.mkdir();clone=vm.clone(paths[0],rw/'volume.img');log=rw/'guest.log';vm.qemu(vm.initramfs('large-runs-rw',rw),[clone],log,writable=True)
        assert 'LARGE_RUN_GUEST=PASS' in log.read_text() and vm.sha(clone)==before[0];vm.persist(log,'large-runs-rw')
if __name__=='__main__':main()
