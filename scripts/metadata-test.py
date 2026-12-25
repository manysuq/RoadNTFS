#!/usr/bin/env python3
"""Native modern $Secure, legacy resident SD, independent raw xattr oracle."""
import tempfile,pathlib,struct,importlib.util
import run as vm
spec=importlib.util.spec_from_file_location('hl',pathlib.Path(__file__).with_name('hardlinks-test.py'));hl=importlib.util.module_from_spec(spec);spec.loader.exec_module(hl);sf=hl.sf;at=hl.at

def value(a):
    p=at.u16(a,20);return bytes(a[p:p+at.u32(a,16)])
def named(a,n):
    return a[9] and bytes(a[at.u16(a,10):at.u16(a,10)+a[9]*2]).decode('utf-16-le')==n
def get_named(r,kind,n):
    return next(a for a in at.attrs(r) if at.u32(a,0)==kind and named(a,n))
def security_row(a,id,hash_index=False):
    v=at.u16(a,20);p=v+16+at.u32(a,v+16);end=v+16+at.u32(a,v+20)
    while p<end:
        length=at.u16(a,p+8);assert length>=16
        if at.u16(a,p+12)&2:break
        if at.u32(a,p+16+(4 if hash_index else 0))==id:
            data=p+at.u16(a,p);return p,data,struct.unpack_from('<IIQI',a,data)
        p+=length
    raise AssertionError(id)
def oracle(p,path):
    n=hl.inode(p,path)
    with p.open('rb') as f:
        h=sf.header(f);r=sf.record(f,h,n);si=value(sf.attr(r,0x10));flags=at.u32(si,32)|(0x10000000 if at.u16(r,22)&2 else 0)
        legacy=[a for a in at.attrs(r) if at.u32(a,0)==0x50]
        if legacy:
            a=legacy[0];sd=value(a) if not a[8] else sf.read_runs(f,sf.runlist(a,h[0]),0,at.u64(a,56));assert len(si)==48
        else:
            id=at.u32(si,52);secure=sf.record(f,h,9);sds=get_named(secure,0x80,'$SDS');sii=get_named(secure,0x90,'$SII');sdh=get_named(secure,0x90,'$SDH')
            row=security_row(sii,id)[2];assert security_row(sdh,id,True)[2]==row
            hash_,key,off,length=row;runs=sf.runlist(sds,h[0]);entry=sf.read_runs(f,runs,off,length);assert entry==sf.read_runs(f,runs,off+0x40000,length) and struct.unpack_from('<IIQI',entry)==row;sd=entry[20:]
            check=0
            for (w,) in struct.iter_unpack('<I',sd):check=(((check<<3)|(check>>29))+w)&0xffffffff
            assert hash_==check and key==id
        return {'system.ntfs_attrib':struct.pack('<I',flags).hex(),'system.ntfs_attrib_be':struct.pack('>I',flags).hex(),'system.ntfs_security':sd.hex()}
def corrupt_legacy(seed,out,mode):
    def op(r,attrs,h,f):
        a=next(a for a in attrs if at.u32(a,0)==0x50);off=at.u16(a,20)
        if mode=='owner':at.p32(a,off+4,0xfffffffc)
        else:
            dacl=at.u32(a,off+16);a[off+dacl+8+8+1]=255 # first ACE SID count
    hl.alter(seed,out,'/hello.txt',op)
def corrupt_secure(seed,out,mode):
    vm.clone(seed,out);n=hl.inode(seed,'/modern.txt')
    with out.open('r+b') as f:
        h=sf.header(f);r=sf.record(f,h,n);id=at.u32(value(sf.attr(r,0x10)),52);secure=sf.record(f,h,9);attrs=list(at.attrs(secure));sds=next(a for a in attrs if at.u32(a,0)==0x80 and named(a,'$SDS'));sii=next(a for a in attrs if at.u32(a,0)==0x90 and named(a,'$SII'));sdh=next(a for a in attrs if at.u32(a,0)==0x90 and named(a,'$SDH'));row=security_row(sii,id)[2]
        if mode=='sii':at.p16(sii,security_row(sii,id)[0],0xffff)
        elif mode=='sdh':at.p64(sdh,security_row(sdh,id,True)[1]+8,row[2]+16)
        elif mode in ('mirror','hash'):
            runs=sf.runlist(sds,h[0]);offset=row[2]+20+32 # a byte in the ACE access mask
            for delta in ([0x40000] if mode=='mirror' else [0,0x40000]):
                loc=sf.physical(runs,offset+delta,1);sf.write_at(f,loc,bytes([sf.read_at(f,loc,1)[0]^1]))
            return
        elif mode=='id':
            attrs=list(at.attrs(r));si=next(a for a in attrs if at.u32(a,0)==0x10);at.p32(si,at.u16(si,20)+52,0x9999);sf.write_at(f,sf.physical(h[4],n*h[3],h[3]),at.install(r,attrs));return
        else:raise ValueError(mode)
        sf.write_at(f,sf.physical(h[4],9*h[3],h[3]),at.install(secure,attrs))
def main():
    vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple();vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='metadata-',dir=vm.TMP) as path:
        d=pathlib.Path(path);p=vm.clone(vm.IMAGES/'good.img',d/'volume.img');log=d/'prepare.log';vm.qemu(vm.initramfs('metadata-prepare',d),[p],log,writable=True);assert 'METADATA_PREP=PASS' in log.read_text()
        paths=[p]
        for mode in ('owner','sid'):
            bad=d/(mode+'.img');corrupt_legacy(p,bad,mode);paths.append(bad)
        for mode in ('sii','sdh','mirror','hash','id'):
            bad=d/(mode+'.img');corrupt_secure(p,bad,mode);paths.append(bad)
        expected={'/mnt'+('' if name=='/' else name):oracle(p,name) for name in ('/hello.txt','/','/modern.txt','/modern-dir')}
        before=[vm.sha(x) for x in paths];sub=d/'check';sub.mkdir();log=sub/'guest.log';vm.qemu(vm.initramfs('metadata',sub),paths,log)
        assert 'METADATA_GUEST=PASS' in log.read_text();assert [vm.sha(x) for x in paths]==before
        reports=0
        for line in log.read_text().splitlines():
            if line.startswith('METADATA fs='):
                fields=dict(x.split('=',1) for x in line.split()[1:]);assert fields['hex']==expected[fields['path']][fields['name']],fields;reports+=1
        assert reports==22;print('Raw independent SD/flags byte oracle verified',reports,'Rust+stock reports');vm.persist(log,'metadata')
        assert len(bytes.fromhex(expected['/mnt/modern-dir']['system.ntfs_security']))==4148
        rw=d/'rw';rw.mkdir();clone=vm.clone(p,rw/'volume.img');log=rw/'guest.log';vm.qemu(vm.initramfs('metadata-rw',rw),[clone],log,writable=True)
        assert 'METADATA_GUEST=PASS' in log.read_text() and vm.sha(clone)==before[0];vm.persist(log,'metadata-rw')
if __name__=='__main__':main()
