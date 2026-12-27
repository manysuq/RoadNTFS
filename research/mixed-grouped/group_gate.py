#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary guest VFS range writes, clean remount, independent native read and I/O counts."""
from pathlib import Path
import hashlib, os, random, re, shutil, struct, subprocess as sp, sys, tempfile
H=Path(__file__).resolve().parent
sys.path.insert(0,str(H.parent/'mixed-typed'))
import mixed_gate as m
t=m.t;g=m.g;N=m.N;B=m.B

def instrument(path,f):
    m.instrument(path,f,fixed_dir=H)
    p=path/'guest_swap_kernel.h'
    s=p.read_text().replace('"RNMX4K03"','"RNMV4K05"')
    s=m.once(s,'put_unaligned_le32(3,out+40);put_unaligned_le32(s->state,out+44);',
             'put_unaligned_le32(5,out+40);put_unaligned_le32(s->state,out+44);')
    s=m.once(s,'if(!memcmp(w->a,"RNSW4K02",8))',
             'if(!memcmp(w->a,"RNSW4K02",8)||!memcmp(w->a,"RNMX4K03",8)||!memcmp(w->a,"RNGR4K04",8))')
    s=m.once(s,'if(count==B)return fx_write(iocb,from);','if(count&&count<=FX_MAX*B)return fx_write(iocb,from);')
    shutil.copyfile(H.parent/'mixed-map-view/map_view.h',path/'map_view.h')
    s=m.once(s,'struct typed_work {','#include "map_view.h"\nstruct typed_work {\n    struct mv_view mv;struct mv_run runs[2][32];')
    p.write_text(s)

def initmark(f):
    b=(b'RNMV4K05'+f['cookie']+struct.pack('<IIQQQI',5,0,0,0,0,0)).ljust(B-4,b'\0')
    return b+struct.pack('<I',t.crc(b))

def guest(tmp):
    body=(H.parent/'ownership-swap/guest_swap_init.c').read_text()
    body=body[:body.index('  check(mmap(')]+(H/'guest_body.c.inc').read_text()
    p=tmp/'pid.c';p.write_text(body);out=tmp/'pid'
    sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',p,'-o',out],check=True)
    return out.read_bytes()

def edited(base,mode):
    d=bytearray(base)
    specs=((123,4),(0,2),(N//B-3,3),(4095,1)) if mode==6 else ((123,4),)
    for k,(page,n) in enumerate(specs):
        d[page*B:(page+n)*B]=bytes((17+29*j+31*(j//B)+7*k)%256 for j in range(n*B))
    return bytes(d)

def run(layout):
    assert __debug__ and os.geteuid()!=0 and layout in ('split','shared')
    k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    v0,v1,v2=(random.Random(x).randbytes(N) for x in (3102,8673,404))
    reserve=random.Random(93).randbytes(N)
    with tempfile.TemporaryDirectory(prefix='rntfs-fx-ranges-') as name:
        z=Path(name);exe=guest(z);native=z/'native'
        sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',H.parent/'ownership-swap/guest_native_init.c','-o',native],check=True)
        f=t.generate(z,layout=='split',[v0,v1,v2],reserve);seed=f['image']
        t.write_at(seed,f['ranges'][2],initmark(f)*2)
        origin=seed.read_bytes();bitmap=t.nt.cli('ntfscat',str(seed),'/$Bitmap')
        src=z/'src';instrument(src,f);ko=g.build(src,k)
        def boot(img,vals,mode,first=0):
            rd=g.mkinit(z,vals,ko,exe,mode,0,first)
            try:return g.runvm(k,img,rd)
            finally:rd.unlink()
        common=z/'S1.img';shutil.copyfile(seed,common);boot(common,[v0,v1,v2],3)
        t.exact(common,origin,f,1,[v0,v1,v2],bitmap);counts={}
        for mode in (4,5,6):
            img=z/f'case-{mode}.img';shutil.copyfile(common,img);result=edited(v1,mode)
            log=boot(img,[v0,v1,result],mode,first=1)
            rows=re.findall(r'RANGE_DISKSTATS mode=(\d+) sectors=(\d+)',log)
            assert len(rows)==1 and rows[0][0]==str(mode);counts[mode]=int(rows[0][1])
            t.exact(img,origin,f,1,[v0,result,v2],bitmap)
            # Each selected F carries the current view, even after BOTH old S
            # slots were overwritten by several successive F transactions.
            attempt=2 if mode==4 else 5
            desc=f['ranges'][2]+(4+9*(attempt%2))*B
            with img.open('rb') as raw:
                raw.seek(desc);hdr=raw.read(B)
            assert hdr[:8]==b'RNFXMV05' and hdr[256:768]==bytes([255])*512
            assert struct.unpack_from('<Q',hdr,56)[0]==attempt
            before=hashlib.sha256(img.read_bytes()).digest()
            boot(img,[v0,result,v2],1,first=1)
            assert hashlib.sha256(img.read_bytes()).digest()==before
            boot(img,[v0,result,v2],7,first=1)
            t.exact(img,origin,f,2,[v0,result,v2],bitmap)
            rd=t.native_init(z,k,native.read_bytes(),[v2,result]);before=hashlib.sha256(img.read_bytes()).digest()
            try:g.runvm(k,img,rd,readonly=True)
            finally:rd.unlink()
            assert hashlib.sha256(img.read_bytes()).digest()==before;img.unlink()
            print('RANGE_CLEAN_NATIVE_PASS',layout,'mode',mode,'sectors',counts[mode],flush=True)
        assert counts[4] < counts[5]
        print('RANGE_MATCHED_SECTORS',layout,'one_16KiB',counts[4],'four_4KiB',counts[5],flush=True)
if __name__=='__main__':run(sys.argv[1] if len(sys.argv)>1 else 'split')
