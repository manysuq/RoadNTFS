#!/usr/bin/env python3
"""Matched 16 durable 8 KiB epochs with final unmount (regular QEMU media only).
Run with exclusive shared timing.lock. Do not mix integrity cuts into timings."""
from pathlib import Path
import tempfile,subprocess as sp,os,sys,shutil,re,json,statistics
from range_gate import generate,instrument,payload,typed,base,nt,B,HERE
def bench(repeats=3,*,generator=generate,builder=instrument,check_native_files=None):
    assert 1<=repeats<=9
    k=Path(os.environ['RK_SWAP_MODULES']).resolve();v,res=payload()
    with tempfile.TemporaryDirectory(prefix='rntfs-fair-range-') as name:
        t=Path(name);exe=t/'pid1'
        sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',HERE/'range_bench_init.c','-o',exe],check=True)
        f=generator(t,True,v,res);s=t/'module';builder(s,f);ko=base.build(s,k)
        old=f['image'];goal=bytearray(v[0])
        for e in range(16):
            for j,pg in enumerate((17+e%4,3000+e%4)):
                goal[pg*B:pg*B+B]=bytes((e*61+j*37+idx*11)%256 for idx in range(B))
        def init(native):
            d=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0)]
            if native:
                for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):
                    d.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
            else:d.append(('rust_ntfs.ko',0o100400,ko,0,0))
            out=t/f'{int(native)}.cpio.gz';out.write_bytes(typed.newc(d));return out
        rds={b:init(b) for b in (True,False)};runs=[]
        for j in range(repeats):
            for native in ((False,True) if j%2==0 else (True,False)):
                img=t/'case.img';shutil.copyfile(old,img);log=base.runvm(k,img,rds[native])
                m=re.search(r'RANGE_BENCH driver=(\w+) ([^\r\n]+)',log);assert m
                fields={key:int(value) for key,value in re.findall(r'(\w+)=(\d+)',m[2])}
                assert fields['epochs']==16 and fields['pwrites']==32 and fields['user_bytes']==16*2*B
                assert nt.cli('ntfscat',str(img),'/stream.bin')==goal
                assert nt.cli('ntfscat',str(img),'/$Bitmap')==nt.cli('ntfscat',str(old),'/$Bitmap')
                if check_native_files:check_native_files(img,native,f,v[0],res)
                runs.append(dict(driver=m[1],trial=j+1,**fields));img.unlink()
        summary={d:{key:statistics.median(r[key] for r in runs if r['driver']==d)
            for key in runs[0] if key not in ('driver','trial')} for d in ('ntfs3','road')}
        print(json.dumps({'scope':'QEMU TCG tmp regular file matched pwrite+fsync, not physical hardware',
                          'cases':runs,'median':summary},indent=2))
if __name__=='__main__':bench(int(sys.argv[1]) if len(sys.argv)>1 else 3)
