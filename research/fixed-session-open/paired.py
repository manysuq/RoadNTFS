#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""F-guard A/B and stock baseline: 1 MiB, 64 x 16 KiB, 64 fsyncs, full unmount.
Same workload and kernel; compare 3 rotated within-trial triples. No crash tests.
"""
from pathlib import Path
import tempfile,subprocess as sp,os,random,shutil,re,json,statistics,sys
import fixed_session as fg
import fair
u=fg.u;r=u.r;t=u.t;g=u.g;N=u.N;B=u.B;TX=64
def app(d):
    fair.guest(d);q=d/'app.c';s=q.read_text()
    old='else module("/rust_ntfs.ko",fixed?"typed_delay_ms=60000 unified_fixed=1":"typed_delay_ms=60000");'
    assert s.count(old)==1
    s=s.replace(old,'''else module("/rust_ntfs.ko", access("/off",F_OK)==0?"typed_delay_ms=60000 unified_fixed=1 fixed_session=0":"typed_delay_ms=60000 unified_fixed=1 fixed_session=1");''')
    q.write_text(s);out=d/'same-pid';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',q,'-o',out],check=True)
    return out.read_bytes()
def run():
    assert __debug__ and os.geteuid()!=0
    k=Path(os.environ['RK_SWAP_MODULES']).resolve();v=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)]
    with tempfile.TemporaryDirectory(prefix='rntfs-fguard-abc-') as name:
        d=Path(name);exe=app(d);reserve=random.Random(93).randbytes(N);f=t.generate(d,True,v,reserve);seed=f['image']
        t.write_at(seed,f['ranges'][2],u.genesis(f)*2);bitmap=r.nt.cli('ntfscat',str(seed),'/$Bitmap')
        src=d/'src';fg.setup(src,f);ko=g.build(src,k);goal=bytearray(v[0])
        for e in range(TX):
            pos=(61+e*4)*B;goal[pos:pos+4*B]=bytes((e*61+j*11+(j//B)*17)&255 for j in range(4*B))
        def init(which):
            ents=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0)]
            if which=='ntfs3':
                for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):ents.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
            else:
                ents += [('rust_ntfs.ko',0o100400,ko,0,0),('fixed',0o100400,b'1',0,0)]
                if which=='old':ents.append(('off',0o100400,b'1',0,0))
            dst=d/f'{which}.gz';dst.write_bytes(t.newc(ents));return dst
        roots={k:init(k) for k in ('old','held','ntfs3')};out=[]
        for i,order in enumerate([('old','held','ntfs3'),('held','ntfs3','old'),('ntfs3','old','held')],1):
            for which in order:
                img=d/'case.img';shutil.copyfile(seed,img);log=g.runvm(k,img,roots[which])
                row=re.search(r'UNIFIED_FAIR driver=(\w+) ([^\r\n]+)',log);assert row and row[1]==('ntfs3' if which=='ntfs3' else 'F')
                nums={a:int(b) for a,b in re.findall(r'(\w+)=(\d+)',row[2])}
                assert nums['epochs']==nums['pwrites']==64 and nums['user_bytes']==1<<20
                assert r.nt.cli('ntfscat',str(img),'/stream.bin')==goal and r.nt.cli('ntfscat',str(img),'/lab-reserved.bin')==reserve and r.nt.cli('ntfscat',str(img),'/$Bitmap')==bitmap
                rec=dict(trial=i,driver=which,**nums);out.append(rec);print('FG_ROW',json.dumps(rec),flush=True);img.unlink()
        for other in ('old','ntfs3'):
            results=[next(z['total_ns'] for z in out if z['trial']==i and z['driver']=='held')/next(z['total_ns'] for z in out if z['trial']==i and z['driver']==other) for i in [1,2,3]]
            print('FG_MEDIAN_HELD_VS',other,statistics.median(results),results,flush=True)
if __name__=='__main__':run()
