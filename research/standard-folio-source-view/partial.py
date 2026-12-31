#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual guest short copy/EFAULT, warm reuse and no-write admission."""
import argparse,fcntl,hashlib,json,os,re,sys,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
sys.path.insert(0,str(H.parent/'standard-data-only'))
import compare_session_shadow as c
sm,rg,nt,B=c.sm,c.rg,c.nt,c.B
def fields(log,tag):
    found=re.findall(r'^'+tag+r' ([^\r\n]+)',log,re.M)
    assert len(found)==1,(tag,found)
    return {k:int(v)for k,v in re.findall(r'(\w+)=(-?\d+)',found[0])}
a=argparse.ArgumentParser(description=__doc__);a.add_argument('--module',type=Path,required=True)
a.add_argument('--density',choices=['sparse','dense'],nargs='+',default=['sparse','dense'])
a.add_argument('--mode',choices=['admission','short','fault','warm'],nargs='+',default=['admission','short','fault','warm'])
a=a.parse_args();assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
with tempfile.TemporaryDirectory(prefix='rntfs-pool-qual-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=sm.cc(z,'pool-qual',(H/'qual_guest.c').read_text())
 for density in a.density:
    d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
    seed=f['image'].read_bytes();assert len(seed)==128<<20
    before=sm.native_records(seed,f['ids']);runs=before[0][0];assert c.exact_image(seed,runs,v)==seed
    bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap')
    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),
             ('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('expected',0o100400,v[61*B:93*B],0,0)]
    for mode in a.mode:
        w=d/mode;w.mkdir();im=w/'disk.img';im.write_bytes(seed)
        rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries+[(mode,0o100400,b'1',0,0)]))
        with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
           fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
        assert 'WARNING:' not in log and 'BUG:' not in log
        raw=im.read_bytes();row=dict(density=density,mode=mode,seed_sha256=hashlib.sha256(seed).hexdigest(),module_sha256=hashlib.sha256(ko).hexdigest(),guest_sha256=hashlib.sha256(exe).hexdigest())
        if mode=='admission':
            assert raw==seed;ar=fields(log,'VIEW_ADMISSION');assert ar==dict(rc=0,errno=0),ar
            ds=fields(log,'STANDARD_DIRECT_SUMMARY');assert not any(ds.values()),ds
            row.update(no_write=True,result=ar,direct=ds)
        else:
            ar=fields(log,'VIEW_QUAL_RESULT')
            truth=bytearray(v)
            if mode=='short':
                n=ar['rc'];assert 2*B<=n<=2*B+128,ar
                truth[61*B:61*B+n]=bytes([0x6a])*n
            elif mode=='fault':
                assert ar['rc']==-1 and ar['errno']==14,ar
            else:
                assert ar['rc']==32*B,ar
                truth[61*B:93*B]=bytes([0x5d if mode=='warm' else 0x38])*(32*B)
            assert raw==c.exact_image(seed,runs,truth) and sm.native_records(raw,f['ids'])==before
            for name,val in [('stream.bin',truth),('lab-reserved.bin',r),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
            ss=fields(log,'STANDARD_SUMMARY');sv=fields(log,'STANDARD_FAST_SUMMARY');ds=fields(log,'STANDARD_DIRECT_SUMMARY')
            batches=0 if mode=='fault' else 2 if mode=='warm' else 1
            pages=0 if mode=='fault' else (ar['rc']+B-1)//B if mode=='short' else 64 if mode=='warm' else 32
            assert ss['rc']==ss['errors']==0 and ss['batches']==batches and ss['pages']==pages,ss
            assert sv['acknowledgements']==batches and sv['pending']==sv['observed_error']==0,sv
            assert ds['attempts']==ds['selected']==ds['drained']==batches and ds['pages']==pages and ds['fail']==ds['post_fail']==0,ds
            native_rd=rg.typed.native_init(w,k,native,[bytes(truth),r]);ro=rg.base.runvm(k,im,native_rd,readonly=True)
            assert 'WARNING:' not in ro and 'BUG:' not in ro and im.read_bytes()==raw
            reopen=w/'verify.gz';reopen.write_bytes(rg.typed.newc(entries+[('admission',0o100400,b'1',0,0)]))
            rl=rg.base.runvm(k,im,reopen);assert 'WARNING:' not in rl and 'BUG:' not in rl and im.read_bytes()==raw
            rp=fields(rl,'STANDARD_DIRECT_SUMMARY');assert not any(rp.values()),rp
            row.update(exact_image=True,native_readonly=True,reopen=True,result=ar,summary=ss,session=sv,direct=ds)
        print('SOURCE_VIEW_PARTIAL_ROW '+json.dumps(row),flush=True);im.unlink()
print('SOURCE_VIEW_PARTIAL_PASS',flush=True)
