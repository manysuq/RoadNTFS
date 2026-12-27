#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Build a single laboratory module *without* image-specific constants. Boot
it unchanged with two independently minted read-only initramfs seed profiles."""
from pathlib import Path
import tempfile,subprocess as sp,os,random,hashlib,struct,sys
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'unified-range'))
import live_positive as v
u=v.u;p=v.p;H=u.H;r=u.r;t=u.t;g=u.g;N=u.N;B=u.B
def profile(f):
    with f['image'].open('rb') as rd:
        boot=rd.read(512);rd.seek(f['cp']);cm=rd.read(B)
    h=bytearray(256);h[:8]=b'RNENR001';size=256+512+B+4*B+4
    struct.pack_into('<IIQQI',h,8,1,size,128<<20,N,len(f['plans']))
    struct.pack_into('<4Q',h,40,f['ranges'][2],f['cp'],f['guard'],f['mirror'])
    struct.pack_into('<6Q',h,72,*f['ids'],*f['seq'])
    struct.pack_into('<4Q',h,120,*f['ranges'][:2],*(f['plans']+[0])[:2])
    h[152:184]=f['cookie']
    w=bytes(h)+boot+cm+b''.join(f['groups'][0]).ljust(2*B,b'\0')+b''.join(f['clean'])
    assert len(w)+4==size
    return w+struct.pack('<I',t.crc(w))
def normal_init(d,mode,which,ko,exe,manifest,values):
    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-seed',0o100400,manifest,0,0),('mode',0o100400,f'{mode} 0 {which}\n'.encode(),0,0)]
    entries.extend((f'expected-{i}',0o100400,b,0,0) for i,b in enumerate(values))
    q=d/'module-rd.gz';q.write_bytes(t.newc(entries));return q
def run():
    assert __debug__ and os.geteuid()!=0
    k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory(prefix='rntfs-one-ko-two-layouts-') as name:
        d=Path(name);exe=v.guest(d);native=d/'native';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',H.parent/'ownership-swap/guest_native_init.c','-o',native],check=True)
        s=d/'src';u.instrument(s,{'header':(D/'enrolled.h').read_text()})
        f=s/'vfs.c';f.write_text(r.replace1(f.read_text(),'static int __init rntfs_init(void) { return register_filesystem(&rntfs_type); }',
             'static int __init rntfs_init(void) { int rc=en_load();return rc?rc:register_filesystem(&rntfs_type); }'))
        ko=g.build(s,k);code=hashlib.sha256(ko).hexdigest();profiles=[]
        for i,layout in enumerate(('shared','split')):
            z=d/layout;z.mkdir();vals=[random.Random(seed+39*i).randbytes(N) for seed in (3102,8673,404)];res=random.Random(93+39*i).randbytes(N)
            f=t.generate(z,layout=='split',vals,res);img=f['image'];t.write_at(img,f['ranges'][2],u.genesis(f)*2)
            profile_bytes=profile(f);psha=hashlib.sha256(profile_bytes).hexdigest();profiles.append(psha)
            origin=img.read_bytes();bitmap=r.nt.cli('ntfscat',str(img),'/$Bitmap');m=p.Oracle(f,vals[0],res)
            for tag,(typ,rs) in enumerate([('S',[(17,1),(3000,1)]),('F',[(2998,4)]),('F',[(0,1)]),('F',[(4095,1)]),('S',[(17,1),(2999,1)]),('F',[(2999,1)])],1):
                m.change(typ,rs,tag)
                for off,n in rs:
                    for q in range(off,off+n):m.banks[m.side[q]][q*B:(q+1)*B]=bytes((j*37+q*19+tag*11)&255 for j in range(B))
            final=m.logical()
            for mode,first in [(3,0),(1,1)]:
                rd=normal_init(z,mode,first,ko,exe,profile_bytes,[vals[0],final,final]);h=hashlib.sha256(img.read_bytes()).digest()
                try:log=g.runvm(k,img,rd)
                finally:rd.unlink()
                assert f'ROAD_ENROLLED_SYNTHETIC groups={len(f["plans"])} owners={f["ids"][0]}/{f["ids"][1]}' in log
                if mode==3:assert 'UNIFIED_LIVE_FULL_PASS' in log
                else:assert hashlib.sha256(img.read_bytes()).digest()==h
                m.exact(img,origin,f,bitmap)
            rd=t.native_init(z,k,native.read_bytes(),[final,m.logical(1)]);h=hashlib.sha256(img.read_bytes()).digest()
            try:g.runvm(k,img,rd,readonly=True)
            finally:rd.unlink()
            assert hashlib.sha256(img.read_bytes()).digest()==h
            print('UNIFIED_ENROLLED_PASS',layout,'groups',len(f['plans']),'owners',f['ids'][:2],'ko',code,'profile',psha,flush=True)
        assert profiles[0]!=profiles[1]
        print('UNIFIED_ONE_MODULE_TWO_NATIVE_LAYOUTS',code,flush=True)
if __name__=='__main__':run()
