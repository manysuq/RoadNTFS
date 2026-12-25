#!/usr/bin/env python3
"""Real stock-created hardlinks + native ntfs-3g DOS pairs; raw FN oracle."""
import tempfile,pathlib,struct,importlib.util,re
import run as vm
def load(name):
    s=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
sf=load('statfs-test');at=sf.at

def inode(p,path):
    text=vm.run('ntfsinfo','-F',path,p,capture_output=True,text=True).stdout;m=re.search(r'Dumping Inode (\d+)',text);assert m,(p,path,text);return int(m[1])
def names(rec):
    result=[]
    for a in at.attrs(rec):
        if at.u32(a,0)==0x30:
            off=at.u16(a,20);v=a[off:off+at.u32(a,16)];n=v[64];result.append((v[65],at.u64(v,0),bytes(v[66:66+2*n]).decode('utf-16-le')))
    return result

def raw_oracle(path,file,listed=False):
    with path.open('rb') as f:
        h=sf.header(f);number=inode(path,file);r=sf.record(f,h,number);total=at.u16(r,18);vals=names(r)
        if listed:
            entries=next(a for a in at.attrs(r) if at.u32(a,0)==0x20);assert not entries[8];off=at.u16(entries,20);data=entries[off:off+at.u32(entries,16)];atp=0;seen=set()
            while atp<len(data):
                typ=at.u32(data,atp);n=at.u16(data,atp+4);ref=at.u64(data,atp+16);target=ref&((1<<48)-1)
                if typ==0x30 and target!=number and target not in seen:vals+=names(sf.record(f,h,target));seen.add(target)
                atp+=n
        assert len(vals)==total,(path,vals,total)
        visible=sum(ns!=2 for ns,parent,name in vals);print('RAW_LINKS',path.name,file,'header',total,'visible',visible,'names',vals)
        return number,visible

def alter(seed,out,file,op):
    vm.clone(seed,out);number=inode(seed,file)
    with out.open('r+b') as f:
        h=sf.header(f);r=sf.record(f,h,number);attrs=list(at.attrs(r));op(r,attrs,h,f);sf.write_at(f,sf.physical(h[4],number*h[3],h[3]),at.install(r,attrs))
def fn(a):
    v=a[at.u16(a,20):];return v[65],bytes(v[66:66+2*v[64]]).decode('utf-16-le')
def make_listed(seed,out,duplicate=False):
    raw=bytearray(seed.read_bytes());number=inode(seed,'/links/OnlyLongName.txt')
    with seed.open('rb') as f:
        h=sf.header(f);rs=h[3];loc=sf.physical(h[4],number*rs,rs);r=sf.record(f,h,number);mft=sf.record(f,h,0);bmp=sf.attr(mft,0xb0);bmp_runs=sf.runlist(bmp,h[0]);
    attrs=list(at.attrs(r));seq=at.u16(r,16)
    moving=[a for a in attrs if at.u32(a,0)==0x30 and (fn(a)[0]==2 or fn(a)[1]=='dos-third.txt')];assert len(moving)==2
    ex=next(i for i in range(24,h[2]) if not raw[sf.physical(bmp_runs,i//8,1)]&(1<<(i%8)))
    xloc=sf.physical(h[4],ex*rs,rs);xseq=(at.u16(raw,xloc+16)+1)&65535 or 1
    listing=b'';keep=[]
    for a in attrs:
        if a in moving:
            if duplicate:listing+=at.entry(moving[0],ex,xseq)
            else:listing+=at.entry(a,ex,xseq)
        else:keep.append(a);listing+=at.entry(a,number,seq)
    ident=at.u16(r,40);at.p16(r,40,ident+1);keep.insert(1,at.listattr(listing,ident));raw[loc:loc+rs]=at.install(r,keep)
    x=bytearray(rs);x[:at.u16(r,20)]=r[:at.u16(r,20)];at.p16(x,16,xseq);at.p16(x,18,0);at.p16(x,22,1);at.p64(x,32,number|(seq<<48));at.p16(x,40,max(at.u16(a,14) for a in moving)+1);at.p32(x,44,ex)
    raw[xloc:xloc+rs]=at.install(x,moving);raw[sf.physical(bmp_runs,ex//8,1)]|=1<<(ex%8);vm.exclusive(out,data=raw)

def check_reports(log,oracles):
    seen=0
    for line in log.read_text().splitlines():
        if not line.startswith('LINK_STAT '):continue
        a=dict(x.split('=',1) for x in line.split()[1:]);dev=a['dev'];path=a['path'].removeprefix('/mnt');pair=oracles.get((dev,path))
        if pair is not None:assert (int(a['ino']),int(a['nlink']))==pair,(a,pair);seen+=1
    assert seen>=30;print('Raw FN oracle exact for',seen,'native/Rust stat reports')
def main():
    vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple();vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='hardlinks-',dir=vm.TMP) as path:
        d=pathlib.Path(path);prep=d/'native';prep.mkdir();single=vm.clone(vm.IMAGES/'good.img',prep/'volume.img');log=prep/'guest.log';vm.qemu(vm.initramfs('hardlinks-prepare',prep),[single],log,writable=True);assert 'HARDLINK_PREP=PASS' in log.read_text()
        helper=d/'dos-alias';vm.run('cc','-Wall','-Wextra','-O2',vm.ROOT/'scripts/fixtures-src/dos-alias.c','-lntfs-3g','-o',helper);vm.run(helper,vm.regular(single))
        # Native library generates a separate DOS pair and combined namespace3.
        with single.open('rb') as f:
            h=sf.header(f);assert any(ns==3 for ns,_,_ in names(sf.record(f,h,inode(single,'/links/SHORT.TXT'))))
        prep2=d/'mixed';prep2.mkdir();mixed=vm.clone(single,prep2/'volume.img');log=prep2/'guest.log';vm.qemu(vm.initramfs('hardlinks-link',prep2),[mixed],log,writable=True);assert 'HARDLINK_PREP=PASS' in log.read_text()
        listed=d/'listed.img';make_listed(mixed,listed)
        badheader=d/'bad-header.img';alter(single,badheader,'/links/LongFilename.txt',lambda r,a,h,f:at.p16(r,18,at.u16(r,18)+1))
        orphan=d/'orphan-dos.img'
        def orphan_op(r,attrs,h,f):
            a=next(a for a in attrs if at.u32(a,0)==0x30 and fn(a)[0]==1);a[at.u16(a,20)+65]=0
        alter(single,orphan,'/links/OnlyLongName.txt',orphan_op)
        wrong=d/'wrong-parent-dos.img';other=inode(single,'/other')
        def wrong_op(r,attrs,h,f):
            a=next(a for a in attrs if at.u32(a,0)==0x30 and fn(a)[0]==2);seq=at.u16(sf.record(f,h,other),16);at.p64(a,at.u16(a,20),other|(seq<<48))
        alter(single,wrong,'/links/OnlyLongName.txt',wrong_op)
        duplicate=d/'duplicate-list.img';make_listed(mixed,duplicate,True)
        paths=[single,mixed,listed,badheader,orphan,wrong,duplicate];before=[vm.sha(p) for p in paths];oracles={}
        common=['/links/LongFilename.txt','/other/second.txt','/third/third.txt','/links/OnlyLongName.txt','/links/PlainName.txt','/links/SHORT.TXT']
        for i,p in enumerate(paths[:3]):
            files=common+(['/other/dos-second.txt','/third/dos-third.txt'] if i else [])
            for f in files:oracles[(f'/dev/vd{chr(97+i)}',f)]=raw_oracle(p,f,i==2 and f in ('/links/OnlyLongName.txt','/other/dos-second.txt','/third/dos-third.txt'))
        log=d/'guest.log';vm.qemu(vm.initramfs('hardlinks',d),paths,log);assert 'HARDLINK_GUEST=PASS' in log.read_text() and [vm.sha(p) for p in paths]==before;check_reports(log,oracles);vm.persist(log,'hardlinks')
if __name__=='__main__':main()
