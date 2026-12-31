#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual 64KiB folio user-copy guard, exact dirty subset, and coherence."""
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
modes=['bad','nofast','nodirect','badwave','admission','short','fault','warm','partial','small','raw-open','raw-cache']
a.add_argument('--mode',choices=modes,nargs='+',default=modes)
a=a.parse_args();assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
with tempfile.TemporaryDirectory(prefix='rntfs-large-folio-qual-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=sm.cc(z,'large-qual',(H/'qual_guest.c').read_text())
 for density in a.density:
    d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
    seed=f['image'].read_bytes();assert len(seed)==128<<20
    before=sm.native_records(seed,f['ids']);runs=before[0][0];assert c.exact_image(seed,runs,v)==seed
    native_off=nt.mapstart(runs,320*B,B,B);assert seed[native_off:native_off+B]==v[320*B:321*B]
    bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap')
    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),
             ('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('expected',0o100400,v[64*B:96*B],0,0),
             ('physical',0o100400,str(native_off).encode(),0,0),('old-page',0o100400,v[320*B:321*B],0,0)]
    for mode in a.mode:
        w=d/mode;w.mkdir();im=w/'disk.img';im.write_bytes(seed)
        rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries+[(mode,0o100400,b'1',0,0)]))
        with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
           fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
        assert 'WARNING:' not in log and 'BUG:' not in log
        raw=im.read_bytes();row=dict(density=density,mode=mode,seed_sha256=hashlib.sha256(seed).hexdigest(),module_sha256=hashlib.sha256(ko).hexdigest(),guest_sha256=hashlib.sha256(exe).hexdigest())
        if mode in ('bad','nofast','nodirect','badwave','admission'):
            assert raw==seed;ar=fields(log,'LARGE_ADMISSION')
            assert ar==dict(rc=0,errno=0) if mode=='admission' else ar==dict(rc=-1,errno=22)
            if mode=='admission':
                q=fields(log,'STANDARD_LARGE_FOLIO');assert q['pages']==16 and not any(v for k,v in q.items()if k!='pages'),q
                row['large']=q
            else:assert 'STANDARD_LARGE_FOLIO ' not in log
            row.update(no_write=True,result=ar)
        else:
            ar=fields(log,'LARGE_QUAL_RESULT');q=fields(log,'STANDARD_LARGE_FOLIO')
            assert q['pages']==16 and q['dirty']==0,q
            truth=bytearray(v)
            if mode=='short':
                assert ar['rc']==2*B+128,ar
                truth[64*B:66*B+128]=bytes([0x6a])*(2*B+128)
                batches,pages,owners,partial=1,3,1,1
                assert q['max']==16 and q['large_begins']>0 and q['scalar_blocks']>0,q
            elif mode=='fault':
                assert ar['rc']==-1 and ar['errno']==14,ar
                batches,pages,owners,partial=0,0,0,0
                assert q['max']==16 and q['large_begins']>0 and q['bio_blocks']>0,q
            elif mode=='small':
                assert ar['rc']==B,ar
                truth[64*B:65*B]=bytes([0x73])*B
                batches,pages,owners,partial=1,1,1,0
                assert q['max']==1 and q['large_begins']==0,q
            elif mode in ('raw-open','raw-cache'):
                assert ar['rc']==16*B,ar
                truth[64*B:80*B]=bytes([0x38])*(16*B);truth[320*B:336*B]=bytes([0x81])*(16*B)
                batches,pages,owners,partial=2,32,2,0
                assert q['max']==16 and q['large_begins']==2,q
            else:
                assert ar['rc']==32*B,ar
                truth[64*B:96*B]=bytes([0x5d if mode=='warm'else 0x38])*(32*B)
                if mode=='partial':
                    truth[67*B:68*B]=bytes([0x72])*B;truth[75*B:76*B]=bytes([0x84])*B
                    batches,pages,owners,partial=2,34,3,1
                else:batches,pages,owners,partial=2,64,4,0
                assert q['max']==16 and q['large_begins']==4,q
            assert q['wb_owners']==owners and q['wb_blocks']==pages and q['partial_owners']==partial,q
            assert raw==c.exact_image(seed,runs,truth) and sm.native_records(raw,f['ids'])==before
            for name,val in [('stream.bin',truth),('lab-reserved.bin',r),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
            ss=fields(log,'STANDARD_SUMMARY');sv=fields(log,'STANDARD_FAST_SUMMARY');ds=fields(log,'STANDARD_DIRECT_SUMMARY')
            assert ss['rc']==ss['errors']==0 and ss['batches']==batches and ss['pages']==pages,ss
            assert sv['acknowledgements']==batches and sv['pending']==sv['observed_error']==0,sv
            assert ds['attempts']==batches and ds['selected']==ds['drained'] and ds['fail']==ds['post_fail']==0,ds
            if mode in ('raw-open','raw-cache'):
                assert ds['selected']==1 and ds['pages']==16 and ds['openers']==int(mode=='raw-open') and ds['cache']==int(mode=='raw-cache'),ds
            else:assert ds['selected']==batches and ds['pages']==pages,ds
            native_rd=rg.typed.native_init(w,k,native,[bytes(truth),r]);ro=rg.base.runvm(k,im,native_rd,readonly=True)
            assert 'WARNING:' not in ro and 'BUG:' not in ro and im.read_bytes()==raw
            reopen=w/'verify.gz';reopen.write_bytes(rg.typed.newc(entries+[('admission',0o100400,b'1',0,0)]))
            rl=rg.base.runvm(k,im,reopen);assert 'WARNING:' not in rl and 'BUG:' not in rl and im.read_bytes()==raw
            rp=fields(rl,'STANDARD_LARGE_FOLIO');assert rp['pages']==16 and not any(v for k,v in rp.items()if k!='pages'),rp
            row.update(exact_image=True,native_readonly=True,reopen=True,result=ar,large=q,summary=ss,session=sv,direct=ds)
        print('LARGE_FOLIO_QUAL_ROW '+json.dumps(row),flush=True);im.unlink()
print('LARGE_FOLIO_QUAL_PASS',flush=True)
