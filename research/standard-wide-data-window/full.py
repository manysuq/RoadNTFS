#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual 4096-view batch early/late write and checked-flush failures, raw cache fallback."""
import argparse,fcntl,hashlib,importlib.util,json,os,re,subprocess,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
sp=importlib.util.spec_from_file_location('std_fault_original',H.parent/'standard-session-fast'/'fault_fast.py')
orig=importlib.util.module_from_spec(sp);sp.loader.exec_module(orig)
sm,rg,nt,B=orig.sm,orig.rg,orig.nt,orig.B
import sys
sys.path.insert(0,str(H.parent/'standard-large-folio-chunks'))
from chunk_native_console import attach as attach_native_console
attach_native_console(rg.base)
a=argparse.ArgumentParser(description=__doc__);a.add_argument('--module',type=Path,required=True)
a.add_argument('--density',choices=['sparse','dense'],nargs='+',default=['sparse','dense'])
a.add_argument('--mode',choices=['early','late','flush','raw-open','raw-cache'],nargs='+',default=['early','late','flush','raw-open','raw-cache']);a=a.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
new=bytes([0x7d])*B
def spans(pages):
    # Independently derive starts of the original physical BIO partitions:
    # pinned Linux 7.3.8 BIO_MAX_VECS=256, same as exact original sink.
    out=[];i=0
    while i<4096:
        j=i+1
        while j<4096 and j-i<256 and pages[j]==pages[i]+j-i:j+=1
        out.append(i);i=j
    return out
def ranges(changes):
    out=[]
    for p,ch in enumerate(changes):
        if out and out[-1][2]==ch and out[-1][0]+out[-1][1]==p:out[-1][1]+=1
        else:out.append([p,1,ch])
    return out
with tempfile.TemporaryDirectory(prefix='rntfs-wide-eio-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1'
 subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',str(H/'full_guest.c'),'-o',str(exe)],check=True)
 for density in a.density:
    d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
    seed=f['image'].read_bytes();assert len(seed)==128<<20
    records=sm.native_records(seed,f['ids']);runs=records[0][0];pages={vcn+j:l+j for vcn,l,n in runs for j in range(n)}
    assert len(pages)==4096 and len(set(pages.values()))==4096
    starts=spans(pages);early=starts[0];late=next(i for i in starts if i>=2048)
    assert early==0 and late>=2048
    raw_bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap')
    base_log=nt.cli('ntfscat',str(f['image']),'/$LogFile')
    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),
             ('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),
             ('physical',0o100400,str(pages[0]*B).encode(),0,0),('old-page',0o100400,v[:B],0,0)]
    for mode in a.mode:
      success=mode.startswith('raw-')
      for qualified in ((False,)if success else (False,True)):
        w=d/f'{mode}-{int(qualified)}';w.mkdir();im=w/'disk.img';im.write_bytes(seed)
        rd=w/'guest.gz';extra=[(mode,0o100400,b'1',0,0)]+([('qualified',0o100400,b'1',0,0)]if qualified else [])
        rd.write_bytes(rg.typed.newc(entries+extra))
        boundary=early if mode=='early'else late if mode=='late'else None
        sector=pages[boundary]*B//512 if boundary is not None else None
        if success:
          with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
            fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
        else:
          # Original fault runner owns the same timing flock itself; do not
          # recursively acquire it via a distinct file description.
          log=orig.runfault(k,im,rd,sector,w,qualified,'write'if boundary is not None else 'flush')
        assert 'WARNING:' not in log and 'BUG:' not in log
        if success:assert 'WIDE_DATA_SUCCESS=PASS' in log;result=dict(success=True)
        else:
          result=orig.fields(log,'WIDE_FAULT_RESULT');assert result==dict(first_errno=5,second_errno=5,next_write_errno=5),result
        ss=orig.fields(log,'STANDARD_SUMMARY');sv=orig.fields(log,'STANDARD_FAST_SUMMARY')
        q=orig.fields(log,'STANDARD_LARGE_FOLIO');dv=orig.fields(log,'STANDARD_DIRECT_SUMMARY');wide=orig.fields(log,'STANDARD_WIDE_WINDOW')
        assert wide==dict(capacity=4096,extent=4096,gate=4096,max=4096 if success else 16*int(qualified)),wide
        assert q['dirty']==0 and q['wb_blocks']==4096+16*int(qualified) and q['max']==16 and q['partial_owners']==0,q
        assert ss['rc']==(0 if success else -5) and ss['batches']==(1 if success else int(qualified)) and ss['pages']==(4096 if success else 16*int(qualified)),ss
        assert sv['acknowledgements']==ss['batches'] and sv['pending']==0 and sv['full_census']==1 and sv['omitted_census']==int(qualified),sv
        assert dv['attempts']==1+int(qualified) and dv['post_fail']==0,dv
        if success:
          assert dv['selected']==dv['drained']==dv['pages']==dv['fail']==0 and dv['openers']==int(mode=='raw-open') and dv['cache']==int(mode=='raw-cache'),dv
        else:
          assert dv['selected']==dv['drained']==1+int(qualified) and dv['pages']==4096+16*int(qualified) and dv['fail']==int(boundary is not None),dv
          assert not any(dv[k]for k in ('openers','cache','lock','topology')),dv
        raw=im.read_bytes();at=0;actual=bytearray(v);changes=[0]*4096
        for p,l in sorted(pages.items(),key=lambda z:z[1]):
          off=l*B;assert raw[at:off]==seed[at:off]
          old=bytes([0x39])*B if qualified and 1200<=p<1216 else seed[off:off+B]
          got=raw[off:off+B];assert got in (old,new),(p,mode,'unexpected DATA')
          changes[p]=int(got==new);actual[p*B:(p+1)*B]=got;at=off+B
        assert raw[at:]==seed[at:] and sm.native_records(raw,f['ids'])==records
        if success or mode=='flush':assert all(changes)
        else:assert changes[boundary]==0
        for name,val in [('stream.bin',actual),('lab-reserved.bin',r),('$Bitmap',raw_bitmap),('$LogFile',base_log)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
        native_rd=rg.typed.native_init(w,k,native,[bytes(actual),r]);ro=rg.base.runvm(k,im,native_rd,readonly=True)
        assert 'WARNING:' not in ro and 'BUG:' not in ro and im.read_bytes()==raw
        if success:
          verify=w/'verify.gz';verify.write_bytes(rg.typed.newc(entries+[('verify',0o100400,b'1',0,0)]))
          vl=rg.base.runvm(k,im,verify);assert 'WIDE_REOPEN=PASS'in vl and im.read_bytes()==raw
          assert orig.fields(vl,'STANDARD_WIDE_WINDOW')==dict(capacity=4096,extent=4096,gate=4096,max=0)
        row=dict(density=density,mode=mode,qualified=qualified,boundary=boundary,sector=sector,expected_bio_starts=starts,
                 errors=result,wide=wide,summary=ss,session=sv,large=q,direct=dv,changed=sum(changes),changed_runs=ranges(changes),
                 only_intended_data=True,native_readonly=True,reopen=success,module_sha256=hashlib.sha256(ko).hexdigest(),
                 seed_sha256=hashlib.sha256(seed).hexdigest())
        print('WIDE_DATA_FULL_ROW '+json.dumps(row),flush=True);im.unlink()
print('WIDE_DATA_FULL_PASS',flush=True)
