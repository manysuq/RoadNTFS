#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Regular whole-file reads interleaved with fixed four-page overwrites.
Two treatment arms use the identical module and original VFS writeback barrier.
All disk counters exclude the initial 16 MiB cache warmup and include clean umount.
"""
from pathlib import Path
import tempfile,subprocess as sp,os,random,shutil,re,json,statistics,sys
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'fixed-session-open'))
import fixed_session as fg
import fair
u=fg.u;r=u.r;t=u.t;g=u.g;N=u.N;B=u.B;TX=8
def setup(src,f):
    fg.setup(src,f)
    p=src/'guest_swap_kernel.h';s=p.read_text()
    s=r.replace1(s,'static bool fixed_session=true;','static bool fx_narrow=true;\nmodule_param(fx_narrow,bool,0400);\nstatic bool fixed_session=true;')
    s=r.replace1(s,'if(!rc)rc=invalidate_inode_pages2_range(mapping,r.off/B,r.off/B+r.n-1);', '''if(!rc){
        /* Flush all older dirty buffered writes and preserve error reporting.
         * F changes DATA in place and does not change size, runlist or the
         * contents of any other VCN. Under the existing inode+invalidate
         * locks only these pagecache indices can become stale. */
        if(fx_narrow)rc=invalidate_inode_pages2_range(mapping,r.off/B,r.off/B+r.n-1);
        else rc=invalidate_inode_pages2(mapping);
    }''')
    p.write_text(s)
def app(d):
    fair.guest(d);q=d/'app.c';s=q.read_text().replace('#define ITERS 64','#define ITERS 8')
    s=r.replace1(s,'else module("/rust_ntfs.ko",fixed?"typed_delay_ms=60000 unified_fixed=1":"typed_delay_ms=60000");','''else module("/rust_ntfs.ko",access("/all",F_OK)==0?"typed_delay_ms=60000 unified_fixed=1 fx_narrow=0":"typed_delay_ms=60000 unified_fixed=1 fx_narrow=1");''')
    s=r.replace1(s,' struct io p=used();',''' enum {LEN=16U<<20}; unsigned char *expect=malloc(LEN),*readback=malloc(LEN);
 ck(expect&&readback,"readback buffers");ck(pread(f,expect,LEN,0)==LEN,"warm exact full length");
 struct io p=used();''')
    s=r.replace1(s,'   ck(!fsync(f),"fsync");fs=ns();','''   ck(!fsync(f),"fsync");
   memcpy(expect+(size_t)v*B,page,sizeof(page));
   ck(pread(f,readback,LEN,0)==LEN&&!memcmp(expect,readback,LEN),"entire mounted file after overwrite");
   fs=ns();''')
    q.write_text(s);out=d/'same-pid';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',q,'-o',out],check=True)
    return out.read_bytes()
def run():
    assert __debug__ and os.geteuid()!=0
    k=Path(os.environ['RK_SWAP_MODULES']).resolve();v=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)]
    with tempfile.TemporaryDirectory(prefix='rntfs-fcache-') as name:
        d=Path(name);exe=app(d);reserve=random.Random(93).randbytes(N);f=t.generate(d,True,v,reserve);seed=f['image']
        t.write_at(seed,f['ranges'][2],u.genesis(f)*2);bitmap=r.nt.cli('ntfscat',str(seed),'/$Bitmap')
        src=d/'src';setup(src,f);ko=g.build(src,k);goal=bytearray(v[0])
        for e in range(TX):
            pos=(61+e*4)*B;goal[pos:pos+4*B]=bytes((e*61+j*11+(j//B)*17)&255 for j in range(4*B))
        def init(which):
            ents=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0)]
            if which=='ntfs3':
                for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):ents.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
            else:
                ents += [('rust_ntfs.ko',0o100400,ko,0,0),('fixed',0o100400,b'1',0,0)]
                if which=='all':ents.append(('all',0o100400,b'1',0,0))
            dst=d/f'{which}.gz';dst.write_bytes(t.newc(ents));return dst
        roots={k:init(k) for k in ('all','range','ntfs3')};out=[]
        for i,order in enumerate([('all','range','ntfs3'),('range','ntfs3','all'),('ntfs3','all','range')],1):
            for which in order:
                img=d/'case.img';shutil.copyfile(seed,img);log=g.runvm(k,img,roots[which])
                row=re.search(r'UNIFIED_FAIR driver=(\w+) ([^\r\n]+)',log);assert row and row[1]==('ntfs3' if which=='ntfs3' else 'F')
                nums={a:int(b) for a,b in re.findall(r'(\w+)=(\d+)',row[2])}
                assert nums['epochs']==nums['pwrites']==TX and nums['user_bytes']==TX*4*B
                assert r.nt.cli('ntfscat',str(img),'/stream.bin')==goal and r.nt.cli('ntfscat',str(img),'/lab-reserved.bin')==reserve and r.nt.cli('ntfscat',str(img),'/$Bitmap')==bitmap
                rec=dict(trial=i,driver=which,verified_read_bytes=N*TX,**nums);out.append(rec);print('FC_ROW',json.dumps(rec),flush=True);img.unlink()
        for other in ('all','ntfs3'):
            results=[next(z['total_ns'] for z in out if z['trial']==i and z['driver']=='range')/next(z['total_ns'] for z in out if z['trial']==i and z['driver']==other) for i in [1,2,3]]
            print('FC_MEDIAN_RANGE_VS',other,statistics.median(results),results,flush=True)
if __name__=='__main__':run()
