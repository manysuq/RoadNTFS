#!/usr/bin/env python3
"""Normal buffered writes with actual capacity turnover and native inspection."""
from pathlib import Path
import tempfile,subprocess as sp,os,struct,fcntl,re,sys
import turnover_gate as tt
import pool_write_normal as pn
pg=tt.pg;rg=tt.rg;nt=rg.nt;B=pg.B;N=4096;K=64
def main(mode, instrument=tt.instrument, policy=None):
    if mode=='forward':changes=[[2*i,2*i+1] for i in range(40)]
    else:changes=[[9+31*i,1730+43*i] for i in range(24)]
    v,res=rg.payload();res=res[:K*B];k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory(prefix='rntfs-private-normal-turnover-') as name:
        t=Path(name);c=t/'pid1.c';exe=t/'pid1';stock=t/'stock.c';native=t/'stock'
        body=pn.cg.BODY;body=pg.R(body,'const int pg[4][2]={{17,3000},{17,2999},{2999,4000},{17,4001}};','const int pg[][2]={'+','.join('{'+','.join(map(str,p))+'}' for p in changes)+'};')
        body=pg.R(body,'if(m==0||m==2)for(int e=m;e<m+2;e++){',f'if(m==0||m==2)for(int e=m?{len(changes)//2}:0;e<(m?{len(changes)}:{len(changes)//2});e++)'+'{')
        body=pg.R(body,'module("/rust_ntfs.ko","typed_delay_ms=60000");','ctl("/proc/sys/vm/dirty_bytes","134217728\\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\\n");module("/rust_ntfs.ko","typed_delay_ms=60000");')
        s=(rg.HERE/'range_bench_init.c').read_text();c.write_text(s[:s.index('int main(void)')]+body)
        s=(rg.HERE.parent/'ownership-swap'/'guest_native_init.c').read_text();stock.write_text(s.replace('st.st_size==16777216&&st.st_size==ref.st_size','st.st_size==(!strcmp(native,"/mnt/stream.bin")?16777216:262144)&&st.st_size==ref.st_size').replace('for(int j=0;j<256;j++)','for(off_t j=0;j<st.st_size;j+=sizeof(a))'))
        for src,dst in [(c,exe),(stock,native)]:sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',src,'-o',dst],check=True)
        f=pg.generate(t,True,v,res);img=f['image'];seed=img.read_bytes();bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
        src=t/'module';instrument(src,f);ko=rg.base.build(src,k);rd=rg.base.mkinit(t,[v[0]],ko,exe.read_bytes(),0,0,0)
        def run():
            log=rg.base.runvm(k,img,rd);assert 'SESSION_TWO_WRITERS=PASS' in log
            base=[p//B for p in f['ranges'][:2]];m0=nt.get(seed,48,'Q')*B;mft=nt.data(nt.rec_decode(seed[m0:m0+1024],512))[3]
            pos=[nt.mapstart(mft,i*1024,1024,B) for i in f['ids'][:2]]
            rec=[seed[p:p+1024] for p in pos];target=bytearray(v[0]);spare=bytearray(res);physical=[bytearray(v[0]),bytearray(res)]
            slots=[None]*K;epoch=0;maint=[];history={}
            def candidate(edits):
                nxt=slots[:];avail=iter(j for j,x in enumerate(slots) if x is None)
                try:
                    for q in edits:
                        if q in slots:nxt[slots.index(q)]=None
                        else:nxt[next(avail)]=q
                except StopIteration:return None
                maps=pn.mapped(nxt,base);rs=[pn.runs(x) for x in maps]
                if max(map(len,rs))>32:return None
                try:out=[rg.pairs.new_record(rec[i],rs[i],[N,K][i]) for i in range(2)]
                except rg.pairs.DoesNotFit:return None
                return nxt,out
            def tx(edits,blocks,nxt,newrec):
                nonlocal slots,epoch,rec
                prior=slots[:];oldmask=pn.mask(prior);epoch+=1
                for q,b in zip(edits,blocks):
                    j=prior.index(q) if q in prior else nxt.index(q)
                    spare[j*B:j*B+B]=target[q*B:q*B+B];target[q*B:q*B+B]=b
                    o,off=(0,q) if q in prior else (1,j);physical[o][off*B:off*B+B]=b
                slots=nxt;rec=newrec;history[epoch]=(oldmask,pn.mask(nxt),rg.typed.crc(b''.join(blocks)))
            if policy:
                summary=policy(changes,lambda:slots,candidate,tx,target,log)
            else:
                for e,edit in enumerate(changes):
                    fit=candidate(edit)
                    if fit is None:
                        old=sorted(q for q in slots if q is not None);assert old
                        fit=candidate(old);assert fit is not None and all(x is None for x in fit[0])
                        before=bytes(target);tx(old,[bytes(target[q*B:q*B+B]) for q in old],*fit);assert before==target
                        maint.append((epoch,len(old),len(old)*B));fit=candidate(edit);assert fit is not None
                    tx(edit,[bytes((e*61+i*37+b*11)%256 for b in range(B)) for i in (0,1)],*fit)
                assert maint==[tuple(map(int,m)) for m in re.findall(r'POOL_RECENTER epoch=(\d+) same_user_pages=(\d+) bytes=(\d+)',log)] and len(maint)>0
            raw=img.read_bytes()
            for z,p in zip(rec,pos):assert raw[p:p+1024]==z
            for z,p in zip(physical,f['ranges'][:2]):assert raw[p:p+len(z)]==z
            ctrl=f['ranges'][2];gen=epoch
            for e in (gen-1,gen):
                p=ctrl+(4+2*(e%2))*B;x=raw[p:p+B];a,b,checksum=history[e]
                assert raw[p+B:p+2*B]==x and x[:8]==pg.MAGIC[0] and struct.unpack_from('<Q',x,48)[0]==e
                assert x[64:576]==a and x[576:1088]==b and struct.unpack_from('<I',x,56)[0]==checksum
                assert struct.unpack_from('<I',x,B-4)[0]==rg.typed.crc(x[:-4])
            dt=struct.unpack_from('<I',x,B-4)[0];whole=rg.typed.crc(b''.join(struct.pack('<I',rg.typed.crc(target[i:i+B])) for i in range(0,len(target),B)))
            assert struct.unpack_from('<I',x,1108)[0]==whole
            for knd,offset in [(1,0),(2,8)]:
                options=[raw[ctrl+(offset+bank*2)*B:ctrl+(offset+bank*2+1)*B] for bank in (0,1)]
                pick=max(options,key=lambda b:struct.unpack_from('<Q',b,40)[0]);assert pick[:8]==pg.MAGIC[knd] and struct.unpack_from('<QI',pick,48)==(gen,dt)
                assert pick[576:1088]==pn.mask(slots)
            intervals=sorted([(p,p+1024) for p in pos]+[(p,p+len(z)) for p,z in zip(f['ranges'],physical)]+[(ctrl,ctrl+12*B)])
            end=0
            for p,q in intervals:assert raw[end:p]==seed[end:p];end=q
            assert raw[end:]==seed[end:]
            for p,val in [('stream.bin',target),('lab-reserved.bin',spare),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+p)==val
            rd2=rg.typed.native_init(t,k,native.read_bytes(),[target,spare]);rg.base.runvm(k,img,rd2,readonly=True)
            assert img.read_bytes()==raw
            if policy:print(f'COALESCED_QEMU_PASS mode={mode} user_fsync={len(changes)} decision_D={epoch} {summary} two_native_files_exact=1',flush=True)
            else:print(f'TURNOVER_QEMU_PASS mode={mode} user_fsync={len(changes)} durable_D={epoch} maintenance_D={len(maint)} extra_pages={sum(v[1] for v in maint)} two_native_files_exact=1',flush=True)
        with open(os.environ['POOL_TIMING_LOCK'],'a') as lock:fcntl.flock(lock,fcntl.LOCK_EX);run()
if __name__=='__main__':assert sys.argv[1:] in (['forward'],['scattered']);main(sys.argv[1])
