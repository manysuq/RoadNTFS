#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""F ack overlay vs inline plus stock baseline: 1 MiB, 64 x 16 KiB, 64 fsyncs, full unmount.
Same workload and kernel; compare 3 rotated within-trial triples. No crash tests.
"""
from pathlib import Path
import tempfile,subprocess as sp,os,random,shutil,re,json,statistics,sys
import overlay as ov
import fair
u=ov.u;r=u.r;t=u.t;g=u.g;N=u.N;B=u.B;TX=64
def app(d):
    fair.guest(d);q=d/'app.c';s=q.read_text()
    old='else module("/rust_ntfs.ko",fixed?"typed_delay_ms=60000 unified_fixed=1":"typed_delay_ms=60000");'
    assert s.count(old)==1
    s=s.replace(old,'''else module("/rust_ntfs.ko", access("/off",F_OK)==0?"typed_delay_ms=60000 unified_fixed=1 fixed_session=1 fp_async=0":"typed_delay_ms=60000 unified_fixed=1 fixed_session=1 fp_async=1");''')
    s=s.replace('uint64_t start=ns(),fs=0;','uint64_t start=ns(),fs=0,lat[ITERS]={0};')
    s=s.replace('unsigned v=61+4*e;', 'uint64_t before=ns();unsigned v=61+4*e;')
    s=s.replace('fs=ns();','fs=ns();lat[e]=fs-before;')
    s=s.replace(' stop(1);return 0;', r''' printf("FP_LAT ns=");for(unsigned i=0;i<ITERS;i++)printf("%s%llu",i?",":"",(unsigned long long)lat[i]);printf("\n");
 stop(1);return 0;''')
    q.write_text(s);out=d/'same-pid';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',q,'-o',out],check=True)
    return out.read_bytes()
def run():
    assert __debug__ and os.geteuid()!=0
    k=Path(os.environ['RK_SWAP_MODULES']).resolve();v=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)]
    with tempfile.TemporaryDirectory(prefix='rntfs-foverlay-abc-') as name:
        d=Path(name);exe=app(d);reserve=random.Random(93).randbytes(N);f=t.generate(d,True,v,reserve);seed=f['image']
        t.write_at(seed,f['ranges'][2],u.genesis(f)*2);bitmap=r.nt.cli('ntfscat',str(seed),'/$Bitmap')
        src=d/'src';ov.setup(src,f);ko=g.build(src,k);goal=bytearray(v[0])
        for e in range(TX):
            pos=(61+e*4)*B;goal[pos:pos+4*B]=bytes((e*61+j*11+(j//B)*17)&255 for j in range(4*B))
        def init(which):
            ents=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0)]
            if which=='ntfs3':
                for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):ents.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
            else:
                ents += [('rust_ntfs.ko',0o100400,ko,0,0),('fixed',0o100400,b'1',0,0)]
                if which=='inline':ents.append(('off',0o100400,b'1',0,0))
            dst=d/f'{which}.gz';dst.write_bytes(t.newc(ents));return dst
        roots={k:init(k) for k in ('inline','overlay','ntfs3')};out=[]
        for i,order in enumerate([('inline','overlay','ntfs3'),('overlay','ntfs3','inline'),('ntfs3','inline','overlay')],1):
            for which in order:
                img=d/'case.img';shutil.copyfile(seed,img);log=g.runvm(k,img,roots[which])
                row=re.search(r'UNIFIED_FAIR driver=(\w+) ([^\r\n]+)',log);assert row and row[1]==('ntfs3' if which=='ntfs3' else 'F')
                nums={a:int(b) for a,b in re.findall(r'(\w+)=(\d+)',row[2])}
                assert nums['epochs']==nums['pwrites']==64 and nums['user_bytes']==1<<20
                assert r.nt.cli('ntfscat',str(img),'/stream.bin')==goal and r.nt.cli('ntfscat',str(img),'/lab-reserved.bin')==reserve and r.nt.cli('ntfscat',str(img),'/$Bitmap')==bitmap
                m=re.search(r'FP_LAT ns=([0-9,]+)',log);assert m
                lat=list(map(int,m[1].split(',')));assert len(lat)==TX and min(lat)>0
                rec=dict(trial=i,driver=which,first_ns=lat[0],median_ns=int(statistics.median(lat)),p95_ns=sorted(lat)[60],last_ns=lat[-1],epochs_ns=lat,**nums);out.append(rec);print('FP_ROW',json.dumps(rec),flush=True);img.unlink()
        for other in ('inline','ntfs3'):
            results=[next(z['total_ns'] for z in out if z['trial']==i and z['driver']=='overlay')/next(z['total_ns'] for z in out if z['trial']==i and z['driver']==other) for i in [1,2,3]]
            print('FP_MEDIAN_OVERLAY_VS',other,statistics.median(results),results,flush=True)
if __name__=='__main__':run()
