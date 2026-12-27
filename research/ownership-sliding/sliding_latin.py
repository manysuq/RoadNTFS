#!/usr/bin/env python3
"""Compare on identically generated private media. Includes native HOME at
unmount. Does not benchmark using a probe mount, power cut or real device."""
from pathlib import Path
import tempfile,subprocess as sp,statistics as st,os,struct,fcntl,re,sys,json,shutil
import sliding_gate as sl
from pathlib import Path
tt=sl;pg=sl.pg;rg=sl.rg;nt=sl.nt;B=sl.B;N=4096;K=64
# Prior strategy and independent exact model are supplied from the pinned
# private comparative worktree. No external media or module is accepted.
ref=Path(os.environ['SLIDING_TURNOVER_REF']).resolve()
expected='b6147e84554837db2a3e1f21e687ad1d6371cc50'
assert sp.check_output(['git','-C',str(ref),'rev-parse','HEAD'],text=True).strip()==expected
assert not sp.check_output(['git','-C',str(ref),'diff','HEAD','--','research/ownership-turnover'],text=True)
sys.path.insert(0,str(ref/'research/ownership-turnover'))
import turnover_bench as legacy

def slide_goal(original,res,E):
    T=list(range(N));Q=list(range(N,N+K));target=bytearray(original);spare=bytearray(res)
    for e,ed in enumerate(E):
        picked=[Q.index(a) if a in Q else None for a in ed];free=iter(j for j in range(K) if j not in picked)
        for k,(v,j)in enumerate(zip(ed,[next(free) if j is None else j for j in picked])):
            spare[j*B:j*B+B]=target[v*B:v*B+B];target[v*B:v*B+B]=bytes((e*61+k*37+i*11)%256 for i in range(B))
            T[v],Q[j]=Q[j],T[v]
    return bytes(target),bytes(spare)
def bench(mode):
    E=legacy.workload(mode);v,res=rg.payload();res=res[:K*B];k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory(prefix='rntfs-private-sliding-latin-') as name:
        t=Path(name);f=sl.gen(t,True,v,res);s=t/'module-sl';sl.instrument(s,f);slko=rg.base.build(s,k)
        s=t/'module-return';legacy.tt.instrument(s,f);rtko=rg.base.build(s,k)
        goal,spare,marks=legacy.oracle(f,v[0],res,E);goal2,slide=slide_goal(v[0],res,E);assert goal==goal2
        bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap')
        base=(rg.HERE/'range_bench_init.c').read_text();R=pg.R
        base=R(base,'#define ITERS 16','#define ITERS '+str(len(E)))
        base=R(base,' ck(!mount("/dev/vda"',' struct io boot=used();uint64_t begin=ns();\n ck(!mount("/dev/vda"')
        base=R(base,' for(unsigned e=0;e<ITERS;e++){',' const unsigned qs[][2]={'+','.join('{'+','.join(map(str,p))+'}' for p in E)+'}; uint64_t dt[ITERS];\n for(unsigned e=0;e<ITERS;e++){uint64_t tick=ns();')
        base=R(base,'unsigned v=k?3000+(e%4):17+(e%4);','unsigned v=qs[e][k];')
        base=R(base,'fs=ns();','fs=ns();dt[e]=fs-tick;')
        base=R(base,'pwrites=32','pwrites='+str(len(E)*2))
        base=R(base,'total_flushes=%llu\\n",','total_flushes=%llu mount_open_ns=%llu mount_open_rd=%llu mount_to_drain_ns=%llu\\n",')
        base=R(base,'z.wr-p.wr,z.fl-p.fl);','z.wr-p.wr,z.fl-p.fl,(unsigned long long)(start-begin),p.rd-boot.rd,(unsigned long long)(end-begin));\n for(unsigned i=0;i<ITERS;i++)printf("ACK_CLOCK e=%u ns=%llu\\n",i,(unsigned long long)dt[i]);')
        c=t/'pid1.c';exe=t/'pid1';c.write_text(base);sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',c,'-o',exe],check=True)
        def ramdisk(driver):
            native=driver=="ntfs3"
            d=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0)]
            if native:
                for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):
                    d.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
            else:d.append(('rust_ntfs.ko',0o100400,slko if driver=='sliding' else rtko,0,0))
            p=t/f'{driver}.gz';p.write_bytes(rg.typed.newc(d));return p
        names=('sliding','recenter','ntfs3');rds={d:ramdisk(d) for d in names};runs=[]
        with open(os.environ['POOL_TIMING_LOCK'],'a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            for i in range(3):
                for driver in names[i:]+names[:i]:
                    native=driver=='ntfs3'
                    img=t/'case.img';shutil.copyfile(f['image'],img)
                    if driver=='recenter':
                        with img.open('r+b')as fp:
                            for kind,n in [(1,0),(0,4),(2,8)]:fp.seek(f['ranges'][2]+n*B);fp.write(pg.wire(f['cookie'],kind,0,0)*2)
                            fp.flush();os.fsync(fp.fileno())
                    log=rg.base.runvm(k,img,rds[driver])
                    m=re.search(r'RANGE_BENCH driver=(\w+) ([^\r\n]+)',log);assert m
                    values={k:int(n) for k,n in re.findall(r'(\w+)=(\d+)',m[2])}
                    assert values['epochs']==len(E) and values['pwrites']==2*len(E) and values['user_bytes']==len(E)*2*B
                    clocks=[(int(e),int(n)) for e,n in re.findall(r'ACK_CLOCK e=(\d+) ns=(\d+)',log)];assert [e for e,n in clocks]==list(range(len(E)))
                    for p,val in [('stream.bin',goal),('lab-reserved.bin',res if native else (slide if driver=='sliding' else spare)),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+p)==val
                    assert m[1]==('ntfs3' if native else 'road');runs.append(dict(driver=driver,trial=i+1,**values,ack_ns=[n for e,n in clocks]));img.unlink()
        stats={k:{d:[next(r[k] for r in runs if r['driver']=='sliding' and r['trial']==i)/next(r[k] for r in runs if r['driver']==d and r['trial']==i) for i in (1,2,3)] for d in ('ntfs3','recenter')} for k in ('fsync_ns','total_ns','mount_to_drain_ns')}
        groups={d:{g:round(st.median([r['ack_ns'][e] for r in runs if r['driver']==d for e in range(len(E)) if (e in marks)==flag])) for g,flag in [('recenter_pressure_index',True),('ordinary',False)]} for d in names}
        print('RESULT '+json.dumps(dict(scope='3x3 Latin TCG; same input/target/bitmap, exact driver-specific scratch; private format tags only differ in setup',workload=mode,recenter_before_ack_index=marks,median_ack_by_oracle_ns=groups,sliding_trial_ratios=stats,runs=runs)))
if __name__=='__main__':bench(sys.argv[1])
