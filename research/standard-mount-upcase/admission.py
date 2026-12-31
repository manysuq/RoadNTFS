#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual synthetic UpCase exact plan, native independent bytes, failure closure."""
import argparse,fcntl,hashlib,importlib.util,json,os,subprocess,sys,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
sp=importlib.util.spec_from_file_location('std_fault_original',H.parent/'standard-session-fast'/'fault_fast.py');orig=importlib.util.module_from_spec(sp);sp.loader.exec_module(orig)
sm,rg,nt,B=orig.sm,orig.rg,orig.nt,orig.B
sys.path.insert(0,str(H.parent/'standard-large-folio-chunks'))
from chunk_native_console import attach as attach_native_console
attach_native_console(rg.base)
a=argparse.ArgumentParser(description=__doc__);a.add_argument('--module',type=Path,required=True);a.add_argument('--density',choices=['sparse','dense'],nargs='+',default=['sparse','dense'])
modes=['base','wave','shadow','fragmented-base','fragmented-shadow','poison-base','poison-wave','uninit','eio-base-first','eio-base-last','eio-wave-first','eio-wave-last','bad-shadow','bad-opt']
a.add_argument('--mode',choices=modes+['fallback','shadow-poison'],nargs='+',default=modes);a.add_argument('--joined',action='store_true');a=a.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink();k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
sha=lambda b:hashlib.sha256(b).hexdigest()
def read_fault(im,rd,sector,w):
 assert im.is_file()and not im.is_symlink()and im.stat().st_nlink==1 and im.stat().st_size==128<<20
 cfg=w/'fault.conf';cfg.write_text(f'[inject-error]\nevent = "read_aio"\niotype = "read"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{sector}"\n')
 extra=[]
 for env,option in [('RK_SWAP_BIOS','-bios'),('RK_SWAP_QEMU_L','-L')]:
  if env in os.environ:extra += [option,os.environ[env]]
 cmd=['qemu-system-x86_64','-machine','pc,accel=tcg','-cpu','max','-smp','2','-m','512','-nodefaults','-display','none','-serial','stdio','-monitor','none','-nic','none','-no-reboot',*extra,'-kernel',k/'vmlinuz','-initrd',rd,'-append','console=ttyS0 rdinit=/init panic=3 loglevel=7','-drive',f'if=none,id=rd0,file=blkdebug:{cfg}:{im},format=raw,cache=none','-device','virtio-blk-pci,drive=rd0,logical_block_size=512,physical_block_size=4096']
 with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:fcntl.flock(lk,fcntl.LOCK_EX);p=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240)
 log=p.stdout.decode(errors='replace');print(log[-10000:],flush=True);assert p.returncode==0 and 'SWAP_GUEST=PASS'in log and '=FAIL'not in log and 'I/O error'in log
 return log
def fragmented(expected,at,rec,p,n,mp,runs,up):
 # Reverse the two physical 16-page halves and update only record 10's
 # mapping pairs+USA. Exact physical coverage and bitmap remain identical;
 # independent native ntfscat must recover the same logical table.
 assert len(runs)==1 and runs[0][0]==0 and runs[0][2]==32
 l=runs[0][1];new=[(0,l+16,16),(16,l,16)];enc=bytearray();last=0
 for _,phys,length in new:
  ln=nt.minimal(length,False);dl=nt.minimal(phys-last,True);enc+=bytes([len(ln)|(len(dl)<<4)])+ln+dl;last=phys
 enc+=b'\0';assert len(enc)<=n-mp;tmp=bytearray(rec);tmp[p+mp:p+n]=enc+bytes(n-mp-len(enc));post=nt.rec_encode(tmp,512);assert nt.data(nt.rec_decode(post,512))[3]==new
 expected[at:at+1024]=post;expected[l*B:(l+16)*B]=up[16*B:];expected[(l+16)*B:(l+32)*B]=up[:16*B]
 return new
def raw_stream(raw,mft_runs,number):
 # Independent native FILE/USA/mapping pair oracle, including initialized
 # tail. Needed when ntfsprogs itself refuses a deliberately malformed
 # UpCase table and cannot perform pathname-based ntfscat at all.
 at=nt.mapstart(mft_runs,number*1024,1024,B);rec=nt.rec_decode(raw[at:at+1024],512);assert nt.get(rec,44,'I')==number
 p,_,_,runs=nt.data(rec);size=nt.get(rec,p+48,'Q');init=nt.get(rec,p+56,'Q');assert 0<=init<=size;logical=0;chunks=[]
 for vcn,l,n in runs:
  assert vcn==logical and n>0 and l>0 and (l+n)*B<=len(raw);chunks.append(raw[l*B:(l+n)*B]);logical+=n
 complete=b''.join(chunks);assert size<=len(complete);return complete[:init]+bytes(size-init)
def native_table(im,truth,malformed):
 p=subprocess.run(['ntfscat',str(im),'/$UpCase'],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 if p.returncode==0:assert p.stdout==truth;return dict(read=True)
 assert malformed,(p.returncode,p.stderr)
 return dict(read=False,returncode=p.returncode,error=p.stderr.decode(errors='replace')[-600:])
with tempfile.TemporaryDirectory(prefix='rntfs-mount-upcase-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1';subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',str(H/'admission_guest.c'),'-o',str(exe)],check=True)
 for density in a.density:
  d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0);seed=f['image'].read_bytes();assert len(seed)==128<<20
  records=sm.native_records(seed,f['ids']);mft_at=nt.get(seed,48,'Q')*B;mr=nt.rec_decode(seed[mft_at:mft_at+1024],512);_,_,_,mft_runs=nt.data(mr)
  at=nt.mapstart(mft_runs,10*1024,1024,B);rec=nt.rec_decode(seed[at:at+1024],512);assert nt.get(rec,44,'I')==10
  p,n,mp,runs=nt.data(rec);assert all(nt.get(rec,p+x,'Q')==32*B for x in (40,48,56));pages={vcn+j:l+j for vcn,l,k in runs for j in range(k)};assert len(pages)==len(set(pages.values()))==32
  up=b''.join(seed[pages[i]*B:(pages[i]+1)*B]for i in range(32));assert up==nt.cli('ntfscat',str(f['image']),'/$UpCase')
  bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap');assert all((bitmap[l//8]>>(l%8))&1 for l in pages.values());assert all(not set(pages.values())&{l+j for _,l,n in rr for j in range(n)}for rr in (mft_runs,records[0][0],records[1][0]))
  entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
  for mode in a.mode:
   w=d/mode;w.mkdir();im=w/'disk.img';expected=bytearray(seed);truth=bytearray(up);sector=None;runmap=runs;flags=[]
   wave=mode not in ('base','fragmented-base','poison-base','eio-base-first','eio-base-last','bad-shadow');shadow=mode in ('shadow','fragmented-shadow','bad-shadow','shadow-poison');rc=0
   if wave:flags.append('wave')
   if shadow:flags.append('shadow')
   if a.joined:flags.append('joined')
   if mode=='bad-opt':flags.append('no-fast')
   if mode in ('bad-opt','bad-shadow'):rc=-22;flags.append('expected-einval')
   if mode.startswith('poison-'):
    off=ord('a')*2;physical=pages[off//B]*B+off%B;assert truth[off:off+2]!=b'\0\0';truth[off:off+2]=expected[physical:physical+2]=b'\0\0';rc=-5;flags.append('expected-eio')
   if mode=='uninit':
    import struct
    tmp=bytearray(rec);struct.pack_into('<Q',tmp,p+56,31*B);expected[at:at+1024]=nt.rec_encode(tmp,512);truth[31*B:]=bytes(B);rc=-5;flags.append('expected-eio')
   if mode.startswith('fragmented-'):runmap=fragmented(expected,at,rec,p,n,mp,runs,up)
   if mode.startswith('eio-'):sector=pages[0 if mode.endswith('first')else 31]*B//512;rc=-5;flags.append('expected-eio')
   if mode=='shadow-poison':rc=-117;flags.append('expected-euclean')
   im.write_bytes(expected);malformed=mode.startswith('poison-')or mode=='uninit';assert raw_stream(expected,mft_runs,10)==truth;native_before=native_table(im,truth,malformed)
   rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries+[(q,0o100400,b'1',0,0)for q in flags]))
   if sector is not None:log=read_fault(im,rd,sector,w)
   else:
    with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
   assert 'WARNING:' not in log and 'BUG:' not in log
   res=orig.fields(log,'UPCASE_ADMISSION');assert res==dict(rc=-int(bool(rc)),errno=-rc,expected=-rc),res
   row=dict(density=density,mode=mode,joined=a.joined,admission=res,module_sha256=sha(ko),seed_sha256=sha(seed),fixture_sha256=sha(expected),upcase_sha256=sha(truth),runs=runmap,fault_sector=sector)
   if wave and mode!='bad-opt':
    c=orig.fields(log,'MOUNT_UPCASE_WAVE');row['wave']=c
    if mode=='fallback':assert c==dict(rc=0,selected=0,fallback=1,planned=0,refs=0,requested=0,waited=0,copied=0,shadow_bytes=0),c
    elif mode=='uninit':assert c==dict(rc=0,selected=0,fallback=1,planned=0,refs=0,requested=0,waited=0,copied=0,shadow_bytes=0),c
    elif mode.startswith('eio-'):assert c==dict(rc=-5,selected=-5,fallback=0,planned=32,refs=32,requested=32,waited=32,copied=0,shadow_bytes=0),c
    else:assert c==dict(rc=-117 if mode=='shadow-poison'else 0,selected=1,fallback=0,planned=32,refs=32,requested=32,waited=32,copied=32,shadow_bytes=31*B if mode=='shadow-poison'else 32*B if shadow else 0),c
   else:assert 'MOUNT_UPCASE_WAVE 'not in log
   if rc==0:
    sv=orig.fields(log,'STANDARD_FAST_SUMMARY');assert sv['acknowledgements']==sv['maps']==sv['full_census']==sv['pending']==0;row['session']=sv
    row['validation']=orig.fields(log,'STANDARD_VALIDATION');row['cold_capture']=orig.fields(log,'COLD_MFT_CAPTURE')
    if a.joined:assert orig.fields(log,'STANDARD_MOUNT_PARALLEL')['rc']==0
    native_rd=rg.typed.native_init(w,k,native,[v,r]);ro=rg.base.runvm(k,im,native_rd,readonly=True);assert 'WARNING:'not in ro and 'BUG:'not in ro;row['native_readonly']=True
   else:assert 'STANDARD_MOUNT native_initial=1'not in log and 'STANDARD_FAST_SUMMARY 'not in log
   assert im.read_bytes()==expected and sm.native_records(expected,f['ids'])==records
   assert raw_stream(expected,mft_runs,10)==truth and raw_stream(expected,mft_runs,6)==bitmap
   for ino,val in zip(f['ids'][:2],(v,r)):assert raw_stream(expected,mft_runs,ino)==val
   native_after=native_table(im,truth,malformed);assert native_before==native_after;row['native_table']=native_after
   if not malformed:
    assert nt.cli('ntfscat',str(im),'/$Bitmap')==bitmap
    for name,val in [('stream.bin',v),('lab-reserved.bin',r)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
   row['whole_fixture_unchanged']=True;print('UPCASE_ADMISSION_ROW '+json.dumps(row),flush=True);im.unlink()
print('UPCASE_ADMISSION_PASS',flush=True)
