#!/usr/bin/env python3
"""Normal mount/clean-unmount cycles on one new private guest image.
Checks two real write sessions with a no-op mount in between; never injects errors."""
from pathlib import Path
import tempfile,subprocess as sp,os,struct
import session_gate as sg
rg=sg.rg;nt=rg.nt;B=rg.B
EDITS=([17,3000],[17,2999],[2999,4000],[17,4001])
BODY=r'''
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 module("/rust_ntfs.ko","typed_delay_ms=60000");
 const size_t n=16u<<20;unsigned char *expected=malloc(n),*got=malloc(n);ck(expected&&got,"buf");
 int rf=open("/expected-0",O_RDONLY);ck(rf>=0&&read(rf,expected,n)==(ssize_t)n,"immutable external seed");close(rf);
 const int pg[4][2]={{17,3000},{17,2999},{2999,4000},{17,4001}};
 for(int m=0;m<4;m++){
   struct io old=used();
   ck(!mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,"experimental_overwrite"),"cycle mount");
   int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");ck(pread(f,got,n,0)==(ssize_t)n&&!memcmp(expected,got,n),"cold full file");
   if(m==0||m==2)for(int e=m;e<m+2;e++){
     for(int j=0;j<2;j++){unsigned char *q=expected+(size_t)pg[e][j]*B;
       for(int k=0;k<B;k++)q[k]=(unsigned char)(e*61+j*37+k*11);
       ck(pwrite(f,q,B,(off_t)pg[e][j]*B)==B,"captured range");}
     ck(!fsync(f),"durable range");
   }
   ck(!close(f),"close");ck(!umount("/mnt"),"drain");struct io aft=used();
   if(m==1||m==3)ck(old.wr==aft.wr,"no-op mount must issue no writes");
 }
 puts("SESSION_TWO_WRITERS=PASS");stop(1);return 0;
}
'''
def main():
    v,res=rg.payload();v=[v[0]]
    for e,ps in enumerate(EDITS):
        goal=bytearray(v[-1])
        for j,p in enumerate(ps):goal[p*B:(p+1)*B]=bytes((e*61+j*37+k*11)%256 for k in range(B))
        v.append(bytes(goal))
    k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory(prefix='rntfs-session-cycles-') as name:
        t=Path(name);c=t/'pid1.c';exe=t/'pid1';native=t/'native'
        s=(rg.HERE/'range_bench_init.c').read_text();s=s[:s.index('int main(void)')]
        # Keep the same matched-benchmark counter/normal module helpers.
        s=s.replace('static uint64_t ns(void)', 'static __attribute__((unused)) uint64_t ns(void)').replace('static void ctl(', 'static __attribute__((unused)) void ctl(')
        c.write_text(s+BODY)
        for src,dst in [(c,exe),(rg.HERE.parent/'ownership-swap'/'guest_native_init.c',native)]:
            sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',src,'-o',dst],check=True)
        f=sg.generate(t,True,v[:3],res);img=f['image'];seed=img.read_bytes();bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
        src=t/'module';sg.instrument(src,f);ko=rg.base.build(src,k)
        rd=rg.base.mkinit(t,[v[0]],ko,exe.read_bytes(),0,0,0);log=rg.base.runvm(k,img,rd)
        for token in ('SESSION_TWO_WRITERS=PASS','SS_OPEN epoch=0 serial=1','SS_CLOSED epoch=2 serial=2','SS_OPEN epoch=2 serial=3','SS_CLOSED epoch=4 serial=4'):
            nt.ck(token in log,token)
        assert log.count('SS_OPEN epoch=')==2 and log.count('SS_CLOSED epoch=')==2
        rg.PAGES=EDITS;prior=rg.exact(img,seed,f,v,res,4,bitmap)
        mask=bytearray(512);snap=[bytes(mask)];records={}
        for e,ps in enumerate(EDITS,1):
            old=bytes(mask)
            for i in ps:mask[i//8]^=1<<(i%8)
            data=b''.join(v[e][pg*B:pg*B+B] for pg in sorted(ps));snap.append(bytes(mask))
            records[e]=sg.wire(f['cookie'],False,1 if e<=2 else 3,e,rg.typed.crc(data),old,mask)
        raw=img.read_bytes();c=f['ranges'][2]
        for e in [3,4]:
            off=c+(4+2*(e%2))*B;assert raw[off:off+2*B]==records[e]*2
        for serial,gen in [(3,2),(4,4)]:
            tag=struct.unpack_from('<I',records[gen],B-4)[0]
            hdr=sg.wire(f['cookie'],True,serial,gen,tag,after=snap[gen]);o=c+(serial%2)*2*B
            assert raw[o:o+2*B]==hdr*2
        rd=rg.typed.native_init(t,k,native.read_bytes(),[v[4],prior]);rg.base.runvm(k,img,rd,readonly=True)
        print('SESSION_CYCLES_PASS 4 sparse fsyncs, 2 writes + 2 no-edit sessions, native target+reserve exact, bitmap and raw closed manifests exact',flush=True)
if __name__=='__main__':main()
