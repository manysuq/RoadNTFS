#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual read wave after direct writer and concurrently disjoint file IO; synthetic only."""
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
a.add_argument('--case',choices=['admission','admit32','admit64','nofast','nomodule','bad0','bad33','bad256','nowave','refault','concurrent','raw-open-refault','raw-cache-refault'],nargs='+',
               default=['admission','admit32','admit64','nofast','nomodule','bad0','bad33','bad256','nowave','refault','concurrent','raw-open-refault','raw-cache-refault'])
a=a.parse_args();assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
with tempfile.TemporaryDirectory(prefix='rntfs-read-wave-coherence-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=sm.cc(z,'coherence',(H/'qual_guest.c').read_text())
 for density in a.density:
    d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
    seed=f['image'].read_bytes();assert len(seed)==128<<20
    before=sm.native_records(seed,f['ids']);runs=before[0][0];assert c.exact_image(seed,runs,v)==seed
    bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap')
    physical=nt.mapstart(runs,128*B,B,B);assert seed[physical:physical+B]==v[128*B:129*B]
    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),
             ('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('child-expected',0o100400,v[3000*B:3128*B],0,0),
             ('physical',0o100400,str(physical).encode(),0,0),('old-page',0o100400,v[128*B:129*B],0,0)]
    for mode in a.case:
        w=d/mode;w.mkdir();im=w/'disk.img';im.write_bytes(seed)
        rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries+[(mode,0o100400,b'1',0,0)]))
        with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
           fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
        assert 'WARNING:' not in log and 'BUG:' not in log
        raw=im.read_bytes()
        row=dict(density=density,mode=mode,seed_sha256=hashlib.sha256(seed).hexdigest(),module_sha256=hashlib.sha256(ko).hexdigest())
        if mode in ('admission','admit32','admit64','nofast','nomodule','bad0','bad33','bad256','nowave'):
            assert raw==seed;ar=fields(log,'READ_WINDOW_ADMISSION')
            assert ar==dict(rc=0,errno=0) if mode in ('admission','admit32','admit64') else ar==dict(rc=-1,errno=95 if mode=='nomodule' else 22)
            if mode in ('admission','admit32','admit64'):
                wa=fields(log,'STANDARD_READ_WAVE');assert all(i==0 for i in wa.values()),wa;row['wave']=wa
                window=fields(log,'STANDARD_READ_WINDOW');assert window==dict(requested={'admit32':32,'admit64':64,'admission':128}[mode]),window;row['window']=window
            else:assert 'STANDARD_READ_WAVE ' not in log
            assert 'STANDARD_DIRECT_SUMMARY' not in log
            row.update(no_write=True,result=ar)
        else:
            assert 'READ_WINDOW_COHERENCE=PASS' in log
            truth=bytearray(v)
            for i in range(4):
                off=(128+192*i)*B;truth[off:off+128*B]=bytes([0x21+i])*(128*B)
            assert raw==c.exact_image(seed,runs,truth) and sm.native_records(raw,f['ids'])==before
            for name,val in [('stream.bin',truth),('lab-reserved.bin',r),('$Bitmap',bitmap)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
            ss=fields(log,'STANDARD_SUMMARY');sv=fields(log,'STANDARD_FAST_SUMMARY');ds=fields(log,'STANDARD_DIRECT_SUMMARY');wa=fields(log,'STANDARD_READ_WAVE')
            assert ss['rc']==ss['errors']==0 and ss['batches']==4 and ss['pages']==512 and ss['fill_reads']>=512,ss
            assert sv['acknowledgements']==4 and sv['full_census']==1 and sv['omitted_census']==3 and sv['pending']==sv['observed_error']==0,sv
            if mode in ('raw-open-refault','raw-cache-refault'):
                assert ds['attempts']==4 and 0<ds['selected']==ds['drained']<4 and ds['pages']==128*ds['selected'],ds
                assert ds['selected']+ds['openers']+ds['cache']==4 and ds['fail']==ds['post_fail']==ds['lock']==ds['topology']==0,ds
                assert ds['openers']>=1 if mode=='raw-open-refault' else ds['cache']>=1 and ds['openers']==0
            else:
                assert ds['attempts']==ds['selected']==ds['drained']==4 and ds['pages']==512 and all(ds[k]==0 for k in ('fail','post_fail','cache','lock','openers','topology')),ds
            assert wa['submitted']==wa['drained'] and wa['pages']>=512 and wa['bios']>0 and wa['fail']==0 and wa['max']==128,wa
            assert wa['submitted']+wa['fallback']==wa['attempts'],wa
            if mode=='concurrent':
                con=fields(log,'READ_WINDOW_CONCURRENT');assert con['reader_begin']<con['writer_end'] and con['reader_end']>con['writer_begin'] and con['read_calls']==16,con
                row['app_overlap_ns']=min(con['reader_end'],con['writer_end'])-max(con['reader_begin'],con['writer_begin'])
            native_rd=rg.typed.native_init(w,k,native,[bytes(truth),r]);ro=rg.base.runvm(k,im,native_rd,readonly=True)
            assert 'WARNING:' not in ro and 'BUG:' not in ro and im.read_bytes()==raw
            reopen=w/'verify.gz';reopen.write_bytes(rg.typed.newc(entries+[('admission',0o100400,b'1',0,0)]))
            rl=rg.base.runvm(k,im,reopen);assert 'WARNING:' not in rl and 'BUG:' not in rl and im.read_bytes()==raw
            assert fields(rl,'READ_WINDOW_ADMISSION')==dict(rc=0,errno=0) and all(v==0 for v in fields(rl,'STANDARD_READ_WAVE').values())
            window=fields(log,'STANDARD_READ_WINDOW');assert window==dict(requested=128)
            row.update(exact_image=True,native_readonly=True,reopen=True,summary=ss,session=sv,direct=ds,wave=wa,window=window)
        print('READ_WINDOW_QUAL_ROW '+json.dumps(row),flush=True);im.unlink()
print('READ_WINDOW_QUAL_PASS',flush=True)
