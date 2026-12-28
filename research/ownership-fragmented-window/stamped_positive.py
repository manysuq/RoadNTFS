#!/usr/bin/env python3
"""Real buffered writers, durable DATA+content times in one native image."""
from pathlib import Path
import tempfile,hashlib,struct,os,re,fcntl,json
import runtime_time as gate
import geometry_positive as gp
import positive
from two_mounts import cc
fw=gate.fw;rg=fw.rg;nt=fw.nt;B=4096
def guest(t,n,h,jobs,opts="typed_delay_ms=60000"):
 c=(fw.D/'pid1.c').read_text().replace('typed_delay_ms=60000',opts)
 c=fw.R(c,'const int a=FIRST,b=SECOND,jobs[6][2]={{a-16,a+16},{b-16,-1},{b-16,-1},{a-16,-1},{a-8,b-16},{4032,-1}};','const int jobs[6][2]={'+','.join('{'+','.join(str(q)for q in row+([-1]if len(row)==1 else []))+'}' for row in jobs)+'};')
 c=fw.R(c,'const size_t n=16u<<20,wide=32*B;',f'const size_t n={n}UL*B,wide={h}UL*B;')
 c=fw.R(c,'int call=0;', 'int call=0; struct timespec last={0};')
 c=fw.R(c,'  if(m==0||m==2)', '''  if(call){struct stat x;ck(!fstat(f,&x)&&x.st_mtim.tv_sec==last.tv_sec&&x.st_mtim.tv_nsec==last.tv_nsec&&x.st_ctim.tv_sec==last.tv_sec&&x.st_ctim.tv_nsec==last.tv_nsec,"cold real SI");}
  if(m==0||m==2)''')
 c=fw.R(c,'    ck(pwrite(f,block,wide,(off_t)off)==(ssize_t)wide,"wide pwrite");','''    struct timespec now={2000000000L-call*259200L,123456700};
    ck(!clock_settime(CLOCK_REALTIME,&now),"test guest clock");
    ck(pwrite(f,block,wide,(off_t)off)==(ssize_t)wide,"wide pwrite");
    struct stat x;ck(!fstat(f,&x)&&x.st_mtim.tv_sec==now.tv_sec&&x.st_ctim.tv_sec==now.tv_sec&&x.st_mtim.tv_nsec==x.st_ctim.tv_nsec&&x.st_mtim.tv_nsec%100==0,"live real SI");last=x.st_mtim;
    printf("CONTENT_MARK %d %lld %lu\\n",call,(long long)last.tv_sec,(unsigned long)last.tv_nsec);''')
 return cc(t,'stamped-guest','#include <sys/stat.h>\n'+(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+c)
def run(gate=gate,module=None,opts="typed_delay_ms=60000"):
 k=Path(os.environ['RK_SWAP_MODULES']);seed,res=rg.payload();proof=[]
 with tempfile.TemporaryDirectory(prefix='rntfs-private-dynamic-content-si-')as tmp:
  z=Path(tmp)
  if module is None:
   src=z/'module';gate.build(src);ko=rg.base.build(src,k)
  else:
   assert module.is_file()and not module.is_symlink();ko=module.read_bytes()
  digest=hashlib.sha256(ko).hexdigest();native=gp.stock_init(z)
  for shape,(n,slots) in enumerate([(1537,47),(4099,83)]):
   t=z/str(shape);t.mkdir();original=(seed[0]*2)[:n*B];spare=res[:slots*B]
   f=gate.prep(t,bool(shape),[original]*3,spare,shape);img=f['image'];seedimg=img.read_bytes()
   a,b=[r[0]for r in f['origins'][0][1:]];h=slots//2;off1=a-h//2;off2=b-h//2
   jobs=[[off1,off1+h],[off2],[off2],[off1],[a-h//4,off2],[n-h]]
   bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
   entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,guest(t,n,h,jobs,opts),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('expected-0',0o100400,original,0,0)]
   rd=t/'init.gz';rd.write_bytes(rg.typed.newc(entries))
   with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
    fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,img,rd);assert 'FRAGMENTED_WINDOW_WIDE=PASS' in log
    marks={int(r):(int(s)+11644473600)*10**7+int(ns)//100 for r,s,ns in re.findall(r'CONTENT_MARK (\d+) (\d+) (\d+)',log)}
    assert list(marks)==list(range(1,9)) and list(marks.values())==sorted(marks.values(),reverse=True)
    truth,target,scratch,decisions,runs=positive.snapshot(f,seedimg,original,spare,jobs,call_pages=h,make_marker=gp.marker,make_wire=gate.wire,content_times=marks)
    assert list(map(int,re.findall(r'RANGE_DATA pages=(\d+)',log)))==decisions
    raw=img.read_bytes()
    if raw!=truth:
     off=next(i for i,(a,b)in enumerate(zip(raw,truth))if a!=b);raise AssertionError(('physical expected',off,raw[off:off+16].hex(),truth[off:off+16].hex()))
    for file,want in [('stream.bin',target),('lab-reserved.bin',scratch),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+file)==want
    stockrd=rg.typed.native_init(t,k,native,[target,scratch]);rg.base.runvm(k,img,stockrd,readonly=True);assert img.read_bytes()==truth
   record=dict(module_sha256=digest,module_options=opts,target_pages=n,reserve_pages=slots,call_bytes=h*B,decision_pages=decisions,fsync=6,pwrite=8,observed_100ns=marks,run_counts=runs,origin=f['origins'],whole_128MiB_sha256=hashlib.sha256(truth).hexdigest())
   proof.append(record);print('REAL_STAMPED_GEOMETRY '+json.dumps(record),flush=True)
  assert len(proof)==2;print('STAMPED_GEOMETRY_TWO_NATIVE_FILES_PASS',flush=True)
if __name__=='__main__':run()
