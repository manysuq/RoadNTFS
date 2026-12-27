#!/usr/bin/env python3
"""Positive in-guest buffered S writes on native initially fragmented files.
One fresh regular image, no image path argument, no runtime offsets."""
from pathlib import Path
import tempfile,os,struct,subprocess as sp,fcntl,json,sys
import fragment_gate as fg
from origin_fixture import B,N,K,FREE,NORMAL,H,flatten,compact
from pool_write_normal import mask
import session_cycles as cg
rg=fg.rg;nt=fg.nt
def main(split,module=None,init=None,fragment_profile=0,prepare=None,lookup=False):
    changes=tuple(tuple({511:383,512:384,2047:1535,2048:1536}.get(v,v) for v in group) for group in NORMAL) if fragment_profile else NORMAL
    v,res=rg.payload();res=res[:K*B];k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory(prefix='rntfs-fg-native-writer-') as name:
        t=Path(name);f=fg.generate(t,split,v,res,fragment_profile=fragment_profile) if prepare is None else prepare(t,split,v,res,fragment_profile);img=f['image'];seed=img.read_bytes()
        bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
        if module is None:
            src=t/'module';fg.instrument(src,f);ko=rg.base.build(src,k)
        else:ko=module
        s=(rg.HERE/'range_bench_init.c').read_text();s=s[:s.index('int main(void)')]
        body=cg.BODY.replace('const int pg[4][2]={{17,3000},{17,2999},{2999,4000},{17,4001}};',
                 'const int count[6]={'+','.join(str(len(r)) for r in changes)+'};const unsigned pg[6][14]={'+','.join('{'+','.join(map(str,r))+'}' for r in changes)+'};')
        body=body.replace('for(int e=m;e<m+2;e++)','for(int e=m?3:0;e<(m?6:3);e++)').replace('for(int j=0;j<2;j++)','for(int j=0;j<count[e];j++)')
        body=body.replace('SESSION_TWO_WRITERS=PASS','FRAGMENTED_SESSIONS=PASS SWAP_GUEST=PASS')
        c=t/'pid1.c';c.write_text(s+body);exe=t/'pid1';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',c,'-o',exe],check=True)
        rd=rg.base.mkinit(t,[v[0]],ko,exe.read_bytes(),0,0,0) if init is None else init(t,f,ko,exe.read_bytes(),v[0])
        stock=(rg.HERE.parent/'ownership-swap'/'guest_native_init.c').read_text().replace('st.st_size==16777216&&st.st_size==ref.st_size','st.st_size==(!strcmp(native,"/mnt/stream.bin")?16777216:262144)&&st.st_size==ref.st_size').replace('int j=0;j<256;j++','off_t j=0;j<st.st_size/65536;j++')
        p=t/'stock.c';p.write_text(stock);e=t/'stock';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',p,'-o',e],check=True)
        lk=open(os.environ['POOL_TIMING_LOCK'],'a')
        with lk:
            fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,img,rd);assert 'FRAGMENTED_SESSIONS=PASS' in log
            if lookup:assert log.count('NATIVE_ENROLLMENT_LOOKUP ino=')>=4
            if module is not None:
                marker=f"NATIVE_FRAGMENT_BASIS groups={len(f['plans'])} target_runs={len(f['origins'][0])} reserve_runs={len(f['origins'][1])}"
                assert log.count(marker)>=1,marker
            for z in ('SS_OPEN epoch=0 serial=1','SUPER_HOME epoch=3 cursor=1','SS_CLOSED epoch=3 serial=2','SS_OPEN epoch=3 serial=3','SUPER_HOME epoch=6 cursor=2','SS_CLOSED epoch=6 serial=4'):assert z in log,z
            roots=list(map(flatten,f['origins']));guard=nt.get(seed,48,'Q')*B;ml=nt.data(nt.rec_decode(seed[guard:guard+1024],512))[3]
            pos=[nt.mapstart(ml,i*1024,1024,B) for i in f['ids'][:2]]
            rec=[seed[p:p+1024] for p in pos];truth=bytearray(seed)
            slots=[None]*K;tags={0:0};ms=[mask(slots)];pages={};target=bytearray(v[0]);scratch=bytearray(res);maxruns=[0,0]
            spans=[]
            for epoch,changed in enumerate(changes,1):
                prev=slots.copy();available=iter(j for j,x in enumerate(prev) if x is None);delta=[]
                for idx,vcn in enumerate(changed):
                    if vcn in prev:j=prev.index(vcn);slots[j]=None;q=roots[0][vcn]
                    else:j=next(available);slots[j]=vcn;q=roots[1][j]
                    b=bytes(((epoch-1)*61+idx*37+i*11)%256 for i in range(B));delta.append(b)
                    scratch[j*B:(j+1)*B]=target[vcn*B:(vcn+1)*B];target[vcn*B:(vcn+1)*B]=b;truth[q*B:(q+1)*B]=b
                cur=[x.copy() for x in roots]
                for j,q in enumerate(slots):
                    if q is not None:cur[0][q],cur[1][j]=roots[1][j],roots[0][q]
                assert len(set(cur[0]+cur[1]))==N+K
                runs=list(map(compact,cur));spans.append(list(map(len,runs)))
                for o in (0,1):
                    rec[o]=rg.pairs.new_record(rec[o],runs[o],(N,K)[o]);maxruns[o]=max(maxruns[o],len(runs[o]))
                whole=rg.typed.crc(b''.join(struct.pack('<I',rg.typed.crc(target[i:i+B])) for i in range(0,len(target),B)))
                at=0 if epoch<=3 else 3;ms.append(mask(slots))
                raw=fg.wire(f['cookie'],0,1 if epoch<=3 else 3,epoch,rg.typed.crc(b''.join(delta)),ms[-2],ms[-1],base_epoch=at,base_serial=0 if at==0 else 1,base_tag=tags[at],whole=whole,prev=tags[epoch-1],base_mask=ms[at])
                tags[epoch]=struct.unpack_from('<I',raw,B-4)[0];pages[4+2*(epoch%2)]=raw
            for p,r in zip(pos,rec):truth[p:p+1024]=r
            for kind,serial,epoch in [(1,3,3),(1,4,6),(2,1,3),(2,2,6)]:
                pages[(0 if kind==1 else 8)+2*(serial%2)]=fg.wire(f['cookie'],kind,serial,epoch,tags[epoch],after=ms[epoch])
            for i,page in pages.items():
                p=f['ranges'][2]+i*B;truth[p:p+2*B]=page*2
            assert img.read_bytes()==truth,'complete 128MiB native contents, guard, controls, FILEs and bystanders'
            for path,val in [('stream.bin',target),('lab-reserved.bin',scratch),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+path)==val
            stockrd=rg.typed.native_init(t,k,e.read_bytes(),[target,scratch]);rg.base.runvm(k,img,stockrd,readonly=True)
            assert img.read_bytes()==truth
            print('FRAGMENTED_KERNEL_WRITE_PASS '+json.dumps(dict(split=split,fragment_profile=fragment_profile,origin_runs=f['origins'],per_epoch_native_run_counts=spans,fsyncs=6,complete_volume_exact=True,target_sha256=H(target),scratch_sha256=H(scratch))),flush=True)
if __name__=='__main__':
    assert sys.argv[1:] in (['split'],['shared']);main(sys.argv[1]=='split')
