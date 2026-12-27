#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare the unmodified repository's existing packed buffered DATA WAL with
stock ntfs3 on the exact same native seed and 64x16KiB byte/flush workload.
No new driver code, typed S selector, or real devices are involved.
"""
from pathlib import Path
import tempfile,subprocess as sp,os,random,shutil,re,json,statistics,sys
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'unified-range'))
import fair
u=fair.u;r=u.r;t=u.t;g=u.g;N=u.N;B=u.B;TX=64
FLAGS='experimental_redo_epoch,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_packed,experimental_redo_buffered,experimental_redo_buffered_arena'
def app(d):
    fair.guest(d);q=d/'app.c';s=q.read_text()
    s=r.replace1(s,' int fixed=access("/fixed",F_OK)==0;', ' int init=access("/prepare",F_OK)==0;')
    s=r.replace1(s,'else module("/rust_ntfs.ko",fixed?"typed_delay_ms=60000 unified_fixed=1":"typed_delay_ms=60000");','else module("/rust_ntfs.ko","");')
    s=r.replace1(s,'native?"iocharset=utf8":"experimental_overwrite"', 'native?"iocharset=utf8":init?"experimental_redo_async_init,'+FLAGS+'":"experimental_redo_async,'+FLAGS+'"')
    s=r.replace1(s,' int f=open("/mnt/stream.bin",O_RDWR);',' if(init){ck(!umount("/mnt"),"prepared native clean close");stop(1);}\n int f=open("/mnt/stream.bin",O_RDWR);')
    s=r.replace1(s,'native?"ntfs3":fixed?"F":"S"','native?"ntfs3":"generic"')
    # Same binary and virtual device for the two buffered policies and native.
    # A full-page overwrite can avoid initial folio hydration; all three
    # still perform identical application I/O, fsyncs and final drain.
    s=r.replace1(s,' int init=access("/prepare",F_OK)==0;', ' int init=access("/prepare",F_OK)==0, fast=access("/fullpage",F_OK)==0;')
    s=r.replace1(s,'"experimental_redo_async,'+FLAGS+'"', 'fast?"experimental_redo_async,'+FLAGS+',experimental_redo_buffered_full_page":"experimental_redo_async,'+FLAGS+'"')
    s=r.replace1(s,'native?"ntfs3":"generic"','native?"ntfs3":fast?"fullpage":"generic"')
    s=r.replace1(s,'uint64_t start=ns(),fs=0;','uint64_t start=ns(),fs=0,lat[ITERS]={0};')
    s=r.replace1(s,'unsigned v=61+4*e;','uint64_t before=ns();unsigned v=61+4*e;')
    s=r.replace1(s,'fs=ns();','fs=ns();lat[e]=fs-before;')
    s=r.replace1(s,' stop(1);return 0;', r''' printf("PACK_LAT ns=");for(unsigned i=0;i<ITERS;i++)printf("%s%llu",i?",":"",(unsigned long long)lat[i]);printf("\n");
 stop(1);return 0;''')
    q.write_text(s);out=d/'same-pid';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',q,'-o',out],check=True)
    return out.read_bytes()
def run(fullpage=False):
    assert __debug__ and os.geteuid()!=0
    k=Path(os.environ['RK_SWAP_MODULES']).resolve();v=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)]
    with tempfile.TemporaryDirectory(prefix='rntfs-generic-paired-') as name:
        d=Path(name);exe=app(d);reserve=random.Random(93).randbytes(N);f=t.generate(d,True,v,reserve);seed=f['image']
        arena=d/'new-arena';arena.write_bytes(bytes((2+18+4096)*B));r.nt.cli('ntfscp','-q',str(seed),str(arena),'/.rustntfs-journal')
        bitmap=r.nt.cli('ntfscat',str(seed),'/$Bitmap')
        src=d/'src';src.mkdir();root=D.parents[1]
        for x in root.iterdir():
            if x.is_file() and (x.suffix in ('.rs','.h','.c') or x.name=='Makefile'):shutil.copyfile(x,src/x.name)
        ko=g.build(src,k);goal=bytearray(v[0])
        for e in range(TX):
            pos=(61+e*4)*B;goal[pos:pos+4*B]=bytes((e*61+j*11+(j//B)*17)&255 for j in range(4*B))
        def init(which):
            ents=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0)]
            if which=='ntfs3':
                for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):ents.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
            else:
                ents.append(('rust_ntfs.ko',0o100400,ko,0,0))
                if which=='fullpage':ents.append(('fullpage',0o100400,b'1',0,0))
                if which=='prep':ents.append(('prepare',0o100400,b'1',0,0))
            dst=d/f'{which}.gz';dst.write_bytes(t.newc(ents));return dst
        roots={k:init(k) for k in ('prep','generic','fullpage','ntfs3')};out=[]
        g.runvm(k,seed,roots['prep']);assert r.nt.cli('ntfscat',str(seed),'/stream.bin')==v[0] and r.nt.cli('ntfscat',str(seed),'/$Bitmap')==bitmap
        orders=[('generic','fullpage','ntfs3'),('fullpage','ntfs3','generic'),('ntfs3','generic','fullpage')] if fullpage else [('generic','ntfs3'),('ntfs3','generic'),('generic','ntfs3')]
        for i,order in enumerate(orders,1):
            for which in order:
                img=d/'case.img';shutil.copyfile(seed,img);log=g.runvm(k,img,roots[which])
                row=re.search(r'UNIFIED_FAIR driver=(\w+) ([^\r\n]+)',log);assert row and row[1]==which
                nums={a:int(b) for a,b in re.findall(r'(\w+)=(\d+)',row[2])}
                assert nums['epochs']==nums['pwrites']==TX and nums['user_bytes']==TX*4*B
                assert r.nt.cli('ntfscat',str(img),'/stream.bin')==goal and r.nt.cli('ntfscat',str(img),'/lab-reserved.bin')==reserve and r.nt.cli('ntfscat',str(img),'/$Bitmap')==bitmap
                m=re.search(r'PACK_LAT ns=([0-9,]+)',log);assert m
                times=list(map(int,m[1].split(',')));assert len(times)==TX and min(times)>0
                rec=dict(trial=i,driver=which,first_ns=times[0],median_ns=int(statistics.median(times)),p95_ns=sorted(times)[60],epochs_ns=times,**nums);out.append(rec);print('PACK_ROW',json.dumps(rec),flush=True);img.unlink()
        ratios=[next(z['total_ns'] for z in out if z['trial']==i and z['driver']=='generic')/next(z['total_ns'] for z in out if z['trial']==i and z['driver']=='ntfs3') for i in [1,2,3]]
        print('PACK_MEDIAN',statistics.median(ratios),ratios,flush=True)
        if fullpage:
            for other in ['generic','ntfs3']:
                ratios=[next(z['total_ns'] for z in out if z['trial']==i and z['driver']=='fullpage')/next(z['total_ns'] for z in out if z['trial']==i and z['driver']==other) for i in [1,2,3]]
                print('FULLPAGE_MEDIAN_VS',other,statistics.median(ratios),ratios,flush=True)
if __name__=='__main__':run('--fullpage' in sys.argv[1:])
