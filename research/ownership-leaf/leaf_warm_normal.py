#!/usr/bin/env python3
"""Normal 70-fsync strict-index fixture incl actual fold, ordinary cold mount
boundaries, independent whole native files and separate stock reader."""
from pathlib import Path
import tempfile,subprocess as sp,os,struct,fcntl,re
import leaf_warm_gate as lg
import leaf_index as li
rg=lg.rg;nt=rg.nt;B=lg.B
BODY=r'''
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 module("/rust_ntfs.ko","typed_delay_ms=60000");
 const size_t n=16u<<20;unsigned char *expected=malloc(n),*got=malloc(n);ck(expected&&got,"buf");
 int rf=open("/expected-0",O_RDONLY);ck(rf>=0&&read(rf,expected,n)==(ssize_t)n,"immutable external seed");close(rf);
 for(int m=0;m<3;m++){
   struct io old=used();ck(!mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,"experimental_overwrite"),"positive peer mount");
   int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");
   ck(pread(f,got,n,0)==(ssize_t)n&&!memcmp(expected,got,n),"cold full file");
   if(m<2)for(int e=m?32:0;e<(m?70:32);e++){
      for(int j=0;j<2;j++){int pg=2*e+j;unsigned char *q=expected+(size_t)pg*B;
        for(int k=0;k<B;k++)q[k]=(unsigned char)(e*61+j*37+k*11+23);
        ck(pwrite(f,q,B,(off_t)pg*B)==B,"captured range");}
      ck(!fsync(f),"durable range");
   }
   ck(!close(f),"close");ck(!umount("/mnt"),"drain");struct io aft=used();
   if(m==2)ck(old.wr==aft.wr,"no-edit cold mount issued writes");
 }
 puts("LEAF_STRICT_NORMAL=PASS");stop(1);return 0;
}
'''
def main(after_clean=None, *, guest_body=None, audit_mounts=None):
    v,res=rg.payload();k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory(prefix='rntfs-private-normal-index-') as name:
        t=Path(name);c=t/'pid1.c';exe=t/'pid1';native=t/'native'
        src=(rg.HERE/'range_bench_init.c').read_text();src=src[:src.index('int main(void)')]
        c.write_text(src+(BODY if guest_body is None else guest_body))
        for cc,out in [(c,exe),(rg.HERE.parent/'ownership-swap'/'guest_native_init.c',native)]:
            sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',cc,'-o',out],check=True)
        f=lg.generate(t,True,v,res);img=f['image'];seed=img.read_bytes();bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
        src=t/'module';lg.instrument(src,f);ko=rg.base.build(src,k)
        rd=rg.base.mkinit(t,[v[0]],ko,exe.read_bytes(),0,0,0)
        def run():
            log=rg.base.runvm(k,img,rd);assert 'LEAF_STRICT_NORMAL=PASS' in log
            if audit_mounts is not None:audit_mounts(log)
            else:assert [(int(a),int(b)) for a,b in re.findall(r'LEAF_STRICT_COLD epoch=(\d+) index_pages=4 data_pages=4096 patches=(\d+)',log)]==[(0,0),(32,64),(70,10)]
            acks=[tuple(map(int,m)) for m in re.findall(r'LEAF_STRICT_ACK epoch=(\d+) folds=(\d+) patches=(\d+)',log)]
            ix=li.Index([li.crc(v[0][i:i+B]) for i in range(0,len(v[0]),B)]);target=bytearray(v[0]);reserve=bytearray(res);slots={}
            for e in range(70):
                change={}
                for j in (0,1):
                    pg=e*2+j;r=slice(pg*B,(pg+1)*B)
                    target[r]=bytes((e*61+j*37+k*11+23)%256 for k in range(B));reserve[r]=v[0][r]
                    change[pg]=li.crc(target[r])
                folds,n=ix.publish(change);assert acks[e]==(e+1,folds,n)
                slots[4+2*((e+1)%2)]=ix.current.encode()
            assert len(acks)==70 and sum(x[1] for x in acks)==1
            raw=img.read_bytes();c=f['ranges'][2]
            for num,blob in slots.items():
                p=c+num*B;assert raw[p:p+B]==raw[p+B:p+2*B] and raw[p:p+8]==lg.MAGIC[0]
                assert raw[p+1640:p+1640+len(blob)]==blob and not any(raw[p+1640+len(blob):p+B-4])
                assert li.crc(raw[p:p+B-4])==struct.unpack_from('<I',raw,p+B-4)[0]
            for j in range(4):
                for b in (0,1):
                    p=c+(12+2*j+b)*B;assert raw[p:p+B]==ix.storage.get((j,b),bytes(B))
            assert raw[c+20*B:c+rg.typed.CTL]==seed[c+20*B:c+rg.typed.CTL]
            for p,z in zip((f['guard'],f['mirror']),f['clean']):assert raw[p:p+B]==z
            intervals=sorted([(p,p+B) for p in f['plans']]+[(p,p+len(target)) for p in f['ranges'][:2]]+[(c,c+rg.typed.CTL)])
            end=0
            for p,q in intervals:assert raw[end:p]==seed[end:p];end=q
            assert raw[end:]==seed[end:]
            for p,val in [('stream.bin',target),('lab-reserved.bin',reserve),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+p)==val
            rd2=rg.typed.native_init(t,k,native.read_bytes(),[target,reserve]);rg.base.runvm(k,img,rd2,readonly=True)
            assert img.read_bytes()==raw
            if after_clean:after_clean(t,k,img,ko,target)
            if audit_mounts is None:print('LEAF_STRICT_WARM_PASS: 70 exact fsyncs, one real inactive-bank fold, 3 ordinary strict mounts (all 4096 DATA pages), native files/bitmap and untouched bytes match',flush=True)
        if path:=os.getenv('LEAF_TIMING_LOCK'):
            with open(path,'a') as lock:fcntl.flock(lock,fcntl.LOCK_EX);run()
        else:run()
if __name__=='__main__':main()
