#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual synthetic initial controls capture, complete raw/native and failure order."""
import argparse,fcntl,hashlib,importlib.util,json,os,subprocess,sys,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
sp=importlib.util.spec_from_file_location('std_fault_original',H.parent/'standard-session-fast'/'fault_fast.py');orig=importlib.util.module_from_spec(sp);sp.loader.exec_module(orig)
sm,rg,nt,B=orig.sm,orig.rg,orig.nt,orig.B
sys.path.insert(0,str(H.parent/'standard-large-folio-chunks'))
from chunk_native_console import attach as attach_native_console
attach_native_console(rg.base)
a=argparse.ArgumentParser(description=__doc__);a.add_argument('--module',type=Path,required=True);a.add_argument('--density',choices=['sparse','dense'],nargs='+',default=['sparse','dense'])
modes=['base','wave','shadow','combined','poison-base','poison-wave','hdc-poison','bank-poison','pad-poison','eio-base-first','eio-base-last','eio-wave-first','eio-wave-last','both-control','both-log-poison','both-log-eio','bad-shadow','bad-opt']
a.add_argument('--mode',choices=modes+['fallback','shadow-poison'],nargs='+',default=modes);a=a.parse_args();assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink();k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
sha=lambda b:hashlib.sha256(b).hexdigest();order=list(range(4,8))+list(range(4))+list(range(8,38));assert len(order)==len(set(order))==38
# Reuse the previously qualified exact synthetic fault transport, not a
# local disk or privileged block operation. Source pinned and extraction
# limited to its fault runner function (no argument parsing or fixture I/O).
prev=H.parent/'standard-mount-upcase'/'admission.py';raw=prev.read_bytes();assert sha(raw)=='3b005f20ab9f8acc99e5c572b8a9953429268fc85a19943fd8264e17970fadc9';s=raw.decode();start=s.index('def read_fault(');end=s.index('def fragmented(',start);exec(compile(s[start:end],str(prev),'exec'),globals())
with tempfile.TemporaryDirectory(prefix='rntfs-initial-control-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1';subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',str(H/'admission_guest.c'),'-o',str(exe)],check=True)
 for density in a.density:
  d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0);seed=f['image'].read_bytes();assert len(seed)==128<<20
  records=sm.native_records(seed,f['ids']);mft_at=nt.get(seed,48,'Q')*B;mr=nt.rec_decode(seed[mft_at:mft_at+1024],512);_,_,_,mft_runs=nt.data(mr)
  ctl=f['ranges'][2];at=nt.mapstart(mft_runs,f['ids'][2]*1024,1024,B);rec=nt.rec_decode(seed[at:at+1024],512);assert nt.get(rec,44,'I')==f['ids'][2];p,_,_,runs=nt.data(rec);assert runs==[(0,ctl//B,38)] and all(nt.get(rec,p+x,'Q')==38*B for x in (40,48,56));clean=seed[ctl:ctl+38*B];assert clean==nt.cli('ntfscat',str(f['image']),'/lab-control.bin')
  log_at=nt.mapstart(mft_runs,2*1024,1024,B);lr=nt.rec_decode(seed[log_at:log_at+1024],512);assert nt.get(lr,44,'I')==2;p,_,_,logruns=nt.data(lr);assert all(nt.get(lr,p+x,'Q')==512*B for x in (40,48,56));logpages={vcn+j:l+j for vcn,l,n in logruns for j in range(n)};assert len(logpages)==len(set(logpages.values()))==512
  logclean=b''.join(seed[logpages[i]*B:(logpages[i]+1)*B]for i in range(512));assert logclean==bytes([255])*512*B and logclean==nt.cli('ntfscat',str(f['image']),'/$LogFile')
  bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap');ctl_lcns=set(range(ctl//B,ctl//B+38));assert all((bitmap[l//8]>>(l%8))&1 for l in ctl_lcns);assert not ctl_lcns&set(logpages.values());assert all(not ctl_lcns&{l+j for _,l,n in rr for j in range(n)}for rr in (mft_runs,records[0][0],records[1][0]))
  entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
  for mode in a.mode:
   w=d/mode;w.mkdir();im=w/'disk.img';expected=bytearray(seed);truth=bytearray(clean);logtruth=bytearray(logclean);sector=None;faultpage=None;poisonpage=None;flags=[]
   wave=mode not in ('base','poison-base','eio-base-first','eio-base-last','bad-shadow');shadow=mode in ('shadow','combined','shadow-poison','bad-shadow');joined=mode in ('combined','both-log-poison','both-log-eio');primary_rc=0;log_rc=0
   if wave:flags.append('wave')
   if shadow:flags.append('shadow')
   if joined:flags.append('joined')
   if mode=='combined':flags.append('upcase')
   if mode=='bad-opt':flags.append('no-fast')
   if mode in ('poison-base','poison-wave','hdc-poison','bank-poison','pad-poison','both-control','both-log-eio'):
    poisonpage=4 if mode in ('hdc-poison','both-control','both-log-eio')else 37 if mode=='bank-poison'else 21 if mode=='pad-poison'else 12
    off=16*B+(256+512+4096+8192+8192+4)if mode=='pad-poison'else poisonpage*B
    truth[off]^=0x42;expected[ctl+off]=truth[off];primary_rc=-117
   if mode.startswith('eio-')or mode in ('both-control','both-log-poison'):
    faultpage=4 if mode.endswith('first')else 37;sector=(ctl+faultpage*B)//512
    if not primary_rc:primary_rc=-5
   if mode=='both-log-poison':logtruth[0]=0xfe;expected[logpages[0]*B]=0xfe;log_rc=-95
   if mode=='both-log-eio':sector=logpages[128]*B//512;log_rc=-5
   if mode=='shadow-poison':primary_rc=-117
   rc=-22 if mode in ('bad-shadow','bad-opt')else log_rc or primary_rc
   if rc:flags.append({-5:'expected-eio',-117:'expected-euclean',-22:'expected-einval',-95:'expected-eopnotsupp'}[rc])
   im.write_bytes(expected);assert nt.cli('ntfscat',str(im),'/lab-control.bin')==truth and nt.cli('ntfscat',str(im),'/$LogFile')==logtruth
   rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries+[(q,0o100400,b'1',0,0)for q in flags]))
   if sector is not None:log=read_fault(im,rd,sector,w)
   else:
    with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
   assert 'WARNING:'not in log and 'BUG:'not in log
   res=orig.fields(log,'INITIAL_CONTROL_ADMISSION');assert res==dict(rc=-int(bool(rc)),errno=-rc,expected=-rc),res
   row=dict(density=density,mode=mode,joined=joined,admission=res,module_sha256=sha(ko),seed_sha256=sha(seed),fixture_sha256=sha(expected),fault_sector=sector,faultpage=faultpage,poisonpage=poisonpage,control_sha256=sha(truth))
   if wave and mode!='bad-opt':
    c=orig.fields(log,'MOUNT_INITIAL_CONTROL');row['wave']=c
    if mode=='fallback':assert c==dict(rc=0,selected=0,fallback=1,planned=0,requested=0,waited=0,copied=0,validated=38,bad=0,shadow_bytes=0),c
    else:
     assert c['rc']==primary_rc and c['selected']==1 and c['fallback']==0 and c['planned']==c['requested']==c['waited']==38 and c['copied']+c['bad'].bit_count()==38,c
     if faultpage is not None:
      assert c['bad']&(1<<faultpage),c
      first=min(i for i,slot in enumerate(order)if c['bad']&(1<<slot))
      if mode=='both-control':assert first>=32 and c['validated']==0 and not c['bad']&(1<<4),c
      else:assert c['validated']==first,c
     else:
      assert c['bad']==0 and c['copied']==38,c
      valid=38 if not primary_rc or mode=='pad-poison'else 37 if mode in ('shadow-poison','bank-poison')else order.index(poisonpage)
      assert c['validated']==valid,c
     assert c['shadow_bytes']==(37*B if mode=='shadow-poison'else 38*B if shadow else 0),c
   else:assert 'MOUNT_INITIAL_CONTROL 'not in log
   if joined:
    mp=orig.fields(log,'STANDARD_MOUNT_PARALLEL');assert mp['queued']==mp['joined']==1 and mp['fallback']==0 and mp['rc']==rc and mp['log_rc']==log_rc and mp['primary_rc']==primary_rc and mp['census_valid']==int(rc==0),mp;row['mount_parallel']=mp
   if mode=='combined':
    up=orig.fields(log,'MOUNT_UPCASE_WAVE');assert up==dict(rc=0,selected=1,fallback=0,planned=32,refs=32,requested=32,waited=32,copied=32,shadow_bytes=0),up;row['upcase']=up
   if rc==0:
    sv=orig.fields(log,'STANDARD_FAST_SUMMARY');assert sv['acknowledgements']==sv['maps']==sv['full_census']==sv['pending']==0;row['session']=sv
    row['validation']=orig.fields(log,'STANDARD_VALIDATION');row['cold_capture']=orig.fields(log,'COLD_MFT_CAPTURE')
    native_rd=rg.typed.native_init(w,k,native,[v,r]);ro=rg.base.runvm(k,im,native_rd,readonly=True);assert 'WARNING:'not in ro and 'BUG:'not in ro;row['native_readonly']=True
   else:assert 'STANDARD_MOUNT native_initial=1'not in log and 'STANDARD_FAST_SUMMARY 'not in log
   assert im.read_bytes()==expected and sm.native_records(expected,f['ids'])==records
   assert nt.cli('ntfscat',str(im),'/lab-control.bin')==truth and nt.cli('ntfscat',str(im),'/$LogFile')==logtruth and nt.cli('ntfscat',str(im),'/$Bitmap')==bitmap
   for name,val in [('stream.bin',v),('lab-reserved.bin',r)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
   row['whole_fixture_unchanged']=True;print('INITIAL_CONTROL_ADMISSION_ROW '+json.dumps(row),flush=True);im.unlink()
print('INITIAL_CONTROL_ADMISSION_PASS',flush=True)
