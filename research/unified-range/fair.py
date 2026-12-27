#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Cross-family/stock comparison on one identical clean split seed.
The exact same guest application/backend flags/write order is used for all
three; only the selected module changes. Include native HOME through unmount."""
from pathlib import Path
import tempfile,subprocess as sp,os,random,shutil,re,json,statistics,sys
import positive as p
u=p.u;H=u.H;r=u.r;t=u.t;g=u.g;N=u.N;B=u.B;TX=64
def guest(d):
    src=(H.parent/'ownership-range/range_bench_init.c').read_text()
    src=src.replace('#define ITERS 16','#define ITERS 64')
    src=src.replace(' int native=access',' int fixed=access("/fixed",F_OK)==0;\n int native=access')
    src=src.replace('else module("/rust_ntfs.ko","typed_delay_ms=60000");','else module("/rust_ntfs.ko",fixed?"typed_delay_ms=60000 unified_fixed=1":"typed_delay_ms=60000");')
    src=src.replace('unsigned char page[B];','unsigned char page[4*B];')
    a=src.index('   for(unsigned k=0;k<2;k++){');b=src.index('   ck(!fsync',a)
    src=src[:a]+'''   unsigned v=61+4*e;
   for(unsigned j=0;j<sizeof(page);j++)page[j]=(unsigned char)(e*61+j*11+(j/B)*17);
   ck(pwrite(f,page,sizeof(page),(off_t)v*B)==(ssize_t)sizeof(page),"16 KiB pwrite");
'''+src[b:]
    src=src.replace('RANGE_BENCH driver=%s epochs=%u pwrites=32','UNIFIED_FAIR driver=%s epochs=%u pwrites=%u')
    src=src.replace('native?"ntfs3":"road",ITERS,ITERS*B*2,','native?"ntfs3":fixed?"F":"S",ITERS,ITERS,ITERS*B*4,')
    q=d/'app.c';q.write_text(src);out=d/'app'
    sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',q,'-o',out],check=True)
    return out.read_bytes()
def run():
    assert __debug__ and os.geteuid()!=0
    k=Path(os.environ['RK_SWAP_MODULES']).resolve();v=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)]
    with tempfile.TemporaryDirectory(prefix='rntfs-triple-fsync-') as name:
        d=Path(name);app=guest(d);res=random.Random(93).randbytes(N)
        f=t.generate(d,True,v,res);seed=f['image'];t.write_at(seed,f['ranges'][2],u.genesis(f)*2)
        oldbits=r.nt.cli('ntfscat',str(seed),'/$Bitmap')
        src=d/'src';u.instrument(src,f);ko=g.build(src,k);goal=bytearray(v[0]);Sres=bytearray(res)
        for e in range(TX):
            pg=61+4*e;pos=pg*B;Sres[pos:pos+4*B]=v[0][pos:pos+4*B]
            goal[pos:pos+4*B]=bytes((e*61+j*11+(j//B)*17)&255 for j in range(4*B))
        def init(which):
            ents=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,app,0,0)]
            if which=='ntfs3':
                for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):
                    ents.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
            else:
                ents.append(('rust_ntfs.ko',0o100400,ko,0,0))
                if which=='F':ents.append(('fixed',0o100400,b'1',0,0))
            q=d/f'{which}.gz';q.write_bytes(t.newc(ents));return q
        rds={k:init(k) for k in ('S','F','ntfs3')};runs=[]
        for i,order in enumerate([('S','F','ntfs3'),('F','ntfs3','S'),('ntfs3','S','F')],1):
            for which in order:
                img=d/'case.img';shutil.copyfile(seed,img);log=g.runvm(k,img,rds[which])
                vout=re.search(r'UNIFIED_FAIR driver=(\w+) ([^\r\n]+)',log);assert vout and vout[1]==which
                a={key:int(value) for key,value in re.findall(r'(\w+)=(\d+)',vout[2])}
                assert a['epochs']==a['pwrites']==TX and a['user_bytes']==TX*4*B
                assert r.nt.cli('ntfscat',str(img),'/stream.bin')==goal and r.nt.cli('ntfscat',str(img),'/$Bitmap')==oldbits
                assert r.nt.cli('ntfscat',str(img),'/lab-reserved.bin')==(Sres if which=='S' else res)
                row=dict(trial=i,driver=which,**a);runs.append(row);img.unlink()
                print('FAIR_ROW',json.dumps(row),flush=True)
        for which in ('S','F'):
            ratios=[]
            for q in range(1,4):
                z={x['driver']:x['total_ns'] for x in runs if x['trial']==q};ratios.append(z[which]/z['ntfs3'])
            print('FAIR_MEDIAN',which,statistics.median(ratios),ratios,flush=True)
if __name__=='__main__':run()
