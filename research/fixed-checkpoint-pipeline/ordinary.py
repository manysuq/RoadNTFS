#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary live reads, overlapping sequential durable writes, native handoff and cold no-write."""
import pipeline as p
import normal_oracle
from pathlib import Path
import tempfile,subprocess as sp,random,hashlib,os
u=p.u;r=u.r;t=u.t;g=u.g;N=u.N;B=u.B
def main(unaligned=False):
    with tempfile.TemporaryDirectory(prefix='rntfs-f-pipe-') as name:
        d=Path(name);k=Path(os.environ['RK_SWAP_MODULES']).resolve();assert __debug__ and os.geteuid()!=0
        vals=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)];reserve=random.Random(93).randbytes(N)
        f=t.generate(d,True,vals,reserve);img=f['image'];t.write_at(img,f['ranges'][2],p.genesis(f)*2)
        origin=img.read_bytes();bitmap=r.nt.cli('ntfscat',str(img),'/$Bitmap')
        tx=[(17,1),(16,3),(3000,4),(3001,1),(4095,1),(4092,4),(17,1)]
        work=bytearray(vals[0]);snap=[bytes(work)];changed=set()
        edits=[(v*B,n*B) for v,n in tx]
        if unaligned:edits=[(17*B+2000,113),(17*B+2030,7),(18*B-3,11),(18*B+2,1),(N-1,1),(N-2*B+1,2*B-1),(17*B+1997,121)]
        for e,(start,size) in enumerate(edits):
            stop=start+size
            work[start:stop]=bytes(((p%B)*23+(p//B)*19+(e+1)*7)&255 for p in range(start,stop))
            for page in range(start//B,(stop-1)//B+1):changed.add(f['ranges'][0]+page*B)
            if e in (3,6):snap.append(bytes(work))
        s=(u.H.parent/'ownership-buffered/guest_buffered_init.c').read_text()
        a=s.index('    snprintf(arg,sizeof(arg),');b=s.index('    ck(syscall',a)
        s=s[:a]+'    snprintf(arg,sizeof(arg),"typed_delay_ms=60000");\n'+s[b:]
        s=s[:s.index('    ck(mmap(')]+r'''
    const unsigned edits[][2]={{17,1},{16,3},{3000,4},{3001,1},{4095,1},{4092,4},{17,1}};
    unsigned char *view=malloc(N);ck(view!=NULL,"expected intermediate");memcpy(view,expected[first],N);
    for(unsigned e=mode==3?0:4;e<(mode==3?4U:7U);e++){
        unsigned v=edits[e][0],n=edits[e][1];
        for(unsigned page=v;page<v+n;page++)for(unsigned j=0;j<B;j++)view[page*B+j]=(unsigned char)(j*23+page*19+(e+1)*7);
        ck(pwrite(w,view+v*B,n*B,(off_t)v*B)==(ssize_t)(n*B),"aligned sealed pwrite");
        ck(!fsync(w),"durable fsync");ck(!posix_fadvise(r,v*B,n*B,POSIX_FADV_DONTNEED),"evict range");
        exact(r,buf);ck(!memcmp(view,buf,N),"retained reader exact after each ACK");
    }
    ck(!memcmp(view,expected[mode==3?1:2],N),"external expected entire result");
    ck(!syncfs(w),"full sync");close(w);close(r);free(buf);free(view);
    ck(!umount("/mnt"),"ordinary native close");printf("P2_FULL_SESSION_PASS mode=%d\n",mode);stop(1);
}
'''
        if unaligned:
            a=s.index('    const unsigned edits[][2]=');b=s.index('    ck(!memcmp(view,expected[mode',a)
            s=s[:a]+r'''
    const unsigned edits[][2]={{17*B+2000,113},{17*B+2030,7},{18*B-3,11},{18*B+2,1},{N-1,1},{N-2*B+1,2*B-1},{17*B+1997,121}};
    unsigned char *view=malloc(N);ck(view!=NULL,"expected intermediate");memcpy(view,expected[first],N);
    for(unsigned e=mode==3?0:4;e<(mode==3?4U:7U);e++){
        unsigned start=edits[e][0],len=edits[e][1],stop=start+len;
        for(unsigned j=start;j<stop;j++)view[j]=(unsigned char)((j%B)*23+(j/B)*19+(e+1)*7);
        ck(pwrite(w,view+start,len,(off_t)start)==(ssize_t)len,"partial or cross-page sealed pwrite");
        ck(!fsync(w),"durable fsync");ck(!posix_fadvise(r,0,0,POSIX_FADV_DONTNEED),"evict all");
        exact(r,buf);ck(!memcmp(view,buf,N),"all data exact after partial durable ACK");
    }
'''+s[b:]
        q=d/'app.c';q.write_text(s);app=d/'app';sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',q,'-o',app],check=True)
        sdir=d/'src';p.setup(sdir,f);ko=g.build(sdir,k)
        def boot(mode,first):
            rd=g.mkinit(d,snap,ko,app.read_bytes(),mode,0,first)
            try:return g.runvm(k,img,rd)
            finally:rd.unlink()
        expected_control=normal_oracle.make(f,vals[0],[edits[:4],edits[4:]])
        for mode,first,expect_n in [(3,0,4),(4,1,3)]:
            log=boot(mode,first)
            assert 'P2_FULL_SESSION_PASS mode='+str(mode) in log and log.count('P2_ACK tx=')==expect_n and 'TYPED_UNCLEAN_SHUTDOWN=' not in log and 'WARNING:' not in log
            with img.open('rb') as raw:raw.seek(f['ranges'][2]);assert raw.read(t.CTL)==expected_control[first], 'complete actual disk control differs from independent OLD/NEW/marker oracle'
            assert r.nt.cli('ntfscat',str(img),'/stream.bin')==snap[first+1] and r.nt.cli('ntfscat',str(img),'/lab-reserved.bin')==reserve and r.nt.cli('ntfscat',str(img),'/$Bitmap')==bitmap
        # The same two dirty-guard blocks are now byte-for-byte clean, not exceptions.
        end=img.read_bytes();area=set(range(f['ranges'][2],f['ranges'][2]+t.CTL,B));diff={i for i in range(0,len(end),B) if end[i:i+B]!=origin[i:i+B]};assert diff-changed<=area
        h=hashlib.sha256(end).digest();boot(1,2);assert hashlib.sha256(img.read_bytes()).digest()==h
        nf=d/'native';sp.run(['cc','-static','-O2','-Wall','-Werror',u.H.parent/'ownership-swap/guest_native_init.c','-o',nf],check=True)
        native=t.native_init(d,k,nf.read_bytes(),[snap[2],reserve]);g.runvm(k,img,native,readonly=True);assert hashlib.sha256(img.read_bytes()).digest()==h
        print('P2_NORMAL_NATIVE_PASS','partial' if unaligned else 'aligned',hashlib.sha256(snap[2]).hexdigest(),len(diff),flush=True)
if __name__=='__main__':
    import sys
    main('--partial' in sys.argv)
