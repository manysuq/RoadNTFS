#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual synthetic raw-cache presence/held opener fallback, partial refusal and refault checks."""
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
a=a.parse_args();assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
with tempfile.TemporaryDirectory(prefix='rntfs-direct-coherence-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=sm.cc(z,'coherence',(H/'qual_guest.c').read_text())
 for density in a.density:
    d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
    seed=f['image'].read_bytes();assert len(seed)==128<<20
    before=sm.native_records(seed,f['ids']);runs=before[0][0]
    assert c.exact_image(seed,runs,v)==seed
    native_off=nt.mapstart(runs,320*B,B,B);assert seed[native_off:native_off+B]==v[320*B:321*B]
    bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap')
    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),
             ('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('physical',0o100400,str(native_off).encode(),0,0),('old-page',0o100400,v[320*B:321*B],0,0)]
    for mode in ('admission','nofast','nomodule','refault','raw-open','raw-cache'):
        w=d/mode;w.mkdir();im=w/'disk.img';im.write_bytes(seed)
        rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries+[(mode,0o100400,b'1',0,0)]))
        with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
           fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
        assert 'WARNING:' not in log and 'BUG:' not in log
        raw=im.read_bytes()
        row=dict(density=density,mode=mode,seed_sha256=hashlib.sha256(seed).hexdigest(),module_sha256=hashlib.sha256(ko).hexdigest())
        if mode in ('admission','nofast','nomodule'):
            assert raw==seed;ar=fields(log,'DIRECT_ADMISSION')
            assert ar==dict(rc=0,errno=0) if mode=='admission' else ar==dict(rc=-1,errno=95 if mode=='nomodule' else 22)
            if mode=='admission':
                ds=fields(log,'STANDARD_DIRECT_SUMMARY');assert all(i==0 for i in ds.values()),ds
                row['direct']=ds
            else:assert 'STANDARD_DIRECT_SUMMARY' not in log
            row.update(no_write=True,result=ar)
        else:
            assert 'DIRECT_COHERENCE=PASS' in log
            truth=bytearray(v);truth[61*B:62*B]=bytes([0x39])*B
            if mode=='refault':truth[61*B+17:61*B+90]=bytes([0x65])*73
            else:truth[320*B:321*B]=bytes([0x81])*B
            assert raw==c.exact_image(seed,runs,truth) and sm.native_records(raw,f['ids'])==before
            for name,val in [('stream.bin',truth),('lab-reserved.bin',r),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
            ss=fields(log,'STANDARD_SUMMARY');sv=fields(log,'STANDARD_FAST_SUMMARY');ds=fields(log,'STANDARD_DIRECT_SUMMARY')
            assert ss['rc']==ss['errors']==0 and ss['batches']==ss['pages']==2 and ss['fill_reads']>=2,ss
            assert sv['acknowledgements']==2 and sv['full_census']==sv['omitted_census']==1 and sv['pending']==sv['observed_error']==0,sv
            assert ds['attempts']==2 and ds['selected']==ds['drained'] and ds['fail']==ds['post_fail']==ds['lock']==ds['topology']==0,ds
            if mode=='raw-open':assert ds['openers']==ds['selected']==ds['pages']==1 and ds['cache']==0,ds
            elif mode=='raw-cache':assert ds['cache']==ds['selected']==ds['pages']==1 and ds['openers']==0,ds
            else: assert ds['selected']==ds['pages']==2 and ds['cache']==ds['openers']==0,ds
            native_rd=rg.typed.native_init(w,k,native,[bytes(truth),r])
            ro=rg.base.runvm(k,im,native_rd,readonly=True)
            assert 'WARNING:' not in ro and 'BUG:' not in ro and im.read_bytes()==raw
            # Reopen Standard with correct opt-ins and no write; zero direct/ACK.
            reopen=w/'verify.gz';reopen.write_bytes(rg.typed.newc(entries+[('admission',0o100400,b'1',0,0)]))
            rl=rg.base.runvm(k,im,reopen);assert 'WARNING:' not in rl and 'BUG:' not in rl and im.read_bytes()==raw
            assert fields(rl,'DIRECT_ADMISSION')==dict(rc=0,errno=0) and all(v==0 for v in fields(rl,'STANDARD_DIRECT_SUMMARY').values())
            row.update(exact_image=True,native_readonly=True,reopen=True,summary=ss,session=sv,direct=ds)
        print('DIRECT_QUAL_ROW '+json.dumps(row),flush=True);im.unlink()
print('DIRECT_QUAL_PASS',flush=True)
