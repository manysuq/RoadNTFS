#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Same kernel module, two independent initramfs-native enrollments; intact regular NTFS only."""
from pathlib import Path
import sys,struct,hashlib,tempfile,os
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'compact-joint-fixed'))
import normal
j=normal.j;B=j.B;rg=j.rg
def profile(f):
    with f['image'].open('rb') as rd:
        boot=rd.read(512);rd.seek(f['cp']);ctrl=rd.read(B)
    h=bytearray(256);h[:8]=b'RNCJEN01';length=256+512+5*B+4
    struct.pack_into('<IIQQI',h,8,1,length,128<<20,16<<20,len(f['plans']))
    struct.pack_into('<4Q',h,40,f['ranges'][2],f['cp'],f['guard'],f['mirror']);struct.pack_into('<6Q',h,72,*f['ids'],*f['seq'])
    struct.pack_into('<4Q',h,120,*f['ranges'][:2],*(f['plans']+[0])[:2]);h[152:184]=f['cookie'];struct.pack_into('<QQ',h,184,64*B,22*B)
    result=bytes(h)+boot+ctrl+b''.join(f['groups'][0]).ljust(2*B,b'\0')+b''.join(f['clean']);assert len(result)+4==length
    return result+struct.pack('<I',rg.typed.crc(result))
def main():
    assert __debug__ and os.geteuid()!=0
    k=Path(os.environ['RK_SWAP_MODULES']).resolve();profiles=[]
    with tempfile.TemporaryDirectory(prefix='rntfs-private-two-profile-') as name:
        src=Path(name)/'src';j.setup(src,{'header':(D/'enrolled.h').read_text()});p=src/'vfs.c'
        p.write_text(j.R(p.read_text(),'static int __init rntfs_init(void) { return register_filesystem(&rntfs_type); }','static int __init rntfs_init(void) { int rc=en_load();return rc?rc:register_filesystem(&rntfs_type); }'))
        ko=rg.base.build(src,k);digest=hashlib.sha256(ko).hexdigest()
        def init(t,f,compiled,exe,seed):
            assert compiled is ko
            data=profile(f);profiles.append(hashlib.sha256(data).hexdigest());ent=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-seed',0o100400,data,0,0),('expected-0',0o100400,seed,0,0)]
            q=t/'enrolled.gz';q.write_bytes(rg.typed.newc(ent));return q
        for split in [False,True]:normal.normal(split,module=ko,init=init)
        assert len(set(profiles))==2;print('JOINT_SAME_MODULE_TWO_VOLUMES',digest,*profiles,flush=True)
if __name__=='__main__':main()
