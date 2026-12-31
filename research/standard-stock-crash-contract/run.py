#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Stock NTFS3 baseline on freshly made synthetic regular images only.
Capture actual successful block request stream, one separate abrupt QEMU
process cut after confirmed operation fsync. Validate complete trace by exact
replay, then inspect selected modeled prefix/stable/partial-sector images.
No force mount, no real device, no network/monitor/socket or host mount.
Not physical power loss and not a performance benchmark.
"""
import argparse,fcntl,hashlib,importlib.util,json,os,re,signal,subprocess,sys,time
from pathlib import Path
import tempfile
from trace import parse,regular,replay,image_for,cases,Cut,flushed_prefix,emit_new,digest,IMAGE_BYTES,B as SECTOR,TraceError
from native_audit import Volume,AuditError,Unsupported,fnv
H=Path(__file__).resolve().parent
P=H.parent/'standard-session-fast'/'fault_fast.py';sp=importlib.util.spec_from_file_location('std_fault_original',P);old=importlib.util.module_from_spec(sp);sp.loader.exec_module(old)
sm,rg,nt=old.sm,old.rg,old.nt
B=4096;FULL=1<<20
MODULE='a60e0cbc2451d776dd68ba785f37690edac80d84c9212c2a268547e8ff371c40'
MODES=('overwrite','create','rename','grow','unlink')
NAMES=('stream.bin','sentinel.bin','old.bin','fresh.bin','renamed.bin')
def ck(x,msg):
 if not x:raise RuntimeError(msg)
def capture_values():
 return {'stream.bin':bytes((37*i+19*(i>>8))&255 for i in range(FULL)),
  'sentinel.bin':bytes((11*i+7)&255 for i in range(2*B)),'old.bin':bytes((29*i+17)&255 for i in range(2*B)),
  'fresh.bin':None,'renamed.bin':None}
def pattern(base,n):return bytes((base+i*17)&255 for i in range(n))
def successor(seed,mode):
 x=dict(seed)
 if mode=='overwrite':
  t=bytearray(x['stream.bin'])
  for i,q in enumerate((0,7,100,255)):t[q*B:(q+1)*B]=pattern(0x40+i,B)
  x['stream.bin']=bytes(t)
 elif mode=='grow':x['stream.bin']+=bytes(B)+pattern(0x71,B)
 elif mode=='create':x['fresh.bin']=pattern(0x53,2*B)
 elif mode=='rename':x['renamed.bin']=x['old.bin'];x['old.bin']=None
 elif mode=='unlink':x['old.bin']=None
 else:raise ValueError(mode)
 return x
def fixture(root):
 p=root/'seed.ntfs'
 with p.open('xb')as f:f.truncate(IMAGE_BYTES);f.flush();os.fsync(f.fileno())
 regular(p,IMAGE_BYTES)
 nt.cli('mkntfs','-F','-q','-Q','-s','512','-c','4096','-L','ROAD_STOCK_CRASH',str(p))
 seed=capture_values()
 for name,val in seed.items():
  if val is None:continue
  src=root/('input-'+name);src.write_bytes(val);nt.cli('ntfscp','-q',str(p),str(src),'/'+name)
  assert nt.cli('ntfscat',str(p),'/'+name)==val
  src.unlink()
 raw=p.read_bytes();vol=Volume(raw);rep=vol.report(NAMES)
 assert not rep['issues'] and not rep['dirty'] and not rep['mirror_dirty'],rep
 assert all(vol.user(n)==seed[n]for n in NAMES)
 print('STOCK_CRASH_SEED '+json.dumps(dict(sha256=digest(raw),audit=rep)),flush=True)
 return raw,seed,vol.unowned
def init(root,exe,mods,mode,*flags):
 p=root/(mode+''.join('-'+f for f in flags)+'.gz')
 entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0)]
 p.write_bytes(rg.typed.newc(entries+mods+[(n,0o100400,b'1',0,0)for n in (mode,)+flags]));return p
def qemu_cmd(k,im,rd,trace=None,ro=False):
 regular(im,IMAGE_BYTES);regular(rd);extra=[]
 for env,option in [('RK_SWAP_BIOS','-bios'),('RK_SWAP_QEMU_L','-L')]:
  if env in os.environ:extra += [option,os.environ[env]]
 cmd=['qemu-system-x86_64','-machine','pc,accel=tcg','-cpu','max','-smp','2','-m','512','-nodefaults','-display','none','-serial','stdio','-monitor','none','-nic','none','-no-reboot',*extra,
      '-kernel',str(k/'vmlinuz'),'-initrd',str(rd),'-append','console=ttyS0 rdinit=/init panic=3 loglevel=7']
 if trace is None:
  cmd+=['-drive',f'if=none,id=rd0,file={im},format=raw,cache=none'+(',readonly=on'if ro else '')]
 else:
  assert not ro;regular(trace,64<<20);assert trace.parent==im.parent and trace!=im
  nodes=[dict(driver='file',filename=str(im),**{'node-name':'data-file','cache':{'direct':True,'no-flush':False}}),
         dict(driver='raw',file='data-file',**{'node-name':'data-raw'}),
         dict(driver='file',filename=str(trace),**{'node-name':'log-file','cache':{'direct':False,'no-flush':False}}),
         dict(driver='raw',file='log-file',**{'node-name':'log-raw'}),
         dict(driver='blklogwrites',file='data-raw',log='log-raw',**{'node-name':'rd0','log-append':False,'log-sector-size':512,'log-super-update-interval':1})]
  for node in nodes:cmd+=['-blockdev',json.dumps(node,separators=(',',':'))]
 cmd+=['-device','virtio-blk-pci,drive=rd0,logical_block_size=512,physical_block_size=4096']
 return cmd
def run(k,im,rd,out,trace=None,ro=False,cut=False):
 cmd=qemu_cmd(k,im,rd,trace,ro)
 assert not out.exists()and cut==(trace is not None and rd.name.endswith('-cut.gz'))
 with open(os.environ['POOL_TIMING_LOCK'],'a')as lk,out.open('xb')as fh:
  fcntl.flock(lk,fcntl.LOCK_EX)
  if not cut:
   q=subprocess.run(cmd,stdout=fh,stderr=subprocess.STDOUT,timeout=240)
   assert q.returncode==0,(q.returncode,out)
  else:
   # Only kill the exact Popen process owned by this invocation, only
   # after guest's fsync/close confirmation. No global process matching.
   p=subprocess.Popen(cmd,stdout=fh,stderr=subprocess.STDOUT)
   try:
    deadline=time.monotonic()+240;tail=b'';seen=False
    with out.open('rb')as f:
     while time.monotonic()<deadline and p.poll()is None:
      chunk=f.read(65536)
      if b'STOCK_CRASH_CUT_READY' in tail+chunk:seen=True;break
      tail=(tail+chunk)[-128:];time.sleep(.01)
    assert seen and p.poll()is None,('no live own guest cut marker',out)
    p.kill();assert p.wait(timeout=20)==-signal.SIGKILL
   finally:
    if p.poll()is None:p.kill();p.wait(timeout=20)
 log=out.read_text(errors='replace');print(log[-1000:],flush=True)
 assert 'STOCK_CRASH_FAILURE'not in log and 'STOCK_CRASH_GUEST=FAIL'not in log,(out,log[-1000:])
 if trace is not None:assert 'BUG:'not in log and 'WARNING:'not in log and 'I/O error'not in log,(out,log[-1000:])
 assert ('STOCK_CRASH_CUT_READY' in log if cut else 'STOCK_CRASH_GUEST=PASS' in log)
 return log
def fields(log,tag):
 lines=re.findall(r'^'+re.escape(tag)+r' ([^\r\n]+)',log,re.M);assert len(lines)==1,(tag,lines)
 return {k:int(v)for k,v in re.findall(r'(\w+)=(\d+)',lines[0])}
def capture(root,k,exe,mods,seed,mode,cut):
 w=root/(mode+('-cut'if cut else '-orderly'));w.mkdir()
 im=w/'disk.img';emit_new(im,seed)
 trace=w/'blocktrace.bin'
 with trace.open('xb')as fp:fp.truncate(64<<20);fp.flush();os.fsync(fp.fileno())
 rd=init(w,exe,mods,mode,*(['cut']if cut else []))
 log=run(k,im,rd,w/'guest.log',trace=trace,cut=cut)
 assert 'STOCK_CRASH_QUEUE fua=0 writeback=1'in log and 'STOCK_CRASH_ACK=PASS'in log
 ack=fields(log,'STOCK_CRASH_ACK_TOTAL');mount=fields(log,'STOCK_CRASH_MOUNT_IO');app=fields(log,'STOCK_CRASH_ACK_IO')
 final=ack if cut else fields(log,'STOCK_CRASH_FINAL_IO')
 raw=im.read_bytes();entries=parse(trace)
 assert replay(seed,entries)==raw,'complete measured block trace replay failed'
 nflush=sum(e.is_flush for e in entries);sectors=sum(e.n for e in entries)
 # Cross-stream mapping only when actual guest diskstats and capture's
 # completed write/flush totals agree. Extra host flushes are not silently
 # treated as guest ACKs. Guest/trace clocks are distinct.
 exact_io=(nflush==final['flush'] and sectors==final['write'])
 ix=[i+1 for i,e in enumerate(entries)if e.is_flush]
 ack_prefix=ix[ack['flush']-1]if exact_io and 0<ack['flush']<=len(ix)else None
 r=dict(mode=mode,actual_abrupt_cut=cut,queue_fua=0,writeback_cache=True,complete_replay=True,
  trace_sha256=digest(trace.read_bytes()),entries=len(entries),sectors=sectors,flushes=nflush,
  guest_mount=mount,guest_app=app,guest_ack=ack,guest_final=final,guest_trace_io_equal=exact_io,ack_flush_prefix=ack_prefix,
  raw_sha256=digest(raw),seed_sha256=digest(seed))
 print('STOCK_CRASH_CAPTURE '+json.dumps(r),flush=True);im.unlink()
 return raw,entries,r,w
def raw_report(raw,seed_values,new_values,unowned):
 try:
  vol=Volume(raw);report=vol.report(NAMES,unowned)
  vals={n:vol.user(n)for n in NAMES}
  file_class={n:'same-old-new'if vals[n]==seed_values[n]==new_values[n]else 'new'if vals[n]==new_values[n]else 'old'if vals[n]==seed_values[n]else 'other'for n in NAMES}
  return dict(parsed=True,report=report,files=file_class,exact_old=vals==seed_values,exact_new=vals==new_values,
    sentinel_ok=vals['sentinel.bin']==seed_values['sentinel.bin'])
 except Unsupported as e:return dict(parsed=False,unsupported=str(e))
 except (AuditError,UnicodeError)as e:return dict(parsed=False,invalid=str(e))
def guest_files(log):
 fs={}
 for line in log.splitlines():
  if not line.startswith('STOCK_CRASH_FILE '):continue
  f=line.split();name=f[1];assert name not in fs and name in NAMES
  fs[name]=dict(x.split('=',1)for x in f[2:])
 return fs
def guest_expect(fs,values):
 if set(fs)!=set(NAMES):return False
 for n,b in values.items():
  f=fs[n]
  if b is None:
   if f!=dict(state='absent_or_error',errno='2'):return False
  else:
   if f!=dict(state='ok',size=str(len(b)),fnv=fnv(b)):return False
 return True
def native_cli_report(im,seed_values,new_values):
 vals={};errs={}
 for n in NAMES:
  p=subprocess.run(['ntfscat',str(im),'/'+n],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
  if p.returncode==0:vals[n]=p.stdout
  else:errs[n]=p.stderr.decode(errors='replace')[-240:]
 def match(values):
  return all(vals.get(n)==b and (b is not None or n in errs)for n,b in values.items())
 # Nonzero ntfscat is not proof of ENOENT on corrupt volume. Native guest
 # ENOENT and independent MFT NAME check are required for an absence verdict.
 return dict(read_sha={n:digest(b)for n,b in vals.items()},errors=errs,may_match_old=match(seed_values),may_match_new=match(new_values))
def inspect(root,k,exe,mods,image,seed_values,new_values,unowned,must,details):
 w=root;w.mkdir();report=raw_report(image,seed_values,new_values,unowned)
 row=dict(**details,raw_sha256=digest(image),must_hold_ack=must,raw=report)
 for ro in (True,False):
  tag='ro'if ro else 'rw';im=w/(tag+'.img');emit_new(im,image);rd=init(w,exe,mods,'inspect-'+tag)
  failure=None
  try:
   log=run(k,im,rd,w/(tag+'.log'),ro=ro)
   result=fields(log,'STOCK_CRASH_INSPECT');io=fields(log,'STOCK_CRASH_INSPECT_IO')
   fs=guest_files(log);assert bool(fs)==bool(result['mounted'])
  except (AssertionError,subprocess.TimeoutExpired,subprocess.CalledProcessError)as e:
   # A damaged crash image can trigger a real stock refusal/hang/panic.
   # Retain this distinct outcome and original log, not a clean result.
   failure=str(e);log=(w/(tag+'.log')).read_text(errors='replace');result=dict(mounted=None,readonly=int(ro),errno=None);io=None;fs={}
  after=im.read_bytes()
  if ro:assert after==image and (io is None or io['write']==io['flush']==0),'physical RO inspection changed image'
  v=dict(**result,io=io,files=fs,guest_exact_old=guest_expect(fs,seed_values),guest_exact_new=guest_expect(fs,new_values),
    post_sha256=digest(after),post_raw=report if ro else raw_report(after,seed_values,new_values,unowned),
    native_cli=native_cli_report(im,seed_values,new_values),unmount_error='STOCK_CRASH_UNMOUNT_ERROR' in log,
    runtime_failure=failure,kernel_warning='WARNING:'in log,kernel_bug='BUG:'in log,kernel_io_error='I/O error'in log)
  row[tag]=v
  im.unlink()
 # Record observable result, not a normative claim that stock always
 # recovers. Refusal after dirty is not successful recovery or data loss
 # by itself. A stock RW success with repair/ACK inconsistency is notable.
 row['classification']='rw-runtime-failed'if row['rw']['mounted'] is None else 'rw-refused'if not row['rw']['mounted'] else 'rw-mounted-consistent-new'if row['rw']['guest_exact_new'] else 'rw-mounted-consistent-old'if row['rw']['guest_exact_old']else 'rw-mounted-other'
 row['ack_data_preserved_raw']=report.get('exact_new') if must else None
 row['ack_visible_ro']=row['ro']['guest_exact_new'] if must and row['ro']['mounted'] else None
 row['ack_visible_rw']=row['rw']['guest_exact_new'] if must and row['rw']['mounted'] else None
 print('STOCK_CRASH_RESULT '+json.dumps(row),flush=True);return row
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
 p.add_argument('--mode',nargs='+',choices=MODES,default=MODES);p.add_argument('--max-cases',type=int,default=24);a=p.parse_args()
 assert os.geteuid()!=0 and not a.out.exists() and 4<=a.max_cases<=40;root=a.out.resolve();root.mkdir()
 k=Path(os.environ['RK_SWAP_MODULES']);mods=[(Path(rel).name[:-4],0o100400,subprocess.check_output(['zstd','-dc',k/'kernel'/rel]),0,0)for rel in ('fs/nls/nls_utf8.ko.zst','fs/ntfs3/ntfs3.ko.zst')]
 assert digest(mods[-1][2])==MODULE
 exe=sm.cc(root,'stock-crash-guest',(H/'guest.c').read_text())
 seed,values,unowned=fixture(root);captures=[];rows=[]
 for mode in a.mode:
  new=successor(values,mode)
  full,entries,c,w=capture(root,k,exe,mods,seed,mode,False);captures.append(c)
  check=raw_report(full,values,new,unowned);assert check.get('exact_new')and check.get('sentinel_ok')and not check['report']['issues'],check
  abrupt,cut_entries,cc,cw=capture(root,k,exe,mods,seed,mode,True);captures.append(cc)
  rows.append(inspect(cw/'actual-after-ack',k,exe,mods,abrupt,values,new,unowned,True,dict(mode=mode,kind='actual-own-QEMU-kill-after-ack',prefix=len(cut_entries))))
  stable=flushed_prefix(cut_entries,len(cut_entries));stable_image=replay(seed,cut_entries,stable)
  rows.append(inspect(cw/'stable-after-ack',k,exe,mods,stable_image,values,new,unowned,True,dict(mode=mode,kind='post-ack-completed-flush-prefix',prefix=stable)))
  planned,total=cases(entries,a.max_cases);seen={};dupes=0
  for i,cut in enumerate(planned):
   image=image_for(seed,entries,cut);h=digest(image)
   if h in seen:dupes+=1;continue
   seen[h]=i
   ackprefix=c['ack_flush_prefix']
   must=bool(ackprefix is not None and (cut.prefix>=ackprefix if cut.kind in ('prefix','tear')else flushed_prefix(entries,cut.prefix)>=ackprefix))
   rows.append(inspect(w/f'case-{i:03d}',k,exe,mods,image,values,new,unowned,must,dict(mode=mode,kind=cut.kind,prefix=cut.prefix,selected=cut.selected,tear=cut.tear)))
  print('STOCK_CRASH_COVERAGE '+json.dumps(dict(mode=mode,planned=len(planned),possible_representative_cuts=total,distinct=len(seen),duplicates=dupes)),flush=True)
 result=dict(status='Actual stock completed request traces, actual guest cut after ACK, modeled persist prefixes, physical RO and separate ordinary RW reopen. Not physical power-loss exhaustive.',module_sha256=MODULE,guest_sha256=digest(exe),captures=captures,rows=rows)
 (root/'results.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
 print('STOCK_CRASH_ORACLE_PASS',flush=True)
if __name__=='__main__':main()
