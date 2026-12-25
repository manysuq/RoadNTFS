#!/usr/bin/env python3
"""Local kind58: larger ordinary nonresident last-link deletion in allocated I30.
Only disposable synthetic regular-file QEMU images; native raw and stock remount oracle.
"""
import argparse, importlib.util, os, pathlib, shutil, struct, tempfile
import run as vm

def load(name):
 p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
legacy=load('index-nr-unlink-test');retry=load('batch-phase-test');a=legacy.a;jt,rt,ct=legacy.jt,legacy.rt,legacy.ct;mapped=legacy.mapped;B=legacy.B
old_oracle=legacy.oracle
old_original=legacy.original

def guard():
 if shutil.disk_usage(vm.TMP).free<4*1024**3:raise RuntimeError('Disk guard: less than 4 GiB free')

def guest(mode,img,n,cfg=None,cut=False):
 guard();d=img.parent;kind=f'index-nr-{mode}-{n}';arc=vm.initramfs(kind,d);log=d/f'{mode}-{n}.log'
 vm.qemu(arc,[img],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
 assert ('JOURNAL_POWER_CUT_READY' if cut else 'INDEX_NR_GUEST=PASS') in log.read_text();vm.persist(log,kind)

def original(n):
 return old_original(n) if n in (1,2) else bytes((i*17+n*23)%251+1 for i in range(n*B-(37 if n==8 else 0)))
legacy.original=original;legacy.guest=guest
legacy.oracle=lambda seed,failed,base,hdr,n,slot=None:old_oracle(seed,failed,base,hdr,n,expected_kind=58,slot=slot)

def native_source(root,wide=False):
 guard();d=root/'native';d.mkdir();seed=d/'volume.img';vm.format_image(seed,(256 if wide else 64)*1024**2)
 log=d/'prep.log';vm.qemu(vm.initramfs('index-nr-large-prep',d),[seed],log,writable=True);assert 'INDEX_NR_PREP=PASS' in log.read_text()
 # Every initial native file has its own exact live allocation and data.
 v=a.RawVolume(seed)
 for n in (3,8,11,12):
  par,vcn,leaf,entry=legacy.find_leaf(v,n);num=rt.inode(seed,legacy.target(n));disks,sz,runs=mapped.mapping_info(v,num,n);assert sz==len(original(n))
  assert vm.run('ntfscat',seed,'/'+legacy.target(n),capture_output=True).stdout==original(n)
  assert {0xd0,0xe0}.issubset({t for _,t,_,_ in a.attrs(v.record(num))})
  print('Native indexed source',n,legacy.target(n),'MFT',num,'leaf',vcn,'LCNs',disks,'POSIX EA present')
 vm.run('ntfsfix','-n',seed);return seed

def relocate_last(seed,n,cross):
 v=a.RawVolume(seed);num=rt.inode(seed,legacy.target(n));ds,size,_=mapped.mapping_info(v,num,n);last=ds[-1];block=v.bit_location(ds[0])//B
 # Pick a genuinely free independent physical cluster with the desired
 # bitmap placement, at least 20 LCNs from the current extent suffix.
 candidate=next(i for i in range(16,v.total-1) if abs(i-last)>20 and not v.bit(i) and ((v.bit_location(i)//B!=block)==cross));v.assert_free(candidate)
 at=v.bit_location(last);bt=v.bit_location(candidate);assert last!=candidate
 a.write_patch(seed,candidate*B,v.raw[last*B:(last+1)*B]);a.write_patch(seed,at,bytes([v.raw[at]&~(1<<(last%8))]));
 # If bits share same byte preserve the already-cleared old bit.
 oldbyte=seed.read_bytes()[bt];a.write_patch(seed,bt,bytes([oldbyte|(1<<(candidate%8))]))
 rec=v.record(num);off,attr=a.get_attr(rec,0x80);a.replace_raw_runlist(seed,v.location(num),rec,off,attr,a.encode_runs(legacy.un.many.canonical(ds[:-1]+[candidate])))
 w=a.RawVolume(seed);actual,sz,runs=mapped.mapping_info(w,num,n);assert actual==ds[:-1]+[candidate] and sz==size and len(runs)>=2
 assert (w.bit_location(actual[0])//B!=w.bit_location(actual[-1])//B)==cross
 assert vm.run('ntfscat',seed,'/'+legacy.target(n),capture_output=True).stdout==original(n);vm.run('ntfsfix','-n',seed)
 print('Valid raw relocated fragmented source',n,actual,'cross bitmap',cross)

def initialized(root,seed):
 runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1];before=vm.sha(seed)
 _,clean=jt.new_guest_dir(root,'clean',seed);guest('init',clean,3);assert vm.sha(seed)==before and jt.latest(clean,jbase)[1]==0;return clean,jbase

def success(root,seed,n,jbase):
 _,img=jt.new_guest_dir(root,'success-'+str(n),seed);guest('success',img,n);legacy.success(seed,img,n,other=1)
 # Exact inactive alternate COMMITTED header and independently computed full
 # on-disk mutation, no parent FILE or index sibling changes allowed.
 gen,state,slot=jt.latest(img,jbase);assert state==0;prior=1-slot;hdr=ct.header(img,jbase,slot=prior);assert hdr[0]==2 and hdr[1]==58
 raw=img.read_bytes();assert struct.unpack_from('<Q',raw,jbase+prior*B+16)[0]+1==gen
 plan=legacy.oracle(seed,img,jbase,hdr,n,slot=prior);expected=jt.normalized(seed,jbase)
 for i in range(1,len(plan)):expected[plan[i]:plan[i]+B]=hdr[-1][i]
 assert jt.normalized(img,jbase)==expected
 print('INDEX_NR_LARGE_SUCCESS_EXACT=PASS',n,'entire non-journal image matches committed pictures')

def more_pending_cases(root,seed,n,jbase):
 src=root/f'indexed-unlink{n}-commit/volume.img';assert src.is_file();hdr=ct.header(src,jbase);assert hdr[0]==1;plan=legacy.oracle(seed,src,jbase,hdr,n);old,new=hdr[-2:]
 _,torn=jt.new_guest_dir(root,'mixed-all-mutable',src)
 for i in range(5):a.write_patch(torn,plan[i],b''.join((new[i] if sec%2 else old[i])[sec*512:(sec+1)*512] for sec in range(8)))
 guest('recover-old',torn,n);assert jt.normalized(torn,jbase)==jt.normalized(seed,jbase) and jt.latest(torn,jbase)[1]==0
 print('INDEX_NR_LARGE_MIXED_RECOVERY=PASS',n)
 # Correctly checksummed new LAST witness must still be rejected. Check an
 # actual changed live last witness and physical alias as well.
 dirty=root/f'indexed-unlink{n}-target-0/volume.img';legacy.corrupt(root,dirty,jbase,n,n+4)
 _,bad=jt.new_guest_dir(root,'changed-live-last-witness',src);at=plan[-1]+123;raw=bad.read_bytes();a.write_patch(bad,at,bytes([raw[at]^0x40]));before=vm.sha(bad);guest('recovery-refuse',bad,n);assert vm.sha(bad)==before
 print('Changed live last witness refused SHA-identically.')
 bad=legacy.alias(root,'pending-owner-alias-last',src,seed,plan[-1]//B);before=vm.sha(bad);guest('recovery-refuse',bad,n);assert vm.sha(bad)==before;print('Pending last physical owner alias refused SHA-identically.')
 _,bad=jt.new_guest_dir(root,'forged-legacy-kind',dirty);raw=bad.read_bytes();_,state,slot=jt.latest(bad,jbase);assert state==1;h=bytearray(raw[jbase+slot*B:jbase+(slot+1)*B]);struct.pack_into('<I',h,104,43);struct.pack_into('<I',h,B-4,jt.crc32c(h[:-4]));a.write_patch(bad,jbase+slot*B,h);before=vm.sha(bad);guest('recovery-refuse',bad,n);assert vm.sha(bad)==before
 print('CRC-valid claimed legacy indexed kind43 with excessive count refused SHA-identically.')

def boundaries(root,seed):
 # Valid but too large for the 16-block old/new bounded transaction.
 _,bad=jt.new_guest_dir(root,'valid-cap12',seed);before=vm.sha(bad);guest('refuse-cap',bad,12);assert vm.sha(bad)==before;print('Valid indexed 12-cluster source refused EOPNOTSUPP; full image SHA unchanged.')
 # Native FILE 018 is an existing internal separator, not ordinary leaf.
 v=a.RawVolume(seed);par=rt.inode(seed,legacy.DIR);rec=v.record(par);_,rootval=a.get_attr(rec,0x90,'$I30');sz,off=struct.unpack_from('<IH',rootval,16)
 _,_,_,internal,entries=legacy.ic.node_entries(rootval[off:off+sz],16);assert internal and any(e[4]=='entry-018' for e in entries)
 assert vm.run('ntfscat',seed,'/wideindex/entry-018',capture_output=True).stdout==original(3)
 _,bad=jt.new_guest_dir(root,'valid-separator',seed);before=vm.sha(bad);guest('refuse-separator',bad,3);assert vm.sha(bad)==before;print('Valid 3-cluster internal separator refused EOPNOTSUPP; full image SHA unchanged.')

def wide(root):
 root.mkdir();source=native_source(root,True);relocate_last(source,11,True);seed,_=initialized(root,source)
 _,img=jt.new_guest_dir(root,'valid-wide-refusal',seed);before=vm.sha(img);guest('refuse-wide',img,11);assert vm.sha(img)==before
 print('Valid allocated-index fragmented multi-bitmap deletion refused EOPNOTSUPP; full image SHA unchanged.')

def main():
 p=argparse.ArgumentParser();p.add_argument('--smoke-only',action='store_true');p.add_argument('--skip-wide',action='store_true');p.add_argument('--keep',action='store_true');o=p.parse_args()
 if os.geteuid()==0:raise RuntimeError('Never host root')
 os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');guard();vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
 root=pathlib.Path(tempfile.mkdtemp(prefix='index-nr-large-',dir=vm.TMP));passed=False
 try:
  source=native_source(root);relocate_last(source,11,False);seed,jbase=initialized(root,source);before=vm.sha(seed)
  for n in (3,8,11):success(root,seed,n,jbase)
  boundaries(root,seed);print('INDEX_NR_LARGE_SMOKE=PASS native 3/8/11, fragmentation, open EBUSY, cap and separator refusal')
  if not o.smoke_only:
   for n in (3,8,11):
    phase=root/f'faults-{n}';phase.mkdir();legacy.faults(phase,seed,n,jbase,n>3)
    if n>3:more_pending_cases(phase,seed,n,jbase)
    if not o.keep:shutil.rmtree(phase)
   if not o.skip_wide:
    w=root/'wide';wide(w)
    if not o.keep:shutil.rmtree(w)
  assert vm.sha(seed)==before;passed=True;print('INDEX_NR_LARGE_SUITE=PASS',flush=True)
 finally:
  if passed and not o.keep:shutil.rmtree(root)
  else:print('Preserved disposable fixture',root,flush=True)
if __name__=='__main__':main()
