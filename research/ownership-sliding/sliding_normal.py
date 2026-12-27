#!/usr/bin/env python3
"""Normal buffered writes with actual capacity turnover and native inspection."""
from pathlib import Path
import tempfile,subprocess as sp,os,struct,fcntl,re,sys
import sliding_gate as tt
import pool_write_normal as pn
pg=tt.pg;rg=tt.rg;nt=rg.nt;B=pg.B;N=4096;K=64
def main(mode):
    steps=list(range(96)) if mode=='forward' else list(range(40))+list(reversed(range(40)))
    changes=[[2*i,2*i+1] for i in steps]
    v,res=rg.payload();res=res[:K*B];k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory(prefix='rntfs-private-normal-sliding-') as name:
        t=Path(name);c=t/'pid1.c';exe=t/'pid1';stock=t/'stock.c';native=t/'stock'
        body=pn.cg.BODY;body=pg.R(body,'const int pg[4][2]={{17,3000},{17,2999},{2999,4000},{17,4001}};','const int pg[][2]={'+','.join('{'+','.join(map(str,p))+'}' for p in changes)+'};')
        body=pg.R(body,'if(m==0||m==2)for(int e=m;e<m+2;e++){',f'if(m==0||m==2)for(int e=m?{len(changes)//2}:0;e<(m?{len(changes)}:{len(changes)//2});e++)'+'{')
        body=pg.R(body,'module("/rust_ntfs.ko","typed_delay_ms=60000");','ctl("/proc/sys/vm/dirty_bytes","134217728\\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\\n");module("/rust_ntfs.ko","typed_delay_ms=60000");')
        s=(rg.HERE/'range_bench_init.c').read_text();c.write_text(s[:s.index('int main(void)')]+body)
        s=(rg.HERE.parent/'ownership-swap'/'guest_native_init.c').read_text();stock.write_text(s.replace('st.st_size==16777216&&st.st_size==ref.st_size','st.st_size==(!strcmp(native,"/mnt/stream.bin")?16777216:262144)&&st.st_size==ref.st_size').replace('for(int j=0;j<256;j++)','for(off_t j=0;j<st.st_size;j+=sizeof(a))'))
        for src,dst in [(c,exe),(stock,native)]:sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',src,'-o',dst],check=True)
        f=tt.gen(t,mode=='forward',v,res);img=f['image'];seed=img.read_bytes();bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
        src=t/'module';tt.instrument(src,f);ko=rg.base.build(src,k);rd=rg.base.mkinit(t,[v[0]],ko,exe.read_bytes(),0,0,0)
        def run():
            log=rg.base.runvm(k,img,rd);assert 'SESSION_TWO_WRITERS=PASS' in log
            base=[p//B for p in f['ranges'][:2]];m0=nt.get(seed,48,'Q')*B;mft=nt.data(nt.rec_decode(seed[m0:m0+1024],512))[3]
            pos=[nt.mapstart(mft,i*1024,1024,B) for i in f['ids'][:2]]
            rec=[seed[p:p+1024] for p in pos];target=bytearray(v[0]);spare=bytearray(res);physical=[bytearray(v[0]),bytearray(res)]
            T=list(range(N));Q=list(range(N,N+K));history={};peak=[0,0]
            def relative_run(codes):
                ans=[]
                for x in codes:
                    if ans and ans[-1][0]+ans[-1][1]==x and (ans[-1][0]<N)==(x<N):ans[-1][1]+=1
                    else:ans.append([x,1])
                return ans
            def marker(T,Q):
                if T==list(range(N)) and Q==list(range(N,N+K)):return bytes(512)
                m=bytearray(512);a,b=relative_run(T),relative_run(Q);assert max(len(a),len(b))<=32
                m[:8]=b'PM01'+bytes((len(a),len(b),0,0))
                for i,(p,n) in enumerate(a+b):struct.pack_into('<HH',m,8+4*i,p,n)
                return bytes(m)
            for e,edit in enumerate(changes):
                prev=marker(T,Q);pick=[Q.index(a) if a in Q else None for a in edit];free=iter(j for j in range(K) if j not in pick)
                pick=[next(free) if j is None else j for j in pick];assert len(set(pick))==len(edit)
                blocks=[]
                for i,(vcn,j) in enumerate(zip(edit,pick)):
                    v0=T[vcn];old=bytes(target[vcn*B:(vcn+1)*B]);dst=Q[j]
                    assert dst not in T and v0 not in Q
                    block=bytes((e*61+i*37+b*11)%256 for b in range(B));blocks.append(block)
                    o=0 if dst<N else 1;offset=dst if o==0 else dst-N
                    spare[j*B:j*B+B]=old;target[vcn*B:vcn*B+B]=block;physical[o][offset*B:offset*B+B]=block
                    T[vcn],Q[j]=dst,v0
                assert len(set(T+Q))==N+K
                def native_mapping(a):return pn.runs([base[0]+x if x<N else base[1]+x-N for x in a])
                pairs=[native_mapping(T),native_mapping(Q)];peak=[max(n,len(a)) for n,a in zip(peak,pairs)]
                rec=[rg.pairs.new_record(rec[i],pairs[i],[N,K][i]) for i in range(2)]
                history[e+1]=(prev,marker(T,Q),rg.typed.crc(b''.join(blocks)))
            epoch=len(changes);assert len(re.findall(r'RANGE_DATA pages=2 bytes=8192',log))==epoch
            assert 'POOL_RECENTER' not in log and max(peak)<=5,peak
            if mode=='return':assert T==list(range(N)) and Q==list(range(N,N+K))
            raw=img.read_bytes()
            for z,p in zip(rec,pos):assert raw[p:p+1024]==z
            for z,p in zip(physical,f['ranges'][:2]):assert raw[p:p+len(z)]==z
            ctrl=f['ranges'][2];gen=epoch
            for e in (gen-1,gen):
                p=ctrl+(4+2*(e%2))*B;x=raw[p:p+B];a,b,checksum=history[e]
                assert raw[p+B:p+2*B]==x and x[:8]==tt.M[0] and struct.unpack_from('<Q',x,48)[0]==e
                assert x[64:576]==a and x[576:1088]==b and struct.unpack_from('<I',x,56)[0]==checksum
                assert struct.unpack_from('<I',x,B-4)[0]==rg.typed.crc(x[:-4])
            dt=struct.unpack_from('<I',x,B-4)[0];whole=rg.typed.crc(b''.join(struct.pack('<I',rg.typed.crc(target[i:i+B])) for i in range(0,len(target),B)))
            assert struct.unpack_from('<I',x,1108)[0]==whole
            for knd,offset in [(1,0),(2,8)]:
                options=[raw[ctrl+(offset+bank*2)*B:ctrl+(offset+bank*2+1)*B] for bank in (0,1)]
                pick=max(options,key=lambda b:struct.unpack_from('<Q',b,40)[0]);assert pick[:8]==tt.M[knd] and struct.unpack_from('<QI',pick,48)==(gen,dt)
                assert pick[576:1088]==marker(T,Q)
            intervals=sorted([(p,p+1024) for p in pos]+[(p,p+len(z)) for p,z in zip(f['ranges'],physical)]+[(ctrl,ctrl+12*B)])
            end=0
            for p,q in intervals:assert raw[end:p]==seed[end:p];end=q
            assert raw[end:]==seed[end:]
            for p,val in [('stream.bin',target),('lab-reserved.bin',spare),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+p)==val
            rd2=rg.typed.native_init(t,k,native.read_bytes(),[target,spare]);rg.base.runvm(k,img,rd2,readonly=True)
            assert img.read_bytes()==raw
            print(f'SLIDING_QEMU_PASS mode={mode} user_fsync={len(changes)} decision_D={epoch} maintenance_D=0 peak_native_runs={peak} target_and_reserve_bytes_exact=1',flush=True)
        with open(os.environ['POOL_TIMING_LOCK'],'a') as lock:fcntl.flock(lock,fcntl.LOCK_EX);run()
if __name__=='__main__':assert sys.argv[1:] in (['forward'],['return']);main(sys.argv[1])
