#!/usr/bin/env python3
"""A real ntfs3 guest reads a clean ownership-swapped scratch volume, read-only.
Requires RK_SWAP_MODULES (matching Arch kernel dir including vmlinuz and .ko.zst
under kernel/) and qemu-system-x86_64 on PATH. Optional RK_SWAP_BIOS/RK_SWAP_QEMU_L.
No device path is accepted from a caller. No host mounts or privileged processes.
"""
from pathlib import Path
import tempfile,random,gzip,subprocess as sp,os
from on_image_decision import create,Media,h,nt

def newc(entries):
    buf=bytearray()
    for ino,(name,mode,payload,ma,mi) in enumerate(entries+[('TRAILER!!!',0,b'',0,0)],1):
        nb=name.encode()+b'\0'
        hdr=[ino,mode,0,0,1,0,len(payload),0,0,ma,mi,len(nb),0]
        buf.extend(b'070701'+b''.join(f'{v:08x}'.encode() for v in hdr)+nb)
        buf.extend(bytes(-len(buf)%4));buf.extend(payload);buf.extend(bytes(-len(buf)%4))
    return gzip.compress(buf,compresslevel=1,mtime=0)
def main():
    kernel=Path(os.environ['RK_SWAP_MODULES']).resolve();base=Path(__file__).resolve().parent
    qargs=[]
    for env,option in [('RK_SWAP_BIOS','-bios'),('RK_SWAP_QEMU_L','-L')]:
        if env in os.environ:qargs += [option,os.environ[env]]
    with tempfile.TemporaryDirectory(prefix='rntfs-native-guest-') as td:
        tmp=Path(td);old=random.Random(3102).randbytes(16<<20);new=random.Random(8673).randbytes(len(old))
        img,trust=create(td,len(old),old)
        with Media(img,trust) as m:m.mark_active(m.stage(new))
        with Media(img,trust) as m:nt.ck(m.recover()=='replayed' and m.checked_clean()==2,'no clean handoff')
        before=h(img.read_bytes());init=tmp/'reader';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',str(base/'guest_native_init.c'),'-o',init],check=True)
        def module(rel):
            return sp.run(['zstd','-dc',kernel/'kernel'/rel],check=True,stdout=sp.PIPE).stdout
        initrd=tmp/'initrd.cpio.gz';initrd.write_bytes(newc([
            ('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),
            ('init',0o100755,init.read_bytes(),0,0),('ntfs3.ko',0o100400,module('fs/ntfs3/ntfs3.ko.zst'),0,0),
            ('nls_utf8.ko',0o100400,module('fs/nls/nls_utf8.ko.zst'),0,0),
            ('target-expected',0o100400,new,0,0),('scratch-expected',0o100400,old,0,0)]))
        cmd=['qemu-system-x86_64','-machine','pc,accel=tcg','-cpu','max','-smp','1','-m','384','-nodefaults','-display','none','-serial','stdio','-monitor','none','-nic','none','-no-reboot',*qargs,'-kernel',kernel/'vmlinuz','-initrd',initrd,'-append','console=ttyS0 rdinit=/init panic=3 loglevel=5','-drive',f'if=none,id=rd0,file={img},format=raw,cache=none,readonly=on','-device','virtio-blk-pci,drive=rd0,logical_block_size=512,physical_block_size=512']
        proc=sp.run(cmd,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=240)
        text=proc.stdout.decode(errors='replace');print(text[-5000:]);nt.ck(proc.returncode==0 and 'SWAP_NTFS3_READONLY=PASS' in text and 'SWAP_NTFS3_READONLY=FAIL' not in text,'guest gate')
        nt.ck(before==h(img.read_bytes()),'readonly image changed');print('NATIVE_GATE: two files, 32 MiB exact, readonly image unchanged; not a RoadNTFS kernel commit/latency test.')
if __name__=='__main__':main()
