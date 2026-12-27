#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary guest only: S(partial)→F(cross both twins + retire both prior S
slots)→S(partial). Fresh disposable regular images; never opens a host device."""
from pathlib import Path
import hashlib, os, random, re, struct, subprocess as sp, sys, tempfile
import unified as u
H=u.H;r=u.r;t=u.t;g=u.g;N=u.N;B=u.B;K=N//B
S1=[17,3000];S2=[17,2999];F=[(2998,4),(0,1),(4095,1)]
def guest(d):
    src=(H.parent/'ownership-buffered/guest_buffered_init.c').read_text()
    a=src.index('    snprintf(arg,sizeof(arg),');b=src.index('    ck(syscall',a)
    src=src[:a]+'''    snprintf(arg,sizeof(arg),"typed_delay_ms=30000 unified_fixed=%u",mode==4);
'''+src[b:]
    src=src[:src.index('    ck(mmap(')]+r'''
    if(mode==3||mode==5){
        unsigned offs[2]={17,mode==3?3000:2999};
        for(int i=0;i<2;i++)ck(pwrite(w,expected[1]+offs[i]*B,B,offs[i]*B)==B,"ordinary buffered range pwrite");
        ck(!fsync(w),"S fsync");same(r,1,buf);
    }else if(mode==4){
        unsigned offs[3]={2998,0,4095},ns[3]={4,1,1};
        for(int i=0;i<3;i++){
            int n=(int)(B*ns[i]);ck(pwrite(w,expected[1]+offs[i]*B,n,offs[i]*B)==n,"mixed-layout F pwrite");
            ck(!fsync(w),"F fsync");ck(pread(r,buf,n,offs[i]*B)==n&&!memcmp(buf,expected[1]+offs[i]*B,n),"retained F range exact");
        }
        same(r,1,buf);
    }else ck(0,"unexpected mode");
    ck(!posix_fadvise(r,0,0,POSIX_FADV_DONTNEED),"drop clean logical folios");same(r,1,buf);
    ck(!syncfs(w),"full sync");close(w);close(r);free(buf);ck(!umount("/mnt"),"ordinary complete umount");
    printf("UNIFIED_ORDINARY_STAGE=%d\n",mode);stop(1);
}
'''
    p=d/'guest.c';p.write_text(src);out=d/'guest'
    sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',p,'-o',out],check=True)
    return out.read_bytes()
class Oracle:
    def __init__(self,f,initial,reserve):
        self.banks=[bytearray(initial),bytearray(reserve)];self.side=bytearray(K)
        self.groups=list(f['groups'][0]);slots=[(j,k) for j in range(len(self.groups)) for k in range(0,B,1024)]
        self.slots=[next((j,k) for j,k in slots if self.groups[j][k:k+4]==b'FILE' and r.nt.get(self.groups[j],k+44,'I')==n) for n in f['ids'][:2]]
        self.anchors=[p//B for p in f['ranges'][:2]]
    def change(self,typ,ranges,seed):
        rng=random.Random(seed)
        for start,count in ranges:
            for i in range(start,start+count):
                if typ=='S':self.side[i]^=1
                self.banks[self.side[i]][i*B:(i+1)*B]=rng.randbytes(B)
        if typ=='S':
            prior=[self.groups[j][k:k+1024] for j,k in self.slots]
            post,_=r.pairs.shape(prior,self.side,self.anchors)
            b=[bytearray(z) for z in self.groups]
            for (j,k),p in zip(self.slots,post):b[j][k:k+1024]=p
            self.groups=list(map(bytes,b))
    def logical(self,peer=0):
        return b''.join(self.banks[peer^s][i*B:(i+1)*B] for i,s in enumerate(self.side))
    def mask(self):
        z=bytearray(K//8)
        for i,k in enumerate(self.side):z[i//8]|=k<<(i%8)
        return bytes(z)
    def exact(self,img,origin,f,bitmap):
        z=img.read_bytes()
        for p,raw in zip(f['plans'],self.groups):assert z[p:p+B]==raw,'native metadata group'
        for p,bank in zip(f['ranges'],self.banks):assert z[p:p+N]==bank,'all native physical pages'
        for p,raw in zip((f['guard'],f['mirror']),f['clean']):assert z[p:p+B]==raw,'native clean volume flags'
        spans=sorted([(p,p+B) for p in f['plans']]+[(p,p+N) for p in f['ranges'][:2]]+[(f['ranges'][2],f['ranges'][2]+t.CTL)])
        q=0
        for p,e in spans:assert z[q:p]==origin[q:p],'unrelated image bytes';q=e
        assert z[q:]==origin[q:]
        for name,value in [('stream.bin',self.logical()),('lab-reserved.bin',self.logical(1)),('$Bitmap',bitmap)]:
            assert r.nt.cli('ntfscat',str(img),'/'+name)==value,name
def run(layout):
    assert __debug__ and os.geteuid()!=0 and layout in ('split','shared')
    kernel=Path(os.environ['RK_SWAP_MODULES']).resolve()
    values=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)]
    spare=random.Random(93).randbytes(N)
    with tempfile.TemporaryDirectory(prefix='rntfs-normal-unified-') as name:
        d=Path(name);exe=guest(d);native=d/'native'
        sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',H.parent/'ownership-swap/guest_native_init.c','-o',native],check=True)
        f=t.generate(d,layout=='split',values,spare);img=f['image'];ctl=f['ranges'][2]
        t.write_at(img,ctl,u.genesis(f)*2);origin=img.read_bytes();bitmap=r.nt.cli('ntfscat',str(img),'/$Bitmap')
        src=d/'src';u.instrument(src,f);ko=g.build(src,kernel)
        model=Oracle(f,values[0],spare)
        def boot(mode,old,new):
            rd=g.mkinit(d,[old,new,new],ko,exe,mode,0,0)
            try:log=g.runvm(kernel,img,rd)
            finally:rd.unlink()
            assert 'TYPED_UNCLEAN_SHUTDOWN=' not in log and 'WARNING:' not in log
            if mode!=1:assert f'UNIFIED_ORDINARY_STAGE={mode}' in log
        for mode,typ,ranges,seed,state,seq,attempt,old_epoch in [
              (3,'S',[(i,1) for i in S1],1101,4,3,1,0),
              (4,'F',F,1102,7,12,4,1),
              (5,'S',[(i,1) for i in S2],1103,4,15,5,1)]:
            old=model.logical();model.change(typ,ranges,seed);new=model.logical()
            boot(mode,old,new);model.exact(img,origin,f,bitmap)
            with img.open('rb') as fd:
                fd.seek(ctl+(seq%2)*2*B);marker=fd.read(B);assert fd.read(B)==marker
                assert marker[:8]==b'RNUR4K06' and struct.unpack_from('<IIQQQ',marker,40)==(6,state,seq,attempt,old_epoch)
                if typ=='F':
                    for tx,n,off in [(3,1,0),(4,1,4095)]:
                        fd.seek(ctl+(4+(tx%2)*9)*B);df=fd.read(B)
                        assert df[:8]==b'RNURF006' and df[256:768]==model.mask()
                        assert struct.unpack_from('<Q',df,56)[0]==tx and struct.unpack_from('<Q',df,88)[0]==off*B
            h=hashlib.sha256(img.read_bytes()).digest();boot(1,new,new);assert hashlib.sha256(img.read_bytes()).digest()==h
            print('UNIFIED_NORMAL_PASS',layout,'family',typ,'seq',seq,'attempt',attempt,'logical_sha',hashlib.sha256(new).hexdigest()[:16],flush=True)
        rd=t.native_init(d,kernel,native.read_bytes(),[model.logical(),model.logical(1)])
        h=hashlib.sha256(img.read_bytes()).digest()
        try:g.runvm(kernel,img,rd,readonly=True)
        finally:rd.unlink()
        assert hashlib.sha256(img.read_bytes()).digest()==h
        print('UNIFIED_STOCK_NTFS3_PASS',layout,flush=True)
if __name__=='__main__':run(sys.argv[1] if len(sys.argv)>1 else 'split')
