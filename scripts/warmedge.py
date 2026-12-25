#!/usr/bin/env python3
"""Ordinary readonly name and inline-data boundary tests on a native NTFS image."""
import pathlib,tempfile,struct
import run as vm

def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True)
    if vm.TMP.is_symlink():raise RuntimeError('no symlink')
    vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='warmedge-',dir=vm.TMP) as path:
        d=pathlib.Path(path);img=d/'volume.img';vm.format_image(img,32*1024**2)
        cases=[]
        for n in range(16):
            cases.append(('a'*n+'b',f'ascii-{n:02d}'.encode()))
            cases.append(('a'*n+f'Привет-{n:02d}.txt',f'mixed-{n:02d}'.encode()))
        payload=bytes((i*37+13)%251 for i in range(4097))
        cases.extend([('l'*251+'.txt',b'maximum'),('empty.txt',b''),('one.txt',b'Z'),('resident400.bin',payload[:400]),('mapped4097.bin',payload),('SLongS',b'long-s'),('abcdefghɐ-end.txt',b'cross-len')])
        for i,(name,data) in enumerate(cases):
            p=d/f'payload-{i}';vm.exclusive(p,data=data);vm.run('ntfscp','-f',img,p,'/'+name)
            assert vm.run('ntfscat',img,'/'+name,capture_output=True).stdout==data
        # Query the actual freshly formatted volume's UpCase table rather
        # than assuming every edition maps long-s to ASCII S.
        table=vm.run('ntfscat','-f','-i','10',img,capture_output=True).stdout;assert len(table)==131072
        long_s=struct.unpack_from('<H',table,0x17f*2)[0]==ord('S')
        cross_len=struct.unpack_from('<H',table,0x250*2)[0]==0x2c6f
        mode='warmedge-both' if long_s and cross_len else 'warmedge-cross' if cross_len else 'warmedge-long-s' if long_s else 'warmedge'
        print('WARMEDGE actual UpCase long-s equivalent ASCII:',long_s,'different UTF-8 length equivalence:',cross_len,flush=True)
        before=vm.sha(img);log=d/'edge.log';vm.qemu(vm.initramfs(mode,d),[img],log,writable=False)
        assert 'WARMEDGE_GUEST=PASS' in log.read_text();assert vm.sha(img)==before;vm.persist(log,mode)
    print('WARMEDGE_SUITE=PASS: all synthetic readonly bytes unchanged.')
if __name__=='__main__':main()
