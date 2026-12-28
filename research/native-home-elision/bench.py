#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary fixed-layout synthetic QEMU overwrites; no external image input."""
from pathlib import Path
import tempfile,sys,os,re,subprocess as sp,random,json,shutil
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'mount-owner-clocks'))
import many
import importlib.util
spec=importlib.util.spec_from_file_location('rotation_runner',D.parent/'mount-owner-clocks/positive.py')
positive=importlib.util.module_from_spec(spec);spec.loader.exec_module(positive)
import check_v4 as c
B=c.B; t,nt,g=c.t,c.nt,c.g
PROFILES=['disjoint','half-overlap','repeat','stream','partial-overlap']
def operation(p,e):
    if p==3:return e*32*B,32*B
    if p==4:return (61+2*(e%2))*B+133,3*B+217
    return (61+4*e if p==0 else 61+2*(e%2) if p==1 else 61)*B,4*B
def run(module,profiles,trials):
    assert __debug__ and os.geteuid()!=0 and module.is_file() and not module.is_symlink()
    k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    orders=[('base','elide','ntfs3'),('elide','ntfs3','base'),('ntfs3','base','elide')]
    with tempfile.TemporaryDirectory(prefix='rntfs-home-normal-') as name:
        d=Path(name);ko=module.read_bytes()
        s=(D.parent/'ownership-range/range_bench_init.c').read_text().split('int main(void)')[0]
        s+=(D/'ordinary_bench.c').read_text().replace('GEN_FLAGS',c.sf.bas.base.FLAGS)
        exe=positive.compile_(d,'bench',s)
        def init(which,p):
            es=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0)]
            if which=='ntfs3':
                for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):
                    es.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
            else:
                es.append(('rust_ntfs.ko',0o100400,ko,0,0))
                if which in ('prepare','elide'):es.append((which,0o100444,b'1',0,0))
            if p:es.append(('p'+str(p),0o100444,b'1',0,0))
            dst=d/f'{which}-{p}.gz';dst.write_bytes(t.newc(es));return dst
        roots={(w,p):init(w,p) for p in profiles for w in orders[0]}
        vals=[random.Random(seed).randbytes(c.N)for seed in (3102,8673,404)]
        other=random.Random(93).randbytes(c.N)
        f=t.generate(d,True,vals,other);image=f['image']
        arena=d/'new-arena';arena.write_bytes(bytes(4120*B))
        nt.cli('ntfscp','-q',str(image),str(arena),'/.rustntfs-journal')
        bitmap=nt.cli('ntfscat',str(image),'/$Bitmap')
        g.runvm(k,image,init('prepare',0))
        owner=f['ids'][0];raw0=image.read_bytes();oldtime=c.sf.counts(raw0,owner)[3]
        for p in profiles:
            goal=bytearray(vals[0]);steps=128 if p==3 else 64
            expect=0;prev=set()
            for e in range(steps):
                off,n=operation(p,e)
                goal[off:off+n]=bytes((e*61+j*11+(j//B)*17)&255 for j in range(n))
                pages=set(range(off//B,(off+n+B-1)//B));expect+=len(prev & pages);prev=pages
            for trial,order in enumerate(orders[:trials],1):
                for which in order:
                    path=d/'case.img';shutil.copyfile(image,path);log=g.runvm(k,path,roots[(which,p)])
                    m=re.search(r'HOME_TIME ([^\r\n]+)',log);assert m
                    nums={a:int(b)for a,b in re.findall(r'(\w+)=(\d+)',m[1])}
                    assert nums['profile']==p and nums['calls']==steps and nums['mt']==nums['ct']
                    now=c.sf.counts(path.read_bytes(),owner)[3]
                    assert now[0]==oldtime[0] and now[1:3]==(nums['mt'],nums['ct']) and now[1]!=oldtime[1]
                    for file,expected in [('stream.bin',goal),('lab-reserved.bin',other),('/$Bitmap',bitmap)]:
                        assert nt.cli('ntfscat',str(path),'/'+file.lstrip('/'))==expected
                    lats=list(map(int,re.search(r'HOME_LAT ns=([0-9,]+)',log)[1].split(',')));assert len(lats)==steps and min(lats)>0
                    omitted=None;epochs=None
                    if which!='ntfs3':
                        omitted=int(re.search(r'RNTFS_HOME_ELISION pages=(\d+)',log)[1])
                        expected=expect if which=='elide' else 0
                        assert omitted==expected,(p,which,omitted,expected)
                        epochs=int(re.search(r'RNTFS_REDO_ARENA .*? epochs=(\d+)',log)[1])
                        if p!=3: assert epochs==steps
                    print('HOME_ROW',json.dumps(dict(trial=trial,mode=which,workload=PROFILES[p],omitted=omitted,epochs=epochs,latencies_ns=lats,**nums)),flush=True)
                    path.unlink()
if __name__=='__main__':
    import argparse
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--module',type=Path,required=True)
    a.add_argument('--profiles',nargs='+',choices=PROFILES,default=PROFILES)
    a.add_argument('--trials',type=int,choices=(1,3),default=3);args=a.parse_args()
    run(args.module,[PROFILES.index(p)for p in args.profiles],args.trials)
