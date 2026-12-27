#!/usr/bin/env python3
"""Attribute synchronous ordinary costs; counts wall-clock, not CPU cycles.
Runs only on disposable generated regular files. This is diagnostic only."""
from pathlib import Path
import tempfile,hashlib,struct,os,re,fcntl,json,subprocess as sp
import extent_io as extent
import stamped_stream as stream
fw=extent.fw;rg=fw.rg;nt=fw.nt;B=4096
PARTS=('admit','file','guardhome','map','census','digest','open','data','fence','decision','publish')
def build(dst,base=extent):
 base.build(dst)
 p=dst/'extent-commit-prof.h';p.write_text('''/* SPDX-License-Identifier: GPL-2.0-only */
static void ew_step(u64 *state,size_t i) {
 u64 t=ktime_get_ns();state[1+i]=t-state[0];state[0]=t;
}
''')
 p=dst/'guest_swap_kernel.h';s=p.read_text();i=s.index('static int typed_publish_locked(');j=s.index('static int typed_buffered_commit(',i);a=s[i:j]
 a=fw.R(a,'    lockdep_assert_held','    u64 stage[12]={ktime_get_ns()};\n    lockdep_assert_held')
 for k,what in enumerate(('    rc=expected(mnt,w,epoch);','    rc=super_checkpoint_group(mnt,w);','    rc=rntfs_cache_file_checked_record(','    rc=audit(sb,w,epoch+1,','    memcpy(w->sp_next,','    rc=ss_open(sb,w);','    rc=wf_data(','    rc=fence(sb);','    rc=ss_decide(','    memcpy(data->parser,','    rc=0;\nout:')):
  a=fw.R(a,what,f'    ew_step(stage,{k});\n'+what)
 fmt=' '.join(k+'=%llu' for k in PARTS)
 a=fw.R(a,'    rc=0;\nout:',f'    pr_info("PHASE_ORDINARY epoch=%llu pages=%zu {fmt}\\n",epoch+1,batch->count,'+','.join(f'stage[{k+1}]' for k in range(len(PARTS)))+');\n    rc=0;\nout:')
 p.write_text(s[:i]+'#include "extent-commit-prof.h"\n'+a+s[j:])
def run(base=None):
 pkg=base or extent;v,res=rg.payload();res=res[:256*B];k=Path(os.environ['RK_SWAP_MODULES'])
 with tempfile.TemporaryDirectory(prefix='rntfs-private-phase-ordinary-')as tmp:
  z=Path(tmp);t=z/'media';t.mkdir();f=stream.plain.prep(t,True,v,res,1);a=f['image'].read_bytes();bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap')
  seed,pin=stream.arm(t,f,a,stream.stamped);target,scratch,maps=stream.normal_goal(v[0],res,f['origins']);old=stream.native_records(a,f['ids'])
  body=(fw.D/'stamped_stream.c').read_text();body=fw.R(body,'char *str=msgs;', '''char *entry=msgs;while((entry=strstr(entry,"PHASE_ORDINARY epoch="))){char *end=strchr(entry,'\\n');ck(end!=NULL,"phase line");printf("OBS %.*s\\n",(int)(end-entry),entry);entry=end+1;}
   char *str=msgs;''')
  guest=stream.cc(z,'profile',(rg.HERE/'range_bench_init.c').read_text().split('int main(void)')[0]+body)
  src=z/'common-module';build(src,pkg);ko=rg.base.build(src,k);digest=hashlib.sha256(ko).hexdigest()
  rd=z/'case.gz';rd.write_bytes(rg.typed.newc([('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,guest,0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,pin,0,0)]))
  native=stream.stock_init(z)
  cases=[]
  with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
   fcntl.flock(lk,fcntl.LOCK_EX)
   for trial in range(2):
    img=z/'trial.img';img.write_bytes(seed);log=rg.base.runvm(k,img,rd)
    phases=[{k:int(v)for k,v in re.findall(r'(\w+)=(\d+)',row)} for row in re.findall(r'(?m)^OBS PHASE_ORDINARY ([^\r\n]+)',log)]
    assert [r['epoch']for r in phases]==list(range(1,17))
    assert all(r['pages']==256 and all(p in r for p in PARTS)for r in phases)
    fs=list(map(int,re.findall(r'(?m)^FS \d+ (\d+)',log))); assert len(fs)==16
    sums={p:sum(r[p]for r in phases)for p in PARTS}
    assert all(sum(r[p]for p in PARTS)<=dt for r,dt in zip(phases,fs))
    raw=img.read_bytes();now=stream.native_records(raw,f['ids']);m=re.search(r'LIVE_SI (\d+) (\d+) (\d+) (\d+)',log);assert m
    ls=list(map(int,m.groups()));assert now[0][1][1:3]==(stream.ticks(ls[:2]),stream.ticks(ls[2:]))
    assert now[0][1][0]==old[0][1][0] and now[0][1][3]==old[0][1][3] and now[1][1]==old[1][1] and [r[0]for r in now]==maps
    for name,data in [('stream.bin',target),('lab-reserved.bin',scratch),('$Bitmap',bitmap)]: assert nt.cli('ntfscat',str(img),'/'+name)==data
    if not trial:
     stock=rg.typed.native_init(z,k,native,[target,scratch]);rg.base.runvm(k,img,stock,readonly=True);assert img.read_bytes()==raw
    case=dict(trial=trial+1,sum_ns=sums,fsync_ns=fs,epoch_phases=phases);cases.append(case)
    print('PHASE_SUM '+json.dumps(dict(trial=trial+1,sum_ns=sums,total_fsync_ns=sum(fs))),flush=True)
  print('ORDINARY_COMMIT_PROFILES '+json.dumps(dict(module_sha256=digest,unit='guest elapsed ns; not CPU',target_bytes=len(target),cases=cases)),flush=True)
if __name__=='__main__':run()
