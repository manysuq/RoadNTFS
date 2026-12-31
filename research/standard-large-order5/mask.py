#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual full-width dirty mask/short input, admission and exact raw/native oracle."""
import argparse,fcntl,hashlib,importlib.util,json,os,subprocess,tempfile,sys
from pathlib import Path
H=Path(__file__).resolve().parent
sp=importlib.util.spec_from_file_location('std_fault_original',H.parent/'standard-session-fast'/'fault_fast.py')
orig=importlib.util.module_from_spec(sp);sp.loader.exec_module(orig)
sm,rg,nt,B=orig.sm,orig.rg,orig.nt,orig.B
sys.path.insert(0,str(H.parent/'standard-large-folio-chunks'))
from chunk_native_console import attach as attach_native_console
attach_native_console(rg.base)
a=argparse.ArgumentParser(description=__doc__);a.add_argument('--module',type=Path,required=True)
a.add_argument('--density',choices=['sparse','dense'],nargs='+',default=['sparse','dense']);modes=['bad64','chunk32','nofast','nodirect','admission','mask','shortlow','shortlast','fault']
a.add_argument('--mode',choices=modes,nargs='+',default=modes);a=a.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
sha=lambda b:hashlib.sha256(b).hexdigest()
neg={'bad64','chunk32','nofast','nodirect'}
with tempfile.TemporaryDirectory(prefix='rntfs-order5-mask-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1'
 subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',str(H/'mask_guest.c'),'-o',str(exe)],check=True)
 for density in a.density:
    d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
    seed=f['image'].read_bytes();assert len(seed)==128<<20
    records=sm.native_records(seed,f['ids']);runs=records[0][0];pages={vcn+j:l+j for vcn,l,n in runs for j in range(n)}
    assert len(pages)==4096 and len(set(pages.values()))==4096
    bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap');base_log=nt.cli('ntfscat',str(f['image']),'/$LogFile')
    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),
             ('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('expected',0o100400,v[64*B:96*B],0,0)]
    for mode in a.mode:
        w=d/mode;w.mkdir();im=w/'disk.img';im.write_bytes(seed)
        rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries+[(mode,0o100400,b'1',0,0)]))
        with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
            fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
        assert 'WARNING:' not in log and 'BUG:' not in log
        truth=bytearray(v);start=64*B;batches=blocks=partial=owners=maxn=0
        row=dict(density=density,mode=mode,module_sha256=sha(ko),seed_sha256=sha(seed))
        if mode in neg or mode=='admission':
            ares=orig.fields(log,'ORDER5_ADMISSION');assert ares==dict(rc=-1,errno=22)if mode in neg else ares==dict(rc=0,errno=0),ares
            row['admission']=ares
            if mode in neg:assert 'STANDARD_SUMMARY ' not in log
        elif mode=='mask':
            result=orig.fields(log,'ORDER5_MASK');assert result==dict(rc=32*B,errno=0),result
            truth[start:start+32*B]=bytes([0x38])*(32*B)
            truth[start:start+B]=bytes([0x72])*B
            truth[start+31*B:start+32*B]=bytes([0x84])*B
            batches,blocks,partial,owners,maxn=3,35,2,3,32;row['result']=result
        else:
            val={'shortlow':31*B,'shortlast':31*B+128,'fault':-1}[mode]
            result=orig.fields(log,'ORDER5_MASK');assert result['rc']==val and (result['errno']==14 if mode=='fault'else result['errno'] in (0,14)),result
            row['result']=result
            if val>0:
                truth[start:start+val]=bytes([0x6a])*val
                batches,blocks,partial,owners,maxn=1,(val+B-1)//B,int(val==31*B),1,(val+B-1)//B
        if mode not in neg:
            ss=orig.fields(log,'STANDARD_SUMMARY');sv=orig.fields(log,'STANDARD_FAST_SUMMARY');q=orig.fields(log,'STANDARD_LARGE_FOLIO');wide=orig.fields(log,'STANDARD_WIDE_WINDOW')
            assert ss['rc']==ss['errors']==0 and ss['batches']==batches and ss['pages']==blocks,ss
            assert sv['acknowledgements']==batches and sv['pending']==sv['mismatches']==sv['oracle_rejects']==0 and sv['full_census']==int(bool(batches)),sv
            assert q['pages']==32 and q['dirty']==0 and q['wb_owners']==owners and q['wb_blocks']==blocks and q['partial_owners']==partial,q
            if batches:assert q['max']==32 and q['large_begins']>0,q
            if mode=='mask':assert q['begins']==q['large_begins']==4 and ss['members']==4,q
            assert wide==dict(capacity=4096,extent=4096,gate=4096,max=maxn),wide
            row.update(summary=ss,session=sv,large=q,wide=wide,direct=orig.fields(log,'STANDARD_DIRECT_SUMMARY'))
        expected=bytearray(seed)
        for p,l in pages.items():expected[l*B:(l+1)*B]=truth[p*B:(p+1)*B]
        raw=im.read_bytes();assert raw==expected and sm.native_records(raw,f['ids'])==records
        for name,val in [('stream.bin',truth),('lab-reserved.bin',r),('$Bitmap',bitmap),('$LogFile',base_log)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
        native_rd=rg.typed.native_init(w,k,native,[bytes(truth),r]);ro=rg.base.runvm(k,im,native_rd,readonly=True)
        assert 'WARNING:' not in ro and 'BUG:' not in ro and im.read_bytes()==raw
        if mode not in neg:
            vr=w/'verify.gz';vr.write_bytes(rg.typed.newc(entries+[('verify',0o100400,b'1',0,0)]))
            vl=rg.base.runvm(k,im,vr);assert orig.fields(vl,'ORDER5_ADMISSION')==dict(rc=0,errno=0) and im.read_bytes()==raw
            assert orig.fields(vl,'STANDARD_WIDE_WINDOW')==dict(capacity=4096,extent=4096,gate=4096,max=0)
        row.update(only_intended_data=True,native_readonly=True,reopen=mode not in neg)
        print('ORDER5_MASK_ROW '+json.dumps(row),flush=True);im.unlink()
print('ORDER5_MASK_PASS',flush=True)
