#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""A runlist-capacity boundary is a routing decision for an ordinary aligned
O_DSYNC pwrite, not a fatal writeback error. Verify against actual native data."""
from pathlib import Path
import os,hashlib,random,re,subprocess as sp,sys,tempfile
import positive as p
u=p.u;H=u.H;r=u.r;t=u.t;g=u.g;N=u.N;B=u.B;K=N//B
OFFS=list(range(1,34,2))+[2,35]
def guest(d):
    src=(H.parent/'ownership-buffered/guest_buffered_init.c').read_text()
    a=src.index('    snprintf(arg,sizeof(arg),');b=src.index('    ck(syscall',a)
    src=src[:a]+'''    snprintf(arg,sizeof(arg),"typed_delay_ms=60000 unified_auto=1");
'''+src[b:]
    src=src[:src.index('    ck(mmap(')]+r'''
    int fast=open("/mnt/stream.bin",O_RDWR|O_DSYNC);ck(fast>=0,"O_DSYNC regular file");
    unsigned char *view=malloc(N);ck(view!=NULL,"expected intermediate");memcpy(view,expected[0],N);
    for(unsigned q=0;q<19;q++){
        unsigned v=q<17?2*q+1:q==17?2:35;
        for(unsigned j=0;j<B;j++)view[v*B+j]=(unsigned char)(j*37+v*19+(q+1)*11);
        ck(pwrite(fast,view+v*B,B,v*B)==B,"ordinary O_DSYNC capacity crossing");
        ck(pread(r,buf,B,v*B)==B&&!memcmp(buf,view+v*B,B),"warm accepted range");
    }
    ck(!memcmp(view,expected[1],N),"external exact data");same(r,1,buf);
    ck(!posix_fadvise(r,0,0,POSIX_FADV_DONTNEED),"evict");same(r,1,buf);
    ck(!fsync(fast)&&!syncfs(w),"full sync before clean handoff");
    close(fast);close(w);close(r);free(buf);free(view);ck(!umount("/mnt"),"ordinary complete umount");
    printf("UNIFIED_AUTO_19_DURABLE=PASS\n");stop(1);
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
    with tempfile.TemporaryDirectory(prefix='rntfs-autoadmit-') as name:
        d=Path(name);exe=guest(d);native=d/'native'
        sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',H.parent/'ownership-swap/guest_native_init.c','-o',native],check=True)
        f=t.generate(d,layout=='split',vals,spare);img=f['image'];ctl=f['ranges'][2];t.write_at(img,ctl,u.genesis(f)*2)
        origin=img.read_bytes();bitmap=r.nt.cli('ntfscat',str(img),'/$Bitmap')
        src=d/'src';u.instrument(src,f);ko=g.build(src,kernel)
        model=p.Oracle(f,vals[0],spare);pred=[];epoch=0
        for tag,v in enumerate(OFFS,1):
            candidate=bytearray(model.side);candidate[v]^=1
            prev=[model.groups[j][k:k+1024] for j,k in model.slots]
            try:
                for i in range(2):
                    runs=r.pairs.planned(candidate,model.anchors,i)
                    if len(runs)>32:raise r.pairs.DoesNotFit
                    r.pairs.new_record(prev[i],runs,K)
                typ='S'
            except r.pairs.DoesNotFit:typ='F'
            pred.append((typ,epoch,v));epoch+=typ=='S';model.change(typ,[(v,1)],tag)
            model.banks[model.side[v]][v*B:(v+1)*B]=bytes((j*37+v*19+tag*11)&255 for j in range(B))
        final=model.logical();spare_final=model.logical(1)
        def boot(mode,first):
            rd=g.mkinit(d,[vals[0],final,final],ko,exe,mode,0,first)
            try:return g.runvm(kernel,img,rd)
            finally:rd.unlink()
        log=boot(3,0)
        got=[(typ,int(e),int(v)) for typ,e,v in re.findall(r'UNIFIED_ADMIT family=(S|F) epoch=(\d+) first=(\d+) pages=1',log)]
        assert got==pred,(got,pred)
        assert any(z[0]=='F' for z in got) and got[-2][0]=='S','must return to S when FILE capacity permits'
        assert 'UNIFIED_AUTO_19_DURABLE=PASS' in log and 'TYPED_UNCLEAN_SHUTDOWN=' not in log and 'WARNING:' not in log
        model.exact(img,origin,f,bitmap)
        h=hashlib.sha256(img.read_bytes()).digest();boot(1,1);assert hashlib.sha256(img.read_bytes()).digest()==h
        rd=t.native_init(d,kernel,native.read_bytes(),[final,spare_final])
        try:g.runvm(kernel,img,rd,readonly=True)
        finally:rd.unlink()
        assert hashlib.sha256(img.read_bytes()).digest()==h
        print('UNIFIED_AUTO_STOCK_PASS',layout,'acknowledged',len(got),'families',''.join(a[0] for a in got),'target',hashlib.sha256(final).hexdigest()[:16],flush=True)
if __name__=='__main__':run(sys.argv[1] if len(sys.argv)>1 else 'split')
