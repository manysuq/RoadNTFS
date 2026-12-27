#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
from pathlib import Path
import tempfile,sys,os,subprocess as sp,random,shutil,hashlib,json,re,statistics
import instrument as inst
D=inst.D
sys.path.insert(0,str(D.parent/'packed-baseline'))
import paired as base
r,t,g,N,B=base.r,base.t,base.g,base.N,base.B
def app(d):
    code=(D.parent/'ownership-range/range_bench_init.c').read_text().split('int main(void)')[0]+(D/'guest.c').read_text().replace('GEN_FLAGS',base.FLAGS)
    c=d/'init.c';e=d/'app';c.write_text(code)
    sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror','-Wno-misleading-indentation',c,'-o',e],check=True)
    return e.read_bytes()
def run(bench):
    assert __debug__ and os.geteuid()!=0;k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    v=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)];sec=random.Random(93).randbytes(N)
    with tempfile.TemporaryDirectory(prefix='rntfs-synthetic-2-files-')as tmp:
        d=Path(tmp);exe=app(d);f=t.generate(d,True,v,sec);img=f['image'];arena=d/'arena';arena.write_bytes(bytes((2+18+4096)*B))
        r.nt.cli('ntfscp','-q',str(img),str(arena),'/.rustntfs-journal')
        bit=r.nt.cli('ntfscat',str(img),'/$Bitmap');src=d/'src';inst.setup(src);ko=g.build(src,k);goals=[bytearray(v[0]),bytearray(sec)]
        for lane in (0,1):
            for e in range(24):
                a=(43+4*(e%17))*B;goals[lane][a:a+4*B]=bytes((lane*83+e*41+j*13+(j//B)*17)&255 for j in range(4*B))
        def init(which,check=False):
            ents=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0)]
            if which=='ntfs3':
                for p in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):ents.append((Path(p).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/p]),0,0))
            else:ents.append(('rust_ntfs.ko',0o100400,ko,0,0))
            if which in ('prepare','cohort'):ents.append((which,0o100400,b'1',0,0))
            if check:ents.append(('check',0o100400,b'1',0,0))
            rd=d/(which+'.gz');rd.write_bytes(t.newc(ents));return rd
        modes=['separate','cohort','ntfs3']
        rds={m:init(m,not bench)for m in modes};g.runvm(k,img,init('prepare'));cases=[]
        rawseed=img.read_bytes()
        mft=r.nt.data(r.nt.rec_decode(rawseed[r.nt.get(rawseed,48,'Q')*B:r.nt.get(rawseed,48,'Q')*B+1024],512))[3]
        identity=int(re.search(r'Dumping Inode (\d+)',r.nt.cli('ntfsinfo','-F','/.rustntfs-journal',str(img)).decode())[1])
        jo=r.nt.mapstart(mft,identity*1024,1024,B);jr=r.nt.data(r.nt.rec_decode(rawseed[jo:jo+1024],512))[3]
        assert len(jr)==1 and jr[0][0]==0 and jr[0][2]==2+18+4096
        if not bench:
            xx=d/'stock-reader';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',D.parent/'ownership-swap/guest_native_init.c','-o',xx],check=True)
            nativerd=t.native_init(d,k,xx.read_bytes(),goals)

        for trial in range(3 if bench else 1):
            for m in (modes[trial:]+modes[:trial] if bench else ['cohort']):
                q=d/'case.img';shutil.copyfile(img,q);log=g.runvm(k,q,rds[m])
                assert 'SWAP_GUEST=PASS' in log and 'WARNING:' not in log and 'BUG:' not in log
                for n,z in [('stream.bin',goals[0]),('lab-reserved.bin',goals[1]),('$Bitmap',bit)]:assert r.nt.cli('ntfscat',str(q),'/'+n)==z
                if m!='ntfs3':
                    disk=q.read_bytes();proof=bytearray(rawseed)
                    for off,z in zip(f['ranges'],goals):proof[off:off+len(z)]=z
                    joff=jr[0][1]*B;jlen=jr[0][2]*B;proof[joff:joff+jlen]=disk[joff:joff+jlen]
                    assert disk==proof,'unaccounted write in native image: '+str(next(i for i,(a,b) in enumerate(zip(disk,proof))if a!=b))
                    if not bench:
                        stockout=g.runvm(k,q,nativerd,readonly=True);assert 'SWAP_NTFS3_READONLY=PASS' in stockout and q.read_bytes()==disk
                raw=re.search(r'CO_TIME ([^\r\n]+)',log);assert raw
                a={x:int(v)for x,v in re.findall(r'(\w+)=(\d+)',raw[1])};cl=[tuple(map(int,r))for r in re.findall(r'CO_ACK owner=(\d+) e=(\d+) ns=(\d+)',log)]
                assert [(i,e)for i,e,_ in cl]==[(i,e)for i in range(2)for e in range(24)]
                groups=re.findall(r'MULTI_COHORT pairs=(\d+) solo=(\d+)',log)
                if m!='ntfs3':
                    wb=re.search(r'RNTFS_BUFFERED calls=48 bytes=786432 wb_epochs=(\d+) wb_members=48 wb_pages=192 errors=0',log);assert wb
                    pairs=int(groups[0][0]) if groups else 0
                    assert int(wb[1])==48-pairs,(m,wb[1],groups)
                    if m=='cohort':assert len(groups)==1 and pairs>0 and 2*pairs+int(groups[0][1])<=48,groups
                row=dict(trial=trial+1,mode=m,**a,ack_ns=[x for _,_,x in cl],group=[int(v)for v in groups[0]] if groups else [])
                print('COHORT_ROW',json.dumps(row),flush=True);cases.append(row);q.unlink()
        for other in ['separate','ntfs3'] if bench else []:
            ratios=[next(z['total_ns']for z in cases if z['mode']=='cohort' and z['trial']==i)/next(z['total_ns']for z in cases if z['mode']==other and z['trial']==i)for i in (1,2,3)];print('COHORT_RATIO',other,statistics.median(ratios),ratios,flush=True)
        print('COHORT_ORDINARY_PASS',bench,[hashlib.sha256(z).hexdigest()for z in goals],flush=True)
if __name__=='__main__':run('--bench' in sys.argv[1:])
