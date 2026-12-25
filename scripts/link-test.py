#!/usr/bin/env python3
"""Stock ntfs3-created relative Windows reparse points; private malformed copy."""
import tempfile,pathlib,re,importlib.util
import run as vm
spec=importlib.util.spec_from_file_location('at',pathlib.Path(__file__).with_name('attrlist-test.py'))
at=importlib.util.module_from_spec(spec);spec.loader.exec_module(at)
def main():
    vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple();vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='link-',dir=vm.TMP) as path:
        d=pathlib.Path(path);p=vm.clone(vm.IMAGES/'good.img',d/'volume.img');log=d/'prepare.log'
        vm.qemu(vm.initramfs('link-prepare',d),[p],log,writable=True)
        assert 'LINK_PREP=PASS' in log.read_text()
        text=vm.run('ntfsinfo','-F','/link',p,capture_output=True,text=True).stdout
        assert '0xa000000c (symlink)' in text
        number=int(re.search(r'Dumping Inode (\d+)',text)[1]);raw=bytearray(p.read_bytes())
        start=at.u64(raw,48)*4096+number*1024;record=at.decoded(raw,start,1024);attrs=list(at.attrs(record));rp=next(a for a in attrs if at.u32(a,0)==0xc0)
        at.p16(rp,at.u16(rp,20)+8,0xfffe);raw[start:start+1024]=at.install(record,attrs)
        bad=d/'bad.img';vm.exclusive(bad,data=raw);before=[vm.sha(x) for x in (p,bad)]
        sub=d/'check';sub.mkdir();log=sub/'guest.log';vm.qemu(vm.initramfs('link',sub),[p,bad],log)
        assert 'LINK_GUEST=PASS' in log.read_text();assert [vm.sha(x) for x in (p,bad)]==before;vm.persist(log,'link')
if __name__=='__main__':main()
