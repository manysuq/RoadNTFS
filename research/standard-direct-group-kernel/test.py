#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual synthetic group qualification, independent full RAW/native map oracle.
Both separate full-each-request and explicit bounded NORMAL arms; no real disks."""
import argparse,fcntl,hashlib,importlib.util,json,os,re,subprocess,tempfile,sys
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-session-fast'/'fault_fast.py';sp=importlib.util.spec_from_file_location('std_fault_original',P);old=importlib.util.module_from_spec(sp);sp.loader.exec_module(old)
sm,rg,nt,B=old.sm,old.rg,old.nt,old.B
sys.path.insert(0,str(H.parent/'standard-large-folio-chunks'))
from chunk_native_console import attach as attach_native_console
attach_native_console(rg.base)
sha=lambda b:hashlib.sha256(b).hexdigest();F=old.fields
# Exact already-qualified ordinary blkdebug transport only, isolate function.
src=H.parent/'standard-direct-g1'/'test.py';raw=src.read_bytes();assert sha(raw)=='1fa8e256589cfd9c948cfbe47d56430d13968c7f5e8d119b2c92f91d58ae45c0';t=raw.decode()
exec(compile(t[t.index('def fault('):t.index('with tempfile.TemporaryDirectory(')],str(src),'exec'),globals())
MODES=['open-only','disabled','physical-ro','good','cap','write-fault','flush-fault','partial','openers','cache','syncfs','close','race','poison']
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);p.add_argument('--density',nargs='+',choices=['sparse','dense'],default=['sparse','dense']);p.add_argument('--arm',nargs='+',choices=['full','bounded'],default=['full','bounded']);p.add_argument('--mode',nargs='+',choices=MODES,default=MODES[:-1]);p.add_argument('--direct-reopen',action='store_true');a=p.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
# Field tuple: completed, durable req, groups started/durable, pending req,
# accepted pages, pending pages and touched, peak req/pages/touched,
# actual flush attempts, explicit/implicit ACK, bounded full count/live
# home count, live attempts/success/pages, fence maps/pages, data leases,
# parent pages, parent errors, user partial, cap rejects, fence cache
# pre/post, probe and range rejects. Exact values independent of tool logs.
def want(mode):
 if mode=='open-only': return (0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0)
 if mode=='good':return (5,5,2,2,0,36,0,0,3,34,33,2,2,0,6,8,14,14,76,4,70,5,36,0,0,0,2,2,0,0)
 if mode=='cap':return (129,129,2,2,0,129,0,0,128,128,128,2,2,0,6,256,262,262,262,4,258,129,129,0,0,1,2,2,0,0)
 if mode=='write-fault':return (3,1,2,1,2,3,2,2,2,2,2,1,1,0,4,6,10,10,10,2,2,4,4,1,0,0,1,1,0,0)
 if mode=='flush-fault':return (3,1,2,1,2,3,2,2,2,2,2,2,1,0,5,4,9,9,9,3,4,3,3,0,0,0,2,2,0,0)
 if mode=='partial':return (1,0,1,0,1,1,1,1,1,1,1,0,0,0,1,3,4,4,6,0,0,2,2,0,1,0,0,0,0,0)
 if mode=='openers':return (2,0,1,0,2,2,2,2,2,2,2,0,0,0,1,4,5,5,5,0,0,2,2,0,0,0,0,0,0,0)
 if mode=='cache':return (2,0,1,0,2,2,2,2,2,2,2,0,0,0,2,3,5,5,5,1,2,2,2,0,0,0,0,0,0,1)
 if mode=='poison':return (1,0,1,0,1,1,1,1,1,1,1,0,0,0,1,2,3,2,2,0,0,1,1,0,0,0,0,0,0,0)
 if mode in ('syncfs','close'):return (2,2,1,1,0,2,0,0,2,2,2,1,0,1,3,3,6,6,6,2,4,2,2,0,0,0,1,1,0,0)
 if mode=='race':return (4,4,1,1,0,4,0,0,4,4,4,1,1,0,3,7,10,10,10,2,8,4,4,0,0,0,1,1,0,0)
 raise ValueError(mode)
with tempfile.TemporaryDirectory(prefix='rntfs-direct-group-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1';subprocess.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror',str(H/'guest.c'),'-o',str(exe)],check=True)
 for density in a.density:
  d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0);seed=f['image'].read_bytes();assert len(seed)==128<<20
  records=sm.native_records(seed,f['ids']);runs=records[0][0];pages={vcn+j:l+j for vcn,l,n in runs for j in range(n)};assert len(pages)==len(set(pages.values()))==4096 and set(pages)==set(range(4096))
  boundaries=[r1[0]+r1[2]-1 for r1,r2 in zip(runs,runs[1:]) if r1[0]+r1[2]==r2[0] and r1[1]+r1[2]!=r2[1]];assert boundaries;partialpage=boundaries[0]
  assert abs(pages[1500]-pages[1200])>128
  mft_at=nt.get(seed,48,'Q')*B;mr=nt.rec_decode(seed[mft_at:mft_at+1024],512);mft_runs=nt.data(mr)[3];native_groups=len({nt.mapstart(mft_runs,(ino//4)*B,B,B)for ino in f['ids'][:2]});assert native_groups in (1,2)
  prior={name:nt.cli('ntfscat',str(f['image']),'/'+name)for name in ('stream.bin','lab-reserved.bin','lab-control.bin','$Bitmap','$LogFile')};assert prior['stream.bin']==v and prior['lab-reserved.bin']==r and prior['$LogFile']==bytes([255])*512*B
  entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0),('partial-offset',0o100400,(partialpage*B).to_bytes(8,'little'),0,0),('cache-offset',0o100400,(pages[1500]*B).to_bytes(8,'little'),0,0)]
  for arm in a.arm:
   flags=[('bounded',0o100400,b'1',0,0)]if arm=='bounded'else[]
   for mode in a.mode:
    w=d/f'{arm}-{mode}';w.mkdir();im=w/'disk.img'
    with im.open('xb')as fp:fp.write(seed);fp.flush();os.fsync(fp.fileno())
    rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries+flags+[(mode,0o100400,b'1',0,0)]))
    try:
     if mode in ('write-fault','flush-fault'):
      sector=pages[1500]*B//512 if mode=='write-fault'else None;log=fault(k,im,rd,sector,w)
     else:
      sector=None
      with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd,readonly=mode=='physical-ro')
    except Exception:
     raw=im.read_bytes();print('DIRECT_GROUP_EXCLUDED '+json.dumps(dict(mode=mode,arm=arm,density=density,seed_sha256=sha(seed),raw_sha256=sha(raw),whole_unchanged=raw==seed)),flush=True);raise
    assert 'WARNING:'not in log and 'BUG:'not in log
    changed={}
    if mode=='good':changed={**{q:0x9d for q in range(64,96)},1200:0x4a,1500:0x6a,1510:0x66}
    if mode=='cap':changed={**{1000+i:0x40+(i%32) for i in range(128)},2000:0x89}
    if mode=='write-fault':changed={1200:0x39,64:0x9d,80:0xb1}
    if mode=='flush-fault':changed={1200:0x39,64:0x9d,1500:0x6a}
    if mode=='partial':changed={1200:0x39,partialpage:0x7b}
    if mode in ('openers','cache','syncfs','close'):changed={1200:0x39,1500:0x6a}
    if mode=='poison':changed={1200:0x39}
    if mode=='race':changed={1600+i:0xc0+i for i in range(4)}
    expected=bytearray(seed);target=bytearray(v)
    for page,byte in changed.items():
     off=pages[page]*B;expected[off:off+B]=bytes([byte])*B;target[page*B:(page+1)*B]=bytes([byte])*B
    raw=im.read_bytes();assert raw==expected and sm.native_records(raw,f['ids'])==records,('whole raw exact failed',mode,arm)
    for name,val in prior.items():assert nt.cli('ntfscat',str(im),'/'+name)==(target if name=='stream.bin'else val),name
    row=dict(density=density,mode=mode,arm=arm,module_sha256=sha(ko),guest_sha256=sha(exe.read_bytes()),seed_sha256=sha(seed),raw_sha256=sha(raw),fault_sector=sector,changed=sorted(changed),exact_raw=True,native_records=True,control_log_bitmap_reserve_unchanged=True)
    if mode in ('disabled','physical-ro'):assert 'DIRECT_GROUP_DENIED=PASS' in log and 'STANDARD_MOUNT native_initial=1' not in log
    else:
     assert 'STANDARD_MOUNT native_initial=1 log_empty=1 metadata_immutable=1' in log
     completed,durable,started,durable_groups,pending,pages_accepted,pending_pages,pending_touched,peak_req,peak_pages,peak_touched,flush_attempts,acks,implicit,full,bounded_home,la,ls,lp,fm,fp,leases,bp,be,userpartial,cap_rej,fcp,fcpost,fprobe,frange=want(mode)
     if arm=='full':full+=bounded_home;bounded_home=0
     fail=int(mode in ('write-fault','flush-fault','partial','openers','cache','poison'))
     ss=F(log,'DIRECT_G1_SUMMARY');g=F(log,'DIRECT_GROUP');b=F(log,'DIRECT_G1_BIO');l=F(log,'DIRECT_G1_LIVE');io=F(log,'DIRECT_GROUP_IO')
     expected_ss=dict(completed=completed,bytes=pages_accepted*B,seq=completed,durable=durable,pending=int(pending>0),flush_attempts=flush_attempts,fences=acks+implicit,acks=acks,implicit=implicit,full=full,cache_pre=leases,cache_post=leases,errors=fail)
     assert ss==expected_ss,(ss,expected_ss)
     expected_g=dict(bounded=int(arm=='bounded'),started=started,serial=started,durable_serial=durable_groups,active=int(started!=durable_groups),pending_requests=pending,pending_pages=pending_pages,pending_touched=pending_touched,cap_rejects=cap_rej,peak_requests=peak_req,peak_pages=peak_pages,peak_touched=peak_touched,bounded_home=bounded_home,fence_maps=fm,fence_pages=fp,fence_cache_pre=fcp,fence_cache_post=fcpost,fence_probe_rejects=fprobe,fence_range_rejects=frange)
     assert g==expected_g,(g,expected_g)
     assert b['submitted']==b['callbacks'] and b['pages']==bp and b['errors']==be and b['post']==leases and b['user_partial']==userpartial and all(b[n]==0 for n in ('rejected','protocol','cancelled','wait_anomaly')),b
     assert (l['attempts'],l['success'],l['pages'],l['fail'],l['poison'])==(la,ls,lp,int(mode=='poison'),int(mode=='poison')) and l['reads']==la*native_groups and l['bytes']==l['reads']*B,l
     assert io['flushes']==flush_attempts,io
     if mode!='write-fault':assert io['write_sectors']==bp*B//512,io
     else:assert io['write_sectors']>=len(changed)*B//512 and io['write_sectors']<=bp*B//512,io
     if mode=='open-only':assert 'DIRECT_GROUP_NEGATIVES=PASS'in log
     if mode=='partial':assert F(log,'DIRECT_GROUP_PARTIAL')==dict(offset=partialpage*B,sectors=B//512)
     row.update(summary=ss,group=g,bio=b,live=l,io=io,independent_native_groups=native_groups)
    nrd=rg.typed.native_init(w,k,native,[bytes(target),r]);ro=rg.base.runvm(k,im,nrd,readonly=True);assert 'WARNING:'not in ro and 'BUG:'not in ro and im.read_bytes()==raw
    row['stock_native_readonly']=True
    if a.direct_reopen and mode not in ('disabled','physical-ro','open-only'):
     reopen=w/'direct-reopen.gz';reopen.write_bytes(rg.typed.newc(entries+flags+[('open-only',0o100400,b'1',0,0)]))
     with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:fcntl.flock(lk,fcntl.LOCK_EX);relog=rg.base.runvm(k,im,reopen)
     assert 'DIRECT_GROUP_NEGATIVES=PASS'in relog and 'STANDARD_MOUNT native_initial=1 log_empty=1 metadata_immutable=1'in relog
     g=F(relog,'DIRECT_GROUP');assert g.pop('bounded')==int(arm=='bounded') and all(x==0 for x in g.values())
     assert all(x==0 for x in F(relog,'DIRECT_G1_SUMMARY').values()) and all(x==0 for x in F(relog,'DIRECT_G1_BIO').values()) and all(x==0 for x in F(relog,'DIRECT_G1_LIVE').values()) and im.read_bytes()==raw
     row['fresh_direct_no_write_admission']=True
    print('DIRECT_GROUP_ROW '+json.dumps(row),flush=True);im.unlink()
print('DIRECT_GROUP_PASS',flush=True)
