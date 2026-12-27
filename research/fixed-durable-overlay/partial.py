#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""After F has ACKed, do a real 113-byte cold buffered RMW on its page before HOME.
Different old/random bytes on disk; full merged-page and reserve are independently checked.
"""
import overlay as ov
from pathlib import Path
import tempfile,subprocess as sp,random,hashlib,os
u=ov.u;l=ov.l;r=u.r;t=u.t;g=u.g;N=u.N;B=u.B
def main():
    with tempfile.TemporaryDirectory(prefix='rntfs-f-overlay-partial-') as name:
        d=Path(name);k=Path(os.environ['RK_SWAP_MODULES']).resolve();assert __debug__ and os.geteuid()!=0
        vals=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)];reserve=random.Random(93).randbytes(N)
        f=t.generate(d,True,vals,reserve);img=f['image'];t.write_at(img,f['ranges'][2],u.genesis(f)*2)
        origin=img.read_bytes();bitmap=r.nt.cli('ntfscat',str(img),'/$Bitmap');m=l.p.Oracle(f,vals[0],reserve)
        vcn=2999;off=vcn*B;mark=bytes((j*13+3)&255 for j in range(B));updated=bytearray(mark);updated[2000:2113]=bytes((j*47+11)&255 for j in range(113))
        assert mark!=vals[0][off:off+B] and mark!=updated
        m.change('F',[(vcn,1)],19);m.banks[0][off:off+B]=mark
        mid=m.logical();m.change('S',[(vcn,1)],20);m.banks[1][off:off+B]=updated
        final=m.logical();expect=[vals[0],final,mid]
        s=(u.H.parent/'ownership-buffered/guest_buffered_init.c').read_text()
        a=s.index('    snprintf(arg,sizeof(arg),');b=s.index('    ck(syscall',a)
        s=s[:a]+'''    snprintf(arg,sizeof(arg),"typed_delay_ms=60000 unified_live=1");
'''+s[b:]
        s=s[:s.index('    ck(mmap(')]+r'''
    int fast=open("/mnt/stream.bin",O_RDWR|O_DSYNC);ck(fast>=0,"O_DSYNC handle");
    off_t base=2999*B;ck(pwrite(fast,expected[2]+base,B,base)==B,"F ACK");
    ck(!posix_fadvise(r,base,B,POSIX_FADV_DONTNEED),"drop any warm target folio");
    ck(pwrite(w,expected[1]+base+2000,113,base+2000)==113,"cold partial RMW S");
    unsigned char page[B];ck(pread(r,page,B,base)==B,"page before S fsync");
    ck(!memcmp(page,expected[1]+base,B),"all 4096 bytes including F suffix/prefix");
    ck(!fsync(w),"S durable");same(r,1,buf);ck(!syncfs(w),"full sync");
    close(fast);close(w);close(r);free(buf);ck(!umount("/mnt"),"clean native handoff");
    printf("FP_RMW_113B=PASS\n");stop(1);
}
'''
        q=d/'app.c';q.write_text(s);app=d/'app';sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',q,'-o',app],check=True)
        src=d/'src';ov.setup(src,f);ko=g.build(src,k)
        def boot(mode,first):
            rd=g.mkinit(d,expect,ko,app.read_bytes(),mode,0,first)
            try:return g.runvm(k,img,rd)
            finally:rd.unlink()
        log=boot(3,0)
        assert 'FP_RMW_113B=PASS' in log and 'FP_OVERLAY seq=2 vcn=2999' in log and 'FP_DRAIN actor=reuse seq=2' in log
        m.exact(img,origin,f,bitmap);h=hashlib.sha256(img.read_bytes()).digest();boot(1,1);assert hashlib.sha256(img.read_bytes()).digest()==h
        nf=d/'native';sp.run(['cc','-static','-O2','-Wall','-Werror',u.H.parent/'ownership-swap/guest_native_init.c','-o',nf],check=True)
        native=t.native_init(d,k,nf.read_bytes(),[final,m.logical(1)]);g.runvm(k,img,native,readonly=True)
        assert hashlib.sha256(img.read_bytes()).digest()==h
        print('FP_RMW_FULL_STOCK_PASS',hashlib.sha256(final).hexdigest(),flush=True)
if __name__=='__main__':main()
