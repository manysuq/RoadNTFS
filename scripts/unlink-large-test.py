#!/usr/bin/env python3
"""Local kind57, 4..11 closed plain mapped last-link unlink.
Actual guest VFS/native checks, exact raw old/new proof and failure cuts.
"""
import argparse, importlib.util, os, pathlib, shutil, struct, tempfile
import run as vm

def load(name):
 p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
legacy=load('unlink-many-test');promo=load('promote-test');bulk=promo.bulk;a=bulk.a;jt,rt,ct=a.jt,a.rt,a.ct;mapped=bulk.mapped;many=bulk.many;B=a.B;TARGET=a.TARGET
retry=load('batch-phase-test') # install only proven preboot panic retry

def guard():
 if shutil.disk_usage(vm.TMP).free<4*1024**3:raise RuntimeError('Less than 4 GiB free; stop heavy guest tests')

def guest(mode,img,n,pattern,cfg=None,cut=False):
 guard();d=img.parent;kind=f'unlink-large-{mode}-{n}-{pattern}';arc=vm.initramfs(kind,d);log=d/f'{mode}-{n}-{pattern}.log'
 vm.qemu(arc,[img],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
 assert ('JOURNAL_POWER_CUT_READY' if cut else 'UNLINK_MANY_GUEST=PASS') in log.read_text();vm.persist(log,kind)

def original(n,pattern):
 if pattern==0:b,sz=promo.expected(0,n,'pwrite');return b[:sz]
 if pattern==1:b,sz=bulk.expected(2,n,'pwrite');return b[:sz]
 return bytes((i*17+9)%251+1 for i in range(n*B))

def configure(pattern):
 # Reuse the independent legacy raw oracle, with actual kind field checked
 # as 57 (not rewritten), and identical old/new native bit/witness proof.
 legacy.original=lambda n:original(n,pattern)
 legacy.guest=lambda mode,img,n,cfg=None,cut=False:guest(mode,img,n,pattern,cfg,cut)

def success_exact(seed,img,n,pattern,jbase,reuse=False):
 configure(pattern);legacy.result(seed,img,n,reuse)
 old=a.RawVolume(seed);new=a.RawVolume(img);victim=rt.inode(seed,TARGET);assert old.n==new.n
 def used(v,i):return bool(v.raw[a.stream_location(v.mftbits,i//8)]&(1<<(i%8)))
 changed=[i for i in range(old.n) if used(old,i)!=used(new,i)];expected_bits=[victim]
 if reuse:expected_bits.append(rt.inode(img,'sandbox/reused.txt'))
 assert changed==sorted(expected_bits)
 if not reuse:
  # The inactive alternate header is still the exact prior COMMITTED
  # transaction; CLEAN remains latest. Independently reconstruct every
  # non-journal volume byte, including all inactive attributes/witnesses.
  gen,state,slot=jt.latest(img,jbase);assert state==0;prior=1-slot
  hdr=ct.header(img,jbase,slot=prior);assert hdr[0]==2 and hdr[1]==57
  raw=img.read_bytes();assert struct.unpack_from('<Q',raw,jbase+prior*B+16)[0]+1==gen
  assert struct.unpack_from('<QQI',raw,jbase+prior*B+108)==(0,0,0)
  plan=legacy.oracle(seed,img,jbase,hdr,n,expected_kind=57);expected=jt.normalized(seed,jbase)
  for i in range(1,len(plan)):expected[plan[i]:plan[i]+B]=hdr[-1][i]
  assert jt.normalized(img,jbase)==expected
  print('LARGE_UNLINK_SUCCESS_EXACT=PASS',n,pattern,'entire volume outside journal matches committed pictures')
def faults(root,seed,n,pattern,jbase,full):
 configure(pattern);count=n+5;bl=jt.normalized(seed,jbase);order=list(range(5));commit=2*count+7;prefix=f'large-unlink-{n}-{pattern}'
 if full:
  d,img=jt.new_guest_dir(root,prefix+'-prep-fail',seed);guest('fail',img,n,pattern,ct.ordinal_conf(d/'fault.conf',2*count+1),cut=True)
  assert jt.latest(img,jbase)[1]==0 and jt.normalized(img,jbase)==bl
  _,ok=jt.new_guest_dir(root,prefix+'-prep-recover',img);guest('recover-old',ok,n,pattern);assert jt.normalized(ok,jbase)==bl
  print('LARGE_UNLINK_PREP_FAIL=PASS',n,pattern)
 cases=[('target-'+str(i),2*count+2+i,1,i,False) for i in order] if full else []
 cases += [('commit',commit,1,5,False),('dirty-clear',commit+1,2,5,True)]
 if full:cases += [('clean-header',commit+2,2,5,True)]
 for label,ordinal,state,applied,committed in cases:
  d,img=jt.new_guest_dir(root,prefix+'-'+label,seed);guest('fail',img,n,pattern,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
  hdr=ct.header(img,jbase);assert hdr[0]==state;plan=legacy.oracle(seed,img,jbase,hdr,n,expected_kind=57);old,new=hdr[-2:]
  pending=bl.copy()
  for i in order[:applied]:pending[plan[i]:plan[i]+B]=new[i]
  if label=='clean-header':pending[plan[0]:plan[0]+B]=old[0]
  assert jt.normalized(img,jbase)==pending,(prefix,label,'actual ordered write prefix')
  expected=bl.copy()
  if committed:
   for i in order[1:]:expected[plan[i]:plan[i]+B]=new[i]
  src=img
  if full and label=='target-0':dirty_failure=img
  if full and label=='commit':
   commit_failure=img;commit_plan=plan
   d,interrupted=jt.new_guest_dir(root,prefix+'-rollback-target',img);guest('recovery-fail',interrupted,n,pattern,rt.config(d/'fault.conf',plan[2]//512),cut=True);assert jt.latest(interrupted,jbase)[1]==1
   for i in (4,3):pending[plan[i]:plan[i]+B]=old[i]
   assert jt.normalized(interrupted,jbase)==pending;src=interrupted
   _,torn=jt.new_guest_dir(root,prefix+'-mixed-sector',img)
   for i in order:a.write_patch(torn,plan[i],b''.join((new[i] if sec%2 else old[i])[sec*512:(sec+1)*512] for sec in range(8)))
   guest('recover-old',torn,n,pattern);assert jt.normalized(torn,jbase)==bl and jt.latest(torn,jbase)[1]==0
   print('LARGE_UNLINK_MIXED_RECOVERY=PASS',n,pattern)
  _,ok=jt.new_guest_dir(root,prefix+'-'+label+'-recover',src);guest('recover-new' if committed else 'recover-old',ok,n,pattern)
  assert jt.latest(ok,jbase)[1]==0 and jt.normalized(ok,jbase)==expected
  print('LARGE_UNLINK_FAULT=PASS',n,pattern,label,'exact finalization' if committed else 'exact rollback')
 if full:
  for i in sorted({3,4,5,n+4}):legacy.dishonest(root,dirty_failure,jbase,n,i)
  _,bad=jt.new_guest_dir(root,'changed-live-last-witness',commit_failure);at=commit_plan[-1]+123;raw=bad.read_bytes();a.write_patch(bad,at,bytes([raw[at]^0x40]));before=vm.sha(bad);guest('recovery-refuse',bad,n,pattern);assert vm.sha(bad)==before
  print('Changed live last witness refused SHA-identically.')
  _,bad=jt.new_guest_dir(root,'forged-legacy-kind',dirty_failure);raw=bad.read_bytes();_,state,slot=jt.latest(bad,jbase);assert state==1;h=bytearray(raw[jbase+slot*B:jbase+(slot+1)*B]);struct.pack_into('<I',h,104,35);struct.pack_into('<I',h,B-4,jt.crc32c(h[:-4]));a.write_patch(bad,jbase+slot*B,h);before=vm.sha(bad);guest('recovery-refuse',bad,n,pattern);assert vm.sha(bad)==before
  print('CRC-valid claimed legacy kind35 with excessive count refused SHA-identically.')
  for i in sorted({3,4,5,n+4}):
   bad=legacy.alias(root,'pending-owner-alias-'+str(i),commit_failure,seed,commit_plan[i]//B);before=vm.sha(bad);guest('recovery-refuse',bad,n,pattern);assert vm.sha(bad)==before;print('Pending physical owner alias',i,'refused SHA-identically.')
  legacy.refuse(root,seed,n)
 print('LARGE_UNLINK_FAULT_SUITE=PASS',n,pattern)

def prepare_direct(root,clean,n):
 seed=promo.stale_seed(root,'direct-stale-'+str(n),clean,0,n);_,img=jt.new_guest_dir(root,'direct-seed-'+str(n),seed);promo.guest('pwrite',img,0,n);promo.success(seed,img,0,n,'pwrite');return img

def prepare_two(root,clean):
 _,one=jt.new_guest_dir(root,'one',clean);a.guest('success',one);a.native_bytes(one,clean)
 _,two=jt.new_guest_dir(root,'two',one);promo.two.guest('success',two);promo.two.success(one,two,'success');return two

def prepare_frag(root,two,n):
 # Confirm at least two actual physical runs in the source.
 seed=bulk.stale_seed(root,'frag-stale-'+str(n),two,2,n);_,img=jt.new_guest_dir(root,'frag-seed-'+str(n),seed);bulk.guest('pwrite',img,2,n);bulk.success(seed,img,2,n,'pwrite');v=a.RawVolume(img);_,_,runs=mapped.mapping_info(v,rt.inode(img,TARGET),n);assert len(runs)>=2;return img

def native_source(root,clean,n):
 _,img=jt.new_guest_dir(root,'native-source-'+str(n),clean);guest('native-prep',img,n,2);v=a.RawVolume(img);num=rt.inode(img,TARGET);disks,size,runs=mapped.mapping_info(v,num,n);assert size==len(original(n,2))
 assert vm.run('ntfscat',img,'/'+TARGET,capture_output=True).stdout==original(n,2);vm.run('ntfsfix','-n',img)
 rec=v.record(num);kinds={t for _,t,_,_ in a.attrs(rec)};print('Native large source',n,disks,'attr kinds',kinds,'EA pair',0xd0 in kinds and 0xe0 in kinds)
 return img

def malformed_native_ea(root,seed,n):
 v=a.RawVolume(seed);num=rt.inode(seed,TARGET);rec=v.record(num);off,attr=a.get_attr(rec,0xe0);size,vo=struct.unpack_from('<IH',attr,16);assert size==60
 ea=attr[vo:vo+size];where=next(i for i in range(0,60,20) if ea[i+8:i+14]==b'$LXMOD');copy=bytearray(rec);struct.pack_into('<I',copy,off+vo+where+15,0o040755)
 _,bad=jt.new_guest_dir(root,'native-bad-mode-EA',seed);a.write_patch(bad,v.location(num),rt.seal(copy));digest=vm.sha(bad);guest('refuse',bad,n,2);assert vm.sha(bad)==digest
 print('Native wrong-type POSIX EA refused SHA-identically.')

def prepare_wide(root):
 d=root/'wide-native';d.mkdir();seed=d/'volume.img';vm.format_image(seed,256*1024**2);log=d/'prep.log';vm.qemu(vm.initramfs('alloc-prep',d),[seed],log,writable=True);assert 'ALLOC_PREP=PASS' in log.read_text()
 _,clean=jt.new_guest_dir(root,'wide-clean',seed);a.guest('init',clean);two=prepare_two(root,clean);img=prepare_frag(root,two,11)
 v=a.RawVolume(img);num=rt.inode(img,TARGET);ds,sz,_=mapped.mapping_info(v,num,11);last=ds[-1];block=v.bit_location(ds[0])//B
 candidate=next(i for i in range(16,v.total-1) if not v.bit(i) and v.bit_location(i)//B!=block);v.assert_free(candidate)
 a.write_patch(img,candidate*B,v.raw[last*B:(last+1)*B]);at=v.bit_location(last);bt=v.bit_location(candidate);a.write_patch(img,at,bytes([v.raw[at]&~(1<<(last%8))]));a.write_patch(img,bt,bytes([v.raw[bt]|(1<<(candidate%8))]))
 rec=v.record(num);off,attr=a.get_attr(rec,0x80);a.replace_raw_runlist(img,v.location(num),rec,off,attr,a.encode_runs(many.canonical(ds[:-1]+[candidate])))
 w=a.RawVolume(img);m,s,_=mapped.mapping_info(w,num,11);assert m==ds[:-1]+[candidate] and s==sz and w.bit_location(m[0])//B!=w.bit_location(m[-1])//B
 assert vm.run('ntfscat',img,'/'+TARGET,capture_output=True).stdout==original(11,1);vm.run('ntfsfix','-n',img)
 _,bad=jt.new_guest_dir(root,'wide-valid-refusal',img);before=vm.sha(bad);guest('refuse-wide',bad,11,1);assert vm.sha(bad)==before
 print('Valid relocated multi-bitmap large source refused EOPNOTSUPP; full image SHA unchanged',m)

def main():
 p=argparse.ArgumentParser();p.add_argument('--smoke-only',action='store_true');p.add_argument('--skip-wide',action='store_true');p.add_argument('--keep',action='store_true');o=p.parse_args()
 if os.geteuid()==0:raise RuntimeError('Never host root')
 os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');guard();vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
 root=pathlib.Path(tempfile.mkdtemp(prefix='unlink-large-',dir=vm.TMP));passed=False
 try:
  clean,jbase=a.prepare(root);two=prepare_two(root,clean)
  seeds={(4,0):prepare_direct(root,clean,4),(5,0):prepare_direct(root,clean,5),(8,2):native_source(root,clean,8),(11,1):prepare_frag(root,two,11)}
  hashes={k:vm.sha(v) for k,v in seeds.items()}
  for (n,pattern),seed in seeds.items():
   configure(pattern);_,img=jt.new_guest_dir(root,f'success-{n}-{pattern}',seed);guest('success',img,n,pattern);success_exact(seed,img,n,pattern,jbase)
  seed=seeds[11,1];configure(1);_,img=jt.new_guest_dir(root,'reuse-11',seed);guest('reuse',img,11,1);success_exact(seed,img,11,1,jbase,True)
  cap=prepare_direct(root,clean,12);_,bad=jt.new_guest_dir(root,'valid-cap-12-refusal',cap);digest=vm.sha(bad);guest('refuse-cap',bad,12,0);assert vm.sha(bad)==digest;print('Valid 12-cluster source refused atomically (17 blocks exceed journal cap); full SHA unchanged.')
  print('LARGE_UNLINK_SMOKE=PASS closed 4/5/8 native/11 fragmented, open EBUSY, reuse, cap12')
  if not o.smoke_only:
   for (n,pattern),seed in seeds.items():
    phase=root/f'faults-{n}-{pattern}';phase.mkdir();faults(phase,seed,n,pattern,jbase,n in (8,11));
    if not o.keep:shutil.rmtree(phase)
   native=seeds[8,2];v=a.RawVolume(native);kinds={t for _,t,_,_ in a.attrs(v.record(rt.inode(native,TARGET)))}
   if 0xe0 in kinds:malformed_native_ea(root,native,8)
   if not o.skip_wide:
    wide=root/'wide';wide.mkdir();prepare_wide(wide)
    if not o.keep:shutil.rmtree(wide)
  assert all(vm.sha(seed)==hashes[k] for k,seed in seeds.items());passed=True
  print('LARGE_UNLINK_SUITE=PASS',flush=True)
 finally:
  if passed and not o.keep:shutil.rmtree(root)
  else:print('Preserved disposable fixture',root,flush=True)
if __name__=='__main__':main()
