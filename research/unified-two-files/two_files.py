#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Two actual existing native inodes share a single typed decision sequence.
Secondary F-only records also preserve primary's fragmented mapping state."""
from pathlib import Path
import tempfile,subprocess as sp,os,random,hashlib,struct,sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'unified-range'))
import live_positive as v
import multi_unified as u
p=v.p;H=u.H;r=u.r;t=u.t;g=u.g;N=u.N;B=u.B
def guest(d):
    v.guest(d);q=d/'pid1.c';src=q.read_text()
    i=src.index('int main(void)');src=src[:i]+r'''static void extra(int fd,unsigned char *view,unsigned char *buf,unsigned k){
        unsigned offs[4]={110,0,4095,301},ns[4]={4,1,1,2};
        unsigned off=offs[k],n=ns[k];
        for(unsigned v=off;v<off+n;v++)for(unsigned j=0;j<B;j++)
            view[v*B+j]=(unsigned char)(j*31+v*23+k*13);
        ck(pwrite(fd,view+off*B,n*B,off*B)==(ssize_t)(n*B),"other inode fixed pwrite");
        ck(!fsync(fd),"other fsync");ck(!posix_fadvise(fd,0,0,POSIX_FADV_DONTNEED),"other refault");
        exact(fd,buf);ck(!memcmp(view,buf,N),"other retained native file");
    }
'''+src[i:]
    a=src.index('    if(mode==1){')
    src=src[:a]+r'''    int oth=open("/mnt/alias-probe.bin",O_RDWR|O_DSYNC);ck(oth>=0,"second native owner handle");
    unsigned char *ov=malloc(N);ck(ov!=NULL,"second full oracle");
    fd=open(mode==1?"/other-final":"/other-old",O_RDONLY);ck(fd>=0,"second oracle file");exact(fd,ov);close(fd);
    exact(oth,buf);ck(!memcmp(ov,buf,N),"second before any write");
    if(mode==1){close(oth);free(ov);}
'''+src[a:]
    src=src.replace('        struct req a=reqs[q];','        if(q==5){for(unsigned x=0;x<3;x++)extra(oth,ov,buf,x);same(r,0,expected[2]);}\n        struct req a=reqs[q];')
    # Primary now equals intermediate view, not initial bytes.
    src=src.replace('same(r,0,expected[2]);','exact(r,buf);ck(!memcmp(view,buf,N),"secondary F kept primary exact");')
    src=src.replace('    ck(!memcmp(view,expected[1],N),','''    extra(oth,ov,buf,3);fd=open("/other-final",O_RDONLY);ck(fd>=0,"final other");exact(fd,buf);close(fd);
    ck(!memcmp(ov,buf,N),"other matches external oracle");close(oth);free(ov);
    exact(r,buf);ck(!memcmp(buf,view,N),"primary preserved by final auxiliary F");
    ck(!memcmp(view,expected[1],N),''')
    q.write_text(src);out=d/'two-files'
    sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',q,'-o',out],check=True)
    return out.read_bytes()
def run():
    assert __debug__ and os.geteuid()!=0
    k=Path(os.environ['RK_SWAP_MODULES']).resolve();vals=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)]
    with tempfile.TemporaryDirectory(prefix='rntfs-two-files-') as name:
        d=Path(name);exe=guest(d);res=random.Random(93).randbytes(N)
        f=t.generate(d,True,vals,res);img=f['image'];ctl=f['ranges'][2];t.write_at(img,ctl,u.genesis(f)*2)
        origin=img.read_bytes();bitmap=r.nt.cli('ntfscat',str(img),'/$Bitmap')
        old_other=r.nt.cli('ntfscat',str(img),'/alias-probe.bin');other=bytearray(old_other)
        for tag,(off,n) in enumerate([(110,4),(0,1),(4095,1),(301,2)]):
            for q in range(off,off+n):other[q*B:(q+1)*B]=bytes((j*31+q*23+tag*13)&255 for j in range(B))
        raw_goal=bytearray(origin);base=f['al_lcn']*B;assert raw_goal[base:base+N]==old_other
        raw_goal[base:base+N]=other
        m=p.Oracle(f,vals[0],res)
        for tag,(typ,rs) in enumerate([('S',[(17,1),(3000,1)]),('F',[(2998,4)]),('F',[(0,1)]),('F',[(4095,1)]),('S',[(17,1),(2999,1)]),('F',[(2999,1)])],1):
            m.change(typ,rs,tag)
            for off,n in rs:
                for q in range(off,off+n):m.banks[m.side[q]][q*B:(q+1)*B]=bytes((j*37+q*19+tag*11)&255 for j in range(B))
        final=m.logical();spare=m.logical(1)
        src=d/'src';u.instrument(src,f);ko=g.build(src,k);dirs=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0)]
        for mode,first in [(3,0),(1,1)]:
            ents=dirs+[('init',0o100755,exe,0,0),('rust_ntfs.ko',0o100400,ko,0,0),('mode',0o100400,f'{mode} 0 {first}\n'.encode(),0,0),('other-final',0o100400,bytes(other),0,0),('other-old',0o100400,old_other,0,0)]
            ents.extend((f'expected-{i}',0o100400,b,0,0) for i,b in enumerate((vals[0],final,final)))
            rd=d/'guest.gz';rd.write_bytes(t.newc(ents));h=hashlib.sha256(img.read_bytes()).digest()
            try:log=g.runvm(k,img,rd)
            finally:rd.unlink()
            if mode==3:assert 'UNIFIED_LIVE_FULL_PASS' in log
            else:assert hashlib.sha256(img.read_bytes()).digest()==h
            m.exact(img,raw_goal,f,bitmap);assert r.nt.cli('ntfscat',str(img),'/alias-probe.bin')==other
        alias=r.nt.rec_decode(f['alias'],512);aux_id=r.nt.get(alias,44,'I');aux_seq=r.nt.get(alias,16,'H')
        with img.open('rb') as fd:
            fd.seek(ctl);mark=fd.read(B);assert fd.read(B)==mark
            assert mark[:8]==b'RNMF4K07' and struct.unpack_from('<IIQQQ',mark,40)==(7,7,30,10,2)
            fd.seek(ctl+4*B);desc=fd.read(B)
            assert desc[:8]==b'RNMFF007' and struct.unpack_from('<QH',desc,72)==(aux_id,aux_seq) and desc[256:768]==m.mask()
        q=d/'stock.c';n=(H.parent/'ownership-swap/guest_native_init.c').read_text()
        q.write_text(n.replace('same("/mnt/stream.bin","/target-expected");','same("/mnt/alias-probe.bin","/other-expected");same("/mnt/stream.bin","/target-expected");'))
        out=d/'stock';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',q,'-o',out],check=True)
        ents=dirs+[('init',0o100755,out.read_bytes(),0,0),('target-expected',0o100400,final,0,0),('scratch-expected',0o100400,spare,0,0),('other-expected',0o100400,bytes(other),0,0)]
        for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):
            ents.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
        rd=d/'native.gz';rd.write_bytes(t.newc(ents));h=hashlib.sha256(img.read_bytes()).digest()
        try:g.runvm(k,img,rd,readonly=True)
        finally:rd.unlink()
        assert hashlib.sha256(img.read_bytes()).digest()==h
        print('UNIFIED_TWO_INODE_STOCK_PASS','attempts=10','auxiliary_owner',aux_id,aux_seq,'primary',hashlib.sha256(final).hexdigest()[:16],'secondary',hashlib.sha256(other).hexdigest()[:16],flush=True)
if __name__=='__main__':run()
