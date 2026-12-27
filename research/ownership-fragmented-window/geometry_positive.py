#!/usr/bin/env python3
"""One actual module, differing native DATA sizes + non-power-of-two reserve."""
from pathlib import Path
import tempfile,hashlib,struct,os,re,fcntl,json,subprocess as sp
import runtime_geometry as rgm
import positive
from two_mounts import cc
fw=rgm.fw;rg=fw.rg;nt=fw.nt;B=4096
def marker(T,Q):
 n=len(T);k=len(Q)
 if T==list(range(n)) and Q==list(range(n,n+k)):return bytes(512)
 rs=[]
 for arr in (T,Q):
  a=[]
  for p in arr:
   if a and a[-1][0]+a[-1][1]==p and (a[-1][0]<n)==(p<n):a[-1][1]+=1
   else:a.append([p,1])
  rs.append(a)
 a,b=rs;assert max(len(a),len(b))<=32
 w=bytearray(512);struct.pack_into('<4sHHBBH',w,0,b'RWM1',n,k,len(a),len(b),0)
 for i,(p,l) in enumerate(a+b):struct.pack_into('<HH',w,12+i*4,p,l)
 return bytes(w)
def stock_init(t):
 s=(rg.HERE.parent/'ownership-swap'/'guest_native_init.c').read_text();s=s.replace('st.st_size==16777216&&','st.st_size>0&&');s=s.replace('for(int j=0;j<256;j++){','for(off_t pos=0;pos<st.st_size;pos+=sizeof(a)){\n size_t n=(size_t)(st.st_size-pos)<sizeof(a)?(size_t)(st.st_size-pos):sizeof(a);').replace('read(fd,a,sizeof(a))==(ssize_t)sizeof(a)','read(fd,a,n)==(ssize_t)n').replace('read(g,b,sizeof(b))==(ssize_t)sizeof(b)','read(g,b,n)==(ssize_t)n').replace('memcmp(a,b,sizeof(a))','memcmp(a,b,n)')
 return cc(t,'stock',s)
def run():
 k=Path(os.environ['RK_SWAP_MODULES']);seed,res=rg.payload();proof=[]
 with tempfile.TemporaryDirectory(prefix='rntfs-private-runtime-sizes-')as tmp:
  z=Path(tmp);src=z/'module';rgm.build(src);ko=rg.base.build(src,k);digest=hashlib.sha256(ko).hexdigest();native=stock_init(z)
  for shape,(n,slots) in enumerate([(1537,47),(4099,83)]):
   t=z/str(shape);t.mkdir();original=(seed[0]*2)[:n*B];spare=res[:slots*B];v=[original]*3
   f=rgm.prep(t,bool(shape),v,spare,shape);img=f['image'];a,b=[r[0]for r in f['origins'][0][1:]]
   h=slots//2;off1=a-h//2;off2=b-h//2;end=n-h
   jobs=[[off1,off1+h],[off2],[off2],[off1],[a-h//4,off2],[end]]
   truth,target,scratch,decisions,runs=positive.snapshot(f,img.read_bytes(),original,spare,jobs,call_pages=h,make_marker=marker,make_wire=rgm.wire)
   bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
   c=(fw.D/'pid1.c').read_text().replace('const int a=FIRST,b=SECOND,jobs[6][2]={{a-16,a+16},{b-16,-1},{b-16,-1},{a-16,-1},{a-8,b-16},{4032,-1}};', 'const int jobs[6][2]={'+','.join('{'+','.join(str(q)for q in row+([-1]if len(row)==1 else []))+'}' for row in jobs)+'};')
   c=c.replace('const size_t n=16u<<20,wide=32*B;',f'const size_t n={n}UL*B,wide={h}UL*B;')
   source=(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+c
   entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,cc(t,'guest',source),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('expected-0',0o100400,original,0,0)]
   rd=t/'init.gz';rd.write_bytes(rg.typed.newc(entries));stockrd=rg.typed.native_init(t,k,native,[target,scratch])
   with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
    fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,img,rd);assert 'FRAGMENTED_WINDOW_WIDE=PASS' in log
    assert list(map(int,re.findall(r'RANGE_DATA pages=(\d+)',log)))==decisions
    raw=img.read_bytes()
    if raw!=truth:
     off=next(i for i,(a,b)in enumerate(zip(raw,truth))if a!=b);raise AssertionError(('physical expected',off))
    for file,want in [('stream.bin',target),('lab-reserved.bin',scratch),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(img),'/'+file)==want
    rg.base.runvm(k,img,stockrd,readonly=True);assert img.read_bytes()==truth
   record=dict(module_sha256=digest,target_pages=n,reserve_pages=slots,call_bytes=h*B,decision_pages=decisions,fsync=6,pwrite=8,run_counts=runs,origin=f['origins'],whole_128MiB_sha256=hashlib.sha256(truth).hexdigest());proof.append(record);print('REAL_RUNTIME_GEOMETRY '+json.dumps(record),flush=True)
  assert len(proof)==2;print('DYNAMIC_GEOMETRY_TWO_NATIVE_FILES_PASS',flush=True)
if __name__=='__main__':run()
