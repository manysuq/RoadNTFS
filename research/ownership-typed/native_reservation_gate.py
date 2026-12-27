#!/usr/bin/env python3
"""Native Linux permissions experiment, not a cross-OS ACL specification.
No input disk: creates its own regular test image, mounts only in QEMU.
"""
from pathlib import Path
import tempfile,subprocess as sp,os,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-swap'))
import guest_swap_gate as base
import ownership_swap_fixture as nt
from guest_native_read import newc
def main():
    kernel=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory(prefix='typed-native-acl-') as name:
        t=Path(name);image=t/'privacy.img'
        with image.open('xb') as f:f.truncate(base.V)
        nt.cli('mkntfs','-F','-q','-Q','-s','512','-c','4096','-L','TYPEDACL',str(image))
        for i,n in enumerate(('target.bin',)):
            p=t/n;p.write_bytes(bytes([i+1])*8192);nt.cli('ntfscp','-q',str(image),str(p),'/'+n)
        exe=t/'pid1';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',HERE/'native_reservation.c','-o',exe],check=True)
        def module(rel):return sp.run(['zstd','-dc',kernel/'kernel'/rel],check=True,stdout=sp.PIPE).stdout
        rd=t/'init.cpio.gz';rd.write_bytes(newc([('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),
          ('init',0o100755,exe.read_bytes(),0,0),('ntfs3.ko',0o100400,module('fs/ntfs3/ntfs3.ko.zst'),0,0),('nls_utf8.ko',0o100400,module('fs/nls/nls_utf8.ko.zst'),0,0)]))
        out=base.runvm(kernel,image,rd)
        nt.ck('TYPED_NATIVE_SD_REMOUNT' in out and 'TYPED_NATIVE_POLICY policy=acl' in out and 'TYPED_NATIVE_POLICY policy=default' in out,'native privacy probe incomplete')
        print('TYPED_NATIVE_RESERVATION_PROBE_COMPLETE: interpret policy-specific access and SD persistence, not general authorization',flush=True)
if __name__=='__main__':main()
