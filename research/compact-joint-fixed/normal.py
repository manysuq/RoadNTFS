#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary S/F/S on one inode, one manifest and one mounted volume; strict independent native result."""
from pathlib import Path
import joint as j
import pool_write_normal as pool
import tempfile,subprocess as sp,os,struct,hashlib
rg=j.rg;nt=rg.nt;B=j.B;N=4096;K=64
EVENT=[('S',17,3000),('F',17*B+3600,800),('F',3000*B+19,113),('S',17,2999),('F',17*B+3581,744),('F',2999*B+103,1),('S',3000,4000),('F',N*B-1,1)]
def byte(e,at):return (e*31+(at//B)*13+(at%B)*7)&255
def cbody():
    arr=','.join('{%d,%d,%d}'%(k=='F',a,b) for k,a,b in EVENT)
    return '''
int main(void){
 if(getpid()!=1)return 125;setbuf(stdout,NULL);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 module("/rust_ntfs.ko","typed_delay_ms=60000");const size_t n=16u<<20;unsigned char *expected=malloc(n),*got=malloc(n);ck(expected&&got,"scratch");
 int rf=open("/expected-0",O_RDONLY);ck(rf>=0&&read(rf,expected,n)==(ssize_t)n,"seed");close(rf);unsigned ops[][3]={ARR};
 for(unsigned mode=0;mode<4;mode++){
  struct io before=used();ck(!mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,"experimental_overwrite"),"joint mount");
  int sw=open("/mnt/stream.bin",O_RDWR),fw=open("/mnt/stream.bin",O_RDWR|O_DSYNC),rr=open("/mnt/stream.bin",O_RDONLY);ck(sw>=0&&fw>=0&&rr>=0,"targets");
  ck(pread(rr,got,n,0)==(ssize_t)n&&!memcmp(expected,got,n),"full cold read");
  if(mode==0||mode==2)for(unsigned e=mode==0?0:3;e<(mode==0?3U:8U);e++){
   unsigned fix=ops[e][0],a=ops[e][1],b=ops[e][2];int fd=fix?fw:sw;
   for(unsigned q=0;q<(fix?1U:2U);q++){
    size_t off=fix?a:(q?b:a)*B,len=fix?b:B;
    for(size_t p=off;p<off+len;p++)expected[p]=(unsigned char)((e+1)*31+(p/B)*13+(p%B)*7);
    ck(pwrite(fd,expected+off,len,off)==(ssize_t)len,"joint write");
   }
   ck(!fsync(fd),"joint fsync");ck(!posix_fadvise(rr,0,0,POSIX_FADV_DONTNEED),"evict");
   ck(pread(rr,got,n,0)==(ssize_t)n&&!memcmp(expected,got,n),"complete retained reader after ACK");
   printf("JOINT_USER_ACK %u type=%c\\n",e+1,fix?'F':'S');
  }
  ck(!close(rr)&&!close(fw)&&!close(sw),"close");ck(!umount("/mnt"),"native drain");
  if(mode%2)ck(before.wr==used().wr,"no-op full cold remount wrote");
 }puts("JOINT_ALL_PASS");stop(1);return 0;
}
'''.replace('ARR',arr)
def normal(split,*,module=None,init=None,layout_fmt=None):
    engine=layout_fmt or j
    assert __debug__ and os.geteuid()!=0
    v,res=rg.payload();res=res[:K*B];k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory(prefix='rntfs-private-joint-') as name:
        t=Path(name);c=t/'app.c';app=t/'app';st=t/'stock.c';native=t/'stock'
        s=(rg.HERE/'range_bench_init.c').read_text();c.write_text(s[:s.index('int main(void)')]+(cbody().replace('typed_delay_ms=60000','typed_delay_ms=60000 joint_auto=0') if layout_fmt else cbody()))
        st.write_text((rg.HERE.parent/'ownership-swap/guest_native_init.c').read_text().replace('st.st_size==16777216&&st.st_size==ref.st_size','st.st_size==(!strcmp(native,"/mnt/stream.bin")?16777216:262144)&&st.st_size==ref.st_size').replace('for(int j=0;j<256;j++)','for(off_t j=0;j<st.st_size;j+=sizeof(a))'))
        for p,q in [(c,app),(st,native)]:sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function','-Wno-misleading-indentation',p,'-o',q],check=True)
        f=engine.generate(t,split,v,res);img=f['image'];seed=img.read_bytes();cpos=f['ranges'][2];ctl=bytearray(seed[cpos:cpos+22*B]);bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
        if module is None:
            engine.setup(t/'src',f);ko=rg.base.build(t/'src',k);rd=rg.base.mkinit(t,[v[0]],ko,app.read_bytes(),0,0,0)
        else:
            assert init is not None
            rd=init(t,f,module,app.read_bytes(),v[0])
        log=rg.base.runvm(k,img,rd);assert 'JOINT_ALL_PASS' in log and log.count('JOINT_USER_ACK ')==8 and log.count('JOINT_FIXED epoch=')==sum(k=='F' for k,_,_ in EVENT) and log.count('TYPED_BUFFERED_ACTIVE attempt=')==sum(k=='S' for k,_,_ in EVENT)
        assert 'WARNING:' not in log and 'TYPED_UNCLEAN_SHUTDOWN' not in log
        if layout_fmt:
            expected_logs=[(i,sum(k=='S' for k,_,_ in EVENT[:i])) for i,(k,_,_) in enumerate(EVENT,1) if k=='F']
            for epoch,layout in expected_logs:assert f'JOINT_NATIVE_LAYOUT epoch={epoch} layout={layout} fixed_mft_pages=0' in log
        if module is not None:assert f'JOINT_ENROLLED_SYNTHETIC groups={len(f["plans"])} owners={f["ids"][0]}/{f["ids"][1]}' in log
        for i in [3,8]:assert f'SS_MOUNT epoch={i} ' in log
        # Independent complete native/file/control oracle, not the kernel's converter.
        base=[q//B for q in f['ranges'][:2]];mft=nt.data(nt.rec_decode(seed[nt.get(seed,48,'Q')*B:nt.get(seed,48,'Q')*B+1024],512))[3]
        pos=[nt.mapstart(mft,i*1024,1024,B) for i in f['ids'][:2]];rec=[seed[p:p+1024] for p in pos];slots=[None]*K;tag=0
        if 'origins' in f:
            origin=[]
            for runs,length in zip(f['origins'],[N,K]):
                spans=[]
                for vx,lcn,np in runs:
                    assert vx==len(spans) and np>0 and lcn>0;spans.extend(range(lcn,lcn+np))
                assert len(spans)==length;origin.append(spans)
        else:origin=[list(range(a,a+n))for a,n in zip(base,(N,K))]
        assert len(set(origin[0]+origin[1]))==N+K
        physical=[bytearray(v[0]),bytearray(res)];target=bytearray(v[0]);spare=bytearray(res)
        def pair(off,page):ctl[off*B:(off+2)*B]=page*2
        layout=0
        def encode(*a,layout_no=0,base_no=0,**kw):
            return engine.wire(*a,**kw,**(dict(layout=layout_no,base_layout=base_no) if layout_fmt else {}))
        for e,(kind,a,b) in enumerate(EVENT,1):
            prev=tag;old_layout=layout;layout+=int(kind=="S");before=list(slots);mask=pool.mask(before);first=pages=0;sess=1 if e<=3 else 3
            if e in (1,4):pair(2,encode(f['cookie'],1,sess,e-1,prev,after=mask,layout_no=old_layout))
            if kind=='S':
                available=iter(i for i,x in enumerate(before) if x is None);delta=[]
                for vx in sorted((a,b)):
                    if vx in before:s=before.index(vx);slots[s]=None;which,ix=0,vx
                    else:s=next(available);slots[s]=vx;which,ix=1,s
                    data=bytes(byte(e,p) for p in range(vx*B,(vx+1)*B));delta.append(data)
                    spare[s*B:(s+1)*B]=target[vx*B:(vx+1)*B];target[vx*B:(vx+1)*B]=data;physical[which][ix*B:(ix+1)*B]=data
                digest=j.pg.rg.typed.crc(b''.join(delta))
            else:
                first=a//B;pages=(a+b+B-1)//B-first;old=target[first*B:(first+pages)*B]
                target[a:a+b]=bytes(byte(e,p) for p in range(a,a+b));new=target[first*B:(first+pages)*B]
                header=bytearray(B);header[:8]=b'RNJFWB01';header[8:40]=f['cookie'];struct.pack_into('<QIIIIQ',header,40,e,prev,first,pages,f['seq'][0],f['ids'][0]);header[80:592]=mask
                body=header+old+new;digest=rg.typed.crc(body);at=(12+5*(e%2))*B;ctl[at:at+len(body)]=body
                for ix in range(pages):
                    vx=first+ix;which,p=(1,slots.index(vx)) if vx in slots else (0,vx);physical[which][p*B:(p+1)*B]=new[ix*B:(ix+1)*B]
            now=pool.mask(slots);loc=[x.copy() for x in origin]
            for jx,vx in enumerate(slots):
                if vx is not None:loc[0][vx],loc[1][jx]=origin[1][jx],origin[0][vx]
            if not layout_fmt or kind=="S":rec=[rg.pairs.new_record(rec[i],pool.runs(loc[i]),[N,K][i]) for i in (0,1)]
            whole=rg.typed.crc(b''.join(struct.pack('<I',rg.typed.crc(target[b:b+B])) for b in range(0,len(target),B)))
            d=encode(f['cookie'],0,sess,e,digest,mask,now,layout_no=layout,base_no=old_layout,first=first,pages=pages,base_epoch=e-1,base_serial=e-1,base_tag=prev,whole=whole,prev=prev,base_mask=mask)
            tag=struct.unpack_from('<I',d,B-4)[0];pair(4+2*(e%2),d);pair(8+2*(e%2),encode(f['cookie'],2,e,e,tag,after=now,layout_no=layout))
            if e in (3,8):pair(0,encode(f['cookie'],1,sess+1,e,tag,after=now,layout_no=layout))
        raw=img.read_bytes();expected=bytearray(seed)
        for p,z in zip(pos,rec):expected[p:p+1024]=z
        for spans,z in zip(origin,physical):
            for vx,lcn in enumerate(spans):expected[lcn*B:(lcn+1)*B]=z[vx*B:(vx+1)*B]
        cp=f['ranges'][2];expected[cp:cp+len(ctl)]=ctl
        assert raw==expected, 'joint whole image differs at '+str(next(i for i,(a,b) in enumerate(zip(raw,expected)) if a!=b))
        for q,z in [('stream.bin',target),('lab-reserved.bin',spare),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+q)==z
        rd=rg.typed.native_init(t,k,native.read_bytes(),[target,spare]);rg.base.runvm(k,img,rd,readonly=True);assert img.read_bytes()==raw
        print('JOINT_NATIVE_FULL_PASS',split,hashlib.sha256(target).hexdigest(),slots[:5],flush=True)
if __name__=='__main__':
    import sys
    normal('--shared' not in sys.argv)
