#!/usr/bin/env python3
"""Compare on identically generated private media. Includes native HOME at
unmount. Does not benchmark using a probe mount, power cut or real device."""
from pathlib import Path
import tempfile,subprocess as sp,statistics as st,os,struct,fcntl,re,sys,json,shutil
import turnover_gate as tt
import pool_write_normal as pn
pg=tt.pg;rg=tt.rg;nt=rg.nt;B=pg.B;N=4096;K=64
def workload(name):
    if name=='forward':return [[2*i,2*i+1] for i in range(40)]
    assert name=='scattered';return [[9+31*i,1730+43*i] for i in range(24)]
def oracle(f,original,res,edits):
    raw=f['image'].read_bytes();m0=nt.get(raw,48,'Q')*B;mft=nt.data(nt.rec_decode(raw[m0:m0+1024],512))[3]
    pos=[nt.mapstart(mft,i*1024,1024,B) for i in f['ids'][:2]]
    cur=[raw[i:i+1024] for i in pos];sl=[None]*K;anchors=[i//B for i in f['ranges'][:2]]
    target=bytearray(original);spare=bytearray(res);work={}
    def plan(qs):
        nxt=sl[:];avail=iter(j for j,x in enumerate(sl) if x is None)
        try:
            for q in qs:
                if q in sl:nxt[sl.index(q)]=None
                else:nxt[next(avail)]=q
        except StopIteration:return None
        rs=[pn.runs(x) for x in pn.mapped(nxt,anchors)]
        if max(map(len,rs))>32:return None
        try:rec=[rg.pairs.new_record(cur[i],rs[i],[N,K][i]) for i in range(2)]
        except rg.pairs.DoesNotFit:return None
        return nxt,rec
    def step(qs,values,planned):
        nonlocal sl,cur
        nxt,rec=planned
        for q,value in zip(qs,values):
            j=sl.index(q) if q in sl else nxt.index(q)
            spare[j*B:j*B+B]=target[q*B:q*B+B];target[q*B:q*B+B]=value
        sl=nxt;cur=rec
    for e,qs in enumerate(edits):
        p=plan(qs)
        if p is None:
            old=sorted(q for q in sl if q is not None);pre=bytes(target);step(old,[pre[q*B:q*B+B] for q in old],plan(old))
            assert pre==target and all(x is None for x in sl);work[e]=len(old);p=plan(qs)
        step(qs,[bytes((e*61+i*37+b*11)%256 for b in range(B)) for i in (0,1)],p)
    return bytes(target),bytes(spare),work
def bench(mode):
    E=workload(mode);v,res=rg.payload();res=res[:K*B];k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory(prefix='rntfs-private-turnover-compare-') as name:
        t=Path(name);f=pg.generate(t,True,v,res);s=t/'module';tt.instrument(s,f);ko=rg.base.build(s,k)
        target,spare,marks=oracle(f,v[0],res,E);bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap')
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
        def ramdisk(native):
            d=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0)]
            if native:
                for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst'):
                    d.append((Path(rel).name[:-4],0o100400,sp.check_output(['zstd','-dc',k/'kernel'/rel]),0,0))
            else:d.append(('rust_ntfs.ko',0o100400,ko,0,0))
            p=t/f'{int(native)}.gz';p.write_bytes(rg.typed.newc(d));return p
        rds={b:ramdisk(b) for b in (True,False)};runs=[]
        with open(os.environ['POOL_TIMING_LOCK'],'a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            for i in range(3):
                for native in ((False,True) if i%2==0 else (True,False)):
                    img=t/'case.img';shutil.copyfile(f['image'],img);log=rg.base.runvm(k,img,rds[native])
                    m=re.search(r'RANGE_BENCH driver=(\w+) ([^\r\n]+)',log);assert m
                    values={k:int(n) for k,n in re.findall(r'(\w+)=(\d+)',m[2])}
                    assert values['epochs']==len(E) and values['pwrites']==2*len(E) and values['user_bytes']==len(E)*2*B
                    clocks=[(int(e),int(n)) for e,n in re.findall(r'ACK_CLOCK e=(\d+) ns=(\d+)',log)];assert [e for e,n in clocks]==list(range(len(E)))
                    for p,val in [('stream.bin',target),('lab-reserved.bin',res if native else spare),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+p)==val
                    runs.append(dict(driver=m[1],trial=i+1,**values,ack_ns=[n for e,n in clocks]));img.unlink()
        stats={k:[next(r[k] for r in runs if r['driver']=='road' and r['trial']==i)/next(r[k] for r in runs if r['driver']=='ntfs3' and r['trial']==i) for i in (1,2,3)] for k in ('fsync_ns','total_ns','mount_to_drain_ns')}
        groups={d:{g:round(st.median([r['ack_ns'][e] for r in runs if r['driver']==d for e in range(len(E)) if (e in marks)==flag])) for g,flag in [('pressure',True),('ordinary',False)]} for d in ['road','ntfs3']}
        print('RESULT '+json.dumps(dict(scope='3 alternated QEMU TCG pairs; both real on-disk files and bitmap checked, native is not responsible for private selector or checksum',workload=mode,recenter_before_ack_index=marks,median_ack_by_oracle_ns=groups,ratios=stats,runs=runs)))
if __name__=='__main__':bench(sys.argv[1])
