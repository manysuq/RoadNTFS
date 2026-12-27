#!/usr/bin/env python3
"""Regenerate isolated native fixtures and run all non-ignored Rust parser tests."""
import json,os,pathlib,re,shlex,tempfile
import run as vm
if os.geteuid()==0 or not __debug__:raise RuntimeError('Run unprivileged with assertions')
vm.TMP.mkdir(exist_ok=True)
root=pathlib.Path(tempfile.mkdtemp(prefix='cloud-parser-',dir=vm.TMP))
vm.IMAGES=root/'images';vm.TMP=root/'tmp';vm.TMP.mkdir();vm.IMAGES.mkdir()
vm.simple();vm.complex_image() # genuine fresh stock-kernel guest prepares fragmented/Unicode cases.
d=pathlib.Path(tempfile.mkdtemp(prefix='arena-sparse-seed-',dir=vm.TMP))
img=d/'volume.img';vm.format_image(img,32<<20);vm.exclusive(d/'one',data=b'X')
vm.run('ntfscp','-f',img,d/'one','/sparse.bin')
flags=os.environ.get('RNTFS_NTFS3G_CC_FLAGS')
if flags is None:flags=vm.run('pkg-config','--cflags','--libs','libntfs-3g',text=True,capture_output=True).stdout
exe=d/'helper';vm.run('cc',vm.ROOT/'scripts/fixtures-src/arena-sparse-seed.c',*shlex.split(flags),'-o',exe)
vm.run(exe,img) # ntfs_mount here opens a private regular image through libntfs-3g, no OS mount.
s=vm.run('ntfsinfo','-v','-F','/sparse.bin',img,text=True,capture_output=True).stdout
runs=re.findall(r'^\s*(0x[\da-fA-F]+)\s+(<HOLE>|0x[\da-fA-F]+)\s+(0x[\da-fA-F]+)\s*$',s,re.M)[-8:]
assert len(runs)==8
for i in range(4):
 v,l,n=runs[2*i];assert int(v,16)==256*i and l!='<HOLE>' and int(n,16)==1
 v,l,n=runs[2*i+1];assert int(v,16)==256*i+1 and l=='<HOLE>' and int(n,16)==255
want=bytearray(4<<20);want[::1<<20]=b'XXXX'
assert vm.run('ntfscat',img,'/sparse.bin',capture_output=True).stdout==want
dst=vm.IMAGES/'sparse-real.img';assert not dst.exists();os.link(img,dst);img.unlink()
print('Regenerated sparse fixture (not legacy fixed SHA)',vm.sha(dst),flush=True)
tests=root/'parser-test'
vm.run(os.environ.get('RNTFS_PARSER_RUSTC','rustc'),'--edition=2021','--test','-C','overflow-checks=yes','-C','opt-level=2',vm.ROOT/'parser.rs','-o',tests)
vm.run(tests,'--test-threads=1',cwd=root,env=dict(os.environ,RUST_MIN_STACK='16777216'))
