#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary SAME-mount S/F reads and writes with warm FDs and dirty/ACKed S."""
from pathlib import Path
import os,hashlib,random,subprocess as sp,sys,tempfile
import positive as p
u=p.u;H=u.H;r=u.r;t=u.t;g=u.g;N=u.N;B=u.B;K=N//B
def guest(d):
    src=(H.parent/'ownership-buffered/guest_buffered_init.c').read_text()
    a=src.index('    snprintf(arg,sizeof(arg),');b=src.index('    ck(syscall',a)
    src=src[:a]+'''    snprintf(arg,sizeof(arg),"typed_delay_ms=60000 unified_live=1");
'''+src[b:]
    src=src[:src.index('    ck(mmap(')]+r'''
    int fast=open("/mnt/stream.bin",O_RDWR|O_DSYNC);ck(fast>=0,"O_DSYNC fixed handle");
    unsigned char *view=malloc(N);ck(view!=NULL,"expected intermediate");memcpy(view,expected[0],N);
    struct req {unsigned family,first,count,tag;} reqs[]={
        {0,17,1,1},{0,3000,1,1}, /* intentionally left dirty, no fsync */
        {1,2998,4,2},{1,0,1,3},{1,4095,1,4},
        {0,17,1,5},{0,2999,1,5}, /* ACK, but deferred native HOME */
        {1,2999,1,6}
    };
    (void)written();
    for(unsigned q=0;q<sizeof(reqs)/sizeof(reqs[0]);q++){
        struct req a=reqs[q];
        for(unsigned v=a.first;v<a.first+a.count;v++)for(unsigned j=0;j<B;j++)
            view[v*B+j]=(unsigned char)(j*37+v*19+a.tag*11);
        int fdw=a.family?fast:w,bytes=a.count*B;
        ck(pwrite(fdw,view+a.first*B,bytes,a.first*B)==bytes,"logical S/F pwrite");
        if(q==6)ck(!fsync(w),"pending S native checkpoint before final fixed write");
        if(a.family){
            exact(r,buf);ck(!memcmp(buf,view,N),"same mount, retained fd exact");
            ck(!posix_fadvise(r,0,0,POSIX_FADV_DONTNEED),"evict clean folios");
            exact(r,buf);ck(!memcmp(buf,view,N),"same mount, refault exact");
        }
    }
    ck(!memcmp(view,expected[1],N),"external full-file expected");
    ck(!fsync(fast)&&!fsync(w)&&!syncfs(w),"full sync before clean handoff");
    close(fast);close(w);close(r);free(buf);free(view);ck(!umount("/mnt"),"ordinary complete umount");
    printf("UNIFIED_LIVE_FULL_PASS\n");stop(1);
}
'''
    f=d/'pid1.c';f.write_text(src);out=d/'pid1'
    sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',f,'-o',out],check=True)
    return out.read_bytes()
def run(layout):
    assert __debug__ and os.geteuid()!=0 and layout in ('split','shared')
    kernel=Path(os.environ['RK_SWAP_MODULES']).resolve()
    vals=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)]
    spare=random.Random(93).randbytes(N)
    with tempfile.TemporaryDirectory(prefix='rntfs-live-ordinary-') as name:
        d=Path(name);exe=guest(d);native=d/'native'
        sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',H.parent/'ownership-swap/guest_native_init.c','-o',native],check=True)
        f=t.generate(d,layout=='split',vals,spare);img=f['image'];ctl=f['ranges'][2];t.write_at(img,ctl,u.genesis(f)*2)
        origin=img.read_bytes();bitmap=r.nt.cli('ntfscat',str(img),'/$Bitmap')
        src=d/'src';u.instrument(src,f);ko=g.build(src,kernel)
        model=p.Oracle(f,vals[0],spare)
        for tag,(typ,rs) in enumerate([('S',[(17,1),(3000,1)]),('F',[(2998,4)]),('F',[(0,1)]),('F',[(4095,1)]),('S',[(17,1),(2999,1)]),('F',[(2999,1)])],1):
            model.change(typ,rs,tag)
            for i,n in rs:
                for v in range(i,i+n):
                    model.banks[model.side[v]][v*B:(v+1)*B]=bytes((j*37+v*19+tag*11)&255 for j in range(B))
        final=model.logical();spare_final=model.logical(1)
        def boot(mode,first):
            rd=g.mkinit(d,[vals[0],final,final],ko,exe,mode,0,first)
            try:return g.runvm(kernel,img,rd)
            finally:rd.unlink()
        log=boot(3,0)
        assert 'UNIFIED_LIVE_FULL_PASS' in log and 'TYPED_UNCLEAN_SHUTDOWN=' not in log and 'WARNING:' not in log
        assert 'TYPED_DRAIN actor=before-fixed epoch=1' in log and 'TYPED_DRAIN actor=before-fixed epoch=2' in log
        model.exact(img,origin,f,bitmap)
        h=hashlib.sha256(img.read_bytes()).digest();boot(1,1);assert hashlib.sha256(img.read_bytes()).digest()==h
        rd=t.native_init(d,kernel,native.read_bytes(),[final,spare_final])
        try:g.runvm(kernel,img,rd,readonly=True)
        finally:rd.unlink()
        assert hashlib.sha256(img.read_bytes()).digest()==h
        print('UNIFIED_LIVE_STOCK_PASS',layout,'attempts=6','S=2','F=4','target',hashlib.sha256(final).hexdigest()[:16],flush=True)
if __name__=='__main__':run(sys.argv[1] if len(sys.argv)>1 else 'split')
