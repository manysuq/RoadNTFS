#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Deterministic actual synthetic reader lease vs writer admission/publish, EIO/raw oracle."""
import argparse,fcntl,hashlib,importlib.util,json,os,subprocess,sys,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
sp=importlib.util.spec_from_file_location('std_fault_original',H.parent/'standard-session-fast'/'fault_fast.py')
orig=importlib.util.module_from_spec(sp);sp.loader.exec_module(orig)
sm,rg,nt,B=orig.sm,orig.rg,orig.nt,orig.B
sys.path.insert(0,str(H.parent/'standard-large-folio-chunks'))
from chunk_native_console import attach as attach_native_console
attach_native_console(rg.base)
a=argparse.ArgumentParser(description=__doc__);a.add_argument('--module',type=Path,required=True)
a.add_argument('--density',choices=['sparse','dense'],nargs='+',default=['sparse','dense']);modes=['success-publish','success-admission','fault-publish','fault-admission','fault-multi'];a.add_argument('--mode',choices=modes,nargs='+',default=modes);a=a.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
sha=lambda b:hashlib.sha256(b).hexdigest();logical=[1500,1700,1900,2100]
with tempfile.TemporaryDirectory(prefix='rntfs-parallel-mixed-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1'
 subprocess.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror',str(H/'mixed_guest.c'),'-o',str(exe)],check=True)
 for density in a.density:
    d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
    seed=f['image'].read_bytes();assert len(seed)==128<<20
    records=sm.native_records(seed,f['ids']);runs=records[0][0];pages={vcn+j:l+j for vcn,l,n in runs for j in range(n)};assert len(pages)==4096 and len(set(pages.values()))==4096
    bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap');base_log=nt.cli('ntfscat',str(f['image']),'/$LogFile')
    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('expected',0o100400,b''.join(v[p*B:(p+1)*B]for p in logical),0,0)]
    for mode in a.mode:
      fault=mode.startswith('fault-');admit=mode.endswith('admission');multi=mode.endswith('multi');nr=4 if multi else 1
      for qual in ((False,True)if fault else(False,)):
        w=d/f'{mode}-{int(qual)}';w.mkdir();im=w/'disk.img';im.write_bytes(seed)
        markers=[n for n,yes in [('fault',fault),('admission',admit),('multi',multi),('qualified',qual)]if yes]
        rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries+[(m,0o100400,b'1',0,0)for m in markers]))
        sector=pages[logical[0]]*B//512 if fault else None
        if fault:log=orig.runfault(k,im,rd,sector,w,qual,'read')
        else:
            with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
        assert 'WARNING:' not in log and 'BUG:' not in log
        res=orig.fields(log,'PARALLEL_MIXED_RESULT');assert res['readers']==nr and res['successes']+res['errors']==nr and res['fault']==int(fault)and res['admission']==int(admit),res
        if fault:assert res['writer_rc']==-1 and res['writer_errno']==res['repeat_errno']==res['next_errno']==5 and res['errors']>=1,res
        else:assert res['writer_rc']==(B if admit else 0) and res['successes']==nr and res['errors']==0,res
        g=orig.fields(log,'STANDARD_PARALLEL_READ');assert g['leases']==g['released'] and g['leases']>=nr and g['submits']==g['completed']==nr and g['inflight']==g['active']==0 and 1<=g['peak']<=nr,g
        assert g['writer_checks']==sum(g[x+'_entries']for x in ('admit','publish','fsync','close')) and g['writer_wait_ns']==sum(g[x+'_wait_ns']for x in ('admit','publish','fsync','close')),g
        # Actual delayed lease marker is observed before the writer call;
        # require the intended writer entry (not just final fsync) waited.
        kind='admit'if admit else 'publish';assert g[kind+'_wait_ns']>=50_000_000 and res['writer_ns']>=50_000_000,g
        ss=orig.fields(log,'STANDARD_SUMMARY');sv=orig.fields(log,'STANDARD_FAST_SUMMARY');one=orig.fields(log,'STANDARD_LARGE_SINGLE_READ');direct=orig.fields(log,'STANDARD_DIRECT_SUMMARY')
        acks=int(qual)if fault else 1;blocks=16*int(qual)if fault else 1
        assert ss['rc']==(-5 if fault else 0) and ss['batches']==acks and ss['pages']==blocks,ss
        assert sv['acknowledgements']==acks and sv['observed_error']==int(fault)and sv['pending']==0,sv
        assert one['mode']==2 and one['direct']==nr and one['fallback']==0 and one['requested']==g['leases'],one
        if fault:assert one['fail']>=1,one
        else:assert one['fail']==0 and g['leases']==nr,one
        assert direct['attempts']==direct['selected']==direct['drained']==acks and direct['pages']==blocks,direct
        truth=bytearray(v);expected=bytearray(seed)
        if qual:
            for p in range(1200,1216):truth[p*B:(p+1)*B]=bytes([0x39])*B;at=pages[p]*B;expected[at:at+B]=bytes([0x39])*B
        if not fault:truth[1400*B:1401*B]=bytes([0x4c])*B;at=pages[1400]*B;expected[at:at+B]=bytes([0x4c])*B
        raw=im.read_bytes();assert raw==expected and sm.native_records(raw,f['ids'])==records
        for name,val in [('stream.bin',truth),('lab-reserved.bin',r),('$Bitmap',bitmap),('$LogFile',base_log)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
        native_rd=rg.typed.native_init(w,k,native,[bytes(truth),r]);ro=rg.base.runvm(k,im,native_rd,readonly=True);assert 'WARNING:' not in ro and 'BUG:' not in ro and im.read_bytes()==raw
        if not fault:
            vr=w/'verify.gz';vr.write_bytes(rg.typed.newc(entries+[('verify',0o100400,b'1',0,0)]));vl=rg.base.runvm(k,im,vr)
            assert 'PARALLEL_REOPEN=PASS'in vl and im.read_bytes()==raw
            gg=orig.fields(vl,'STANDARD_PARALLEL_READ');assert gg['leases']==gg['released']==gg['submits']==gg['completed']==gg['inflight']==gg['active']==0,gg
        row=dict(density=density,mode=mode,qualified=qual,reader_sector=sector,result=res,gate=g,summary=ss,session=sv,single=one,direct=direct,only_intended_data=True,native_readonly=True,reopen=not fault,module_sha256=sha(ko),seed_sha256=sha(seed))
        print('PARALLEL_MIXED_ROW '+json.dumps(row),flush=True);im.unlink()
print('PARALLEL_MIXED_PASS',flush=True)
