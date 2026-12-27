#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual ordinary synchronous application, no user disks, no interrupted-session tests."""
from pathlib import Path
import tempfile,subprocess as sp,os,struct,re,hashlib,importlib.util,sys
import prepared as p,oracle as o,normal
l=p.l;j=l.j;rg=j.rg;nt=rg.nt;B=j.B
def guest(t,cap):
    path=p.D.parent/'compact-joint-policy/positive.py';spec=importlib.util.spec_from_file_location('positive_source',path);base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
    cpp=base.guest(t).replace('typed_delay_ms=60000 joint_auto=1',f'typed_delay_ms=60000 joint_auto=1 jx_extra={cap} jx_headroom=2')
    old=','.join('{%d,%d}'%op for op in o.policy_oracle.ops);new=','.join('{%d,%d}'%op for op in o.OPS);assert old in cpp;cpp=cpp.replace(old,new)
    needle='   ck(!posix_fadvise(rr,at,sz,POSIX_FADV_DONTNEED),'
    return cpp.replace(needle,'   ck(pread(rr,got,sz,at)==(ssize_t)sz&&!memcmp(expected+at,got,sz),"retained reader before dropping cache");\n'+needle)
def run(cap):
    assert __debug__ and os.geteuid()!=0 and cap in (0,1,2)
    v,spare=rg.payload();spare=spare[:o.K*B];kern=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory(prefix='rntfs-private-prepared-') as name:
        t=Path(name);src=t/'app.c';app=t/'app';st=t/'stock.c';native=t/'stock';src.write_text(guest(t,cap))
        st.write_text((rg.HERE.parent/'ownership-swap/guest_native_init.c').read_text().replace('st.st_size==16777216&&st.st_size==ref.st_size','st.st_size==(!strcmp(native,"/mnt/stream.bin")?16777216:262144)&&st.st_size==ref.st_size').replace('for(int j=0;j<256;j++)','for(off_t j=0;j<st.st_size;j+=sizeof(a))'))
        for source,ex in [(src,app),(st,native)]:sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function','-Wno-misleading-indentation',source,'-o',ex],check=True)
        f=l.generate(t,True,v,spare);img=f['image'];seed=img.read_bytes();c=f['ranges'][2];bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
        pos,rec=o.metadata(seed,f['ids'][:2]);events,native_file=o.simulate(rec,[a//B for a in f['ranges'][:2]],o.OPS,cap)
        p.setup(t/'src',f);ko=rg.base.build(t/'src',kern);rd=rg.base.mkinit(t,[v[0]],ko,app.read_bytes(),0,0,0)
        z=rg.base.runvm(kern,img,rd);assert 'JOINT_AUTO_USER_PASS' in z and 'WARNING:' not in z
        got=re.findall(r'PREPARED_SYNC epoch=(\d+) family=([SF]) user=(\d+) extra=(\d+)',z)
        assert got==[(str(i),kind,str(n),str(len(keep))) for i,(kind,first,n,old,after,keep) in enumerate(events,1)],(got,events)
        fam=''.join(k for k,*_ in events);target=bytearray(v[0]);reserve=bytearray(spare);physical=[bytearray(v[0]),bytearray(spare)]
        for epoch,(kind,first,n,old,after,keep) in enumerate(events,1):
            user=range(first,first+n)
            for vx in sorted(list(user)+keep):
                sl=slice(vx*B,(vx+1)*B);prior=target[sl];page=bytes(normal.byte(epoch,i) for i in range(vx*B,(vx+1)*B)) if vx in user else prior
                if kind=='S':
                    ix=old.index(vx) if vx in old else after.index(vx);reserve[ix*B:(ix+1)*B]=prior
                target[sl]=page;side,ix=(1,after.index(vx)) if vx in after else (0,vx);physical[side][ix*B:(ix+1)*B]=page
        raw=img.read_bytes();expect=bytearray(seed)
        for q,z in zip(pos,native_file):expect[q:q+1024]=z
        for q,z in zip(f['ranges'],physical):expect[q:q+len(z)]=z
        expect[c:c+22*B]=raw[c:c+22*B];assert expect==raw,'foreign/native bytes differ'
        dp=c+(4+2*(len(events)%2))*B;d=raw[dp:dp+B];crc=rg.typed.crc
        assert d[:8]==l.MAGIC[0] and raw[dp+B:dp+2*B]==d and crc(d[:-4])==struct.unpack_from('<I',d,B-4)[0]
        assert struct.unpack_from('<Q',d,48)[0]==len(events) and struct.unpack_from('<Q',d,1648)[0]==fam.count('S') and d[576:1088]==normal.pool.mask(events[-1][4])
        assert struct.unpack_from('<I',d,1108)[0]==crc(b''.join(struct.pack('<I',crc(target[b:b+B])) for b in range(0,len(target),B)))
        for typ,off in [(1,0),(2,8)]:
            banks=[raw[c+(off+i*2)*B:c+(off+i*2+2)*B] for i in range(2)];r=max(banks,key=lambda b:struct.unpack_from('<Q',b,40)[0]);h=r[:B]
            assert h==r[B:] and h[:8]==l.MAGIC[typ] and crc(h[:-4])==struct.unpack_from('<I',h,B-4)[0] and struct.unpack_from('<QI',h,48)==(len(events),crc(d[:-4])) and struct.unpack_from('<Q',h,1648)[0]==fam.count('S') and h[576:1088]==d[576:1088]
        for path,z in [('stream.bin',target),('lab-reserved.bin',reserve),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+path)==z
        rd=rg.typed.native_init(t,kern,native.read_bytes(),[target,reserve]);rg.base.runvm(kern,img,rd,readonly=True);assert img.read_bytes()==raw
        print('PREPARED_NATIVE_PASS',cap,fam,sum(len(r[-1]) for r in events),hashlib.sha256(target).hexdigest(),flush=True)
if __name__=='__main__':run(int(sys.argv[1]) if len(sys.argv)>1 else 2)
