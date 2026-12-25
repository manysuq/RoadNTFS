#!/usr/bin/env python3
"""Native MFT spare-only kind36: raw oracle, failure ordinals, torn bootstrap,
interrupted recovery, refusal and native allocation. All private images."""
import argparse,importlib.util,pathlib,struct,tempfile
import run as vm

def load(name):
 s=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
jt=load('journal-test');rt=load('resident-test');ct=load('create-test');sf=load('statfs-test');at=sf.at
B=4096;RS=1024;JLEN=jt.JLEN

def guest(mode,disk,cfg=None,cut=False):
 d=disk.parent;arc=vm.initramfs('mft-init-'+mode,d);log=d/(mode+'.log');before=vm.sha(disk)
 def run(log):vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None,completed_marker='METADATA_FAULT_SWEEP_COMPLETE' if cut else None)
 try:run(log)
 except RuntimeError as err:
  # Observed stock Arch/TCG boot int3 in clocksource/scheduler, before
  # guest PID1 or any module load. Only retry this narrowly identified
  # pre-test boot failure, with original log saved and whole image exact.
  t=log.read_text(errors='replace')
  if (not ('Guest kernel error' in str(err) or 'Power-cut guest exited' in str(err)) or 'Oops: int3' not in t
      or not any('RIP: 0010:'+f in t for f in ('ktime_get_update_offsets_now','enqueue_task_fair'))
      or 'Not tainted' not in t or 'Modules linked in:' not in t or 'PASS: devtmpfs' in t or 'rust_ntfs: loading' in t
      or 'JOURNAL_POWER_CUT_READY' in t or vm.sha(disk)!=before):raise
  vm.persist(log,'mft-stock-boot-fault');print('Untainted stock pre-module boot int3, image unchanged; retrying exact VM once.')
  log=d/(mode+'-retry.log');run(log)
 t=log.read_text();actual='JOURNAL_POWER_CUT_READY' in t
 if not actual:assert 'MFT_INIT_GUEST=PASS' in t and (not cut or 'METADATA_FAULT_SWEEP_COMPLETE' in t)
 vm.persist(log,'mft-init-'+mode);return actual,t

def clone(root,name,p):
 d=root/name;d.mkdir();return vm.clone(p,d/'volume.img')
def attr_at(rec,typ):
 p=at.u16(rec,20)
 while at.u32(rec,p)!=0xffffffff:
  n=at.u32(rec,p+4);assert n>=24 and p+n<=at.u32(rec,24)
  if at.u32(rec,p)==typ and rec[p+9]==0:return p
  p+=n
 raise AssertionError(typ)
def free_record(number):
 r=bytearray(RS);r[:4]=b'FILE';at.p16(r,4,48);at.p16(r,6,3);at.p16(r,16,1);at.p16(r,20,56);at.p32(r,24,64);at.p32(r,28,1024);at.p32(r,44,number);at.p16(r,48,1);at.p32(r,56,0xffffffff);return rt.seal(r)

def oracle(seed):
 with seed.open('rb') as f:
  h=sf.header(f);assert h[0]==B and h[3]==RS;old_count=h[2];new_count=(old_count//4+1)*4;first=sf.physical(h[4],0,B);spare=sf.physical(h[4],old_count//4*B,B);mirror=h[5];plan=[first,spare,mirror];old=[sf.read_at(f,p,B) for p in plan]
 assert old[0]==old[2];record=rt.decoded(old[0],0,RS);seq=at.u16(record,16);a=attr_at(record,0x80);assert at.u64(record,a+48)==at.u64(record,a+56)==old_count*RS;allocated=at.u64(record,a+40);assert allocated>=new_count*RS
 at.p64(record,a+48,new_count*RS);at.p64(record,a+56,new_count*RS);primary=bytearray(old[0]);primary[:RS]=rt.seal(record)
 spare_new=bytearray(old[1]);
 for n in range(old_count,new_count):p=(n%4)*RS;spare_new[p:p+RS]=free_record(n)
 new=[bytes(primary),bytes(spare_new),bytes(primary)];old_dirty=bytearray(old[0]);rt.dirty(old_dirty,3*RS,RS);new_dirty=bytearray(new[0]);rt.dirty(new_dirty,3*RS,RS)
 return dict(old_count=old_count,new_count=new_count,allocated=allocated,seq=seq,plan=plan,old=old,new=new,old_dirty=bytes(old_dirty),new_dirty=bytes(new_dirty),stats=sf.oracle(seed))
def header36(img,base,slot=None):
 if slot is None:slot=jt.latest(img,base)[2]
 with img.open('rb') as f:
  h=sf.read_at(f,base+slot*B,B);assert h[:8]==b'RNTFSU01' and jt.crc32c(h[:-4])==at.u32(h,B-4);assert at.u32(h,8)==3 and at.u32(h,104)==36 and at.u32(h,68)==3
  old=[sf.read_at(f,base+(2+i)*B,B) for i in range(3)];new=[sf.read_at(f,base+(5+i)*B,B) for i in range(3)];dirty=[sf.read_at(f,base+i*B,B) for i in (8,9)];entries=[struct.unpack_from('<QII',h,128+i*16) for i in range(3)]
 for (p,c,nc),o,n in zip(entries,old,new):assert jt.crc32c(o)==c and jt.crc32c(n)==nc
 assert at.u64(h,72)==0 and at.u32(h,124)==0 and at.u64(h,108)==jt.crc32c(dirty[0]) and at.u64(h,116)==jt.crc32c(dirty[1]);assert at.u32(h,12) in (1,2)
 return dict(slot=slot,status=at.u32(h,12),generation=at.u64(h,16),old_count=at.u64(h,88),delta=at.u64(h,96),seq=at.u16(h,80),plan=[x[0] for x in entries],old=old,new=new,old_dirty=dirty[0],new_dirty=dirty[1])
def check_header(img,base,expected,slot=None):
 h=header36(img,base,slot);assert h['delta']==expected['new_count']-expected['old_count']
 for k in ('old_count','seq','plan','old','new','old_dirty','new_dirty'):assert h[k]==expected[k],k
 return h

def normalized_expected(seed,base,expected,new):
 raw=bytearray(seed.read_bytes());raw[base:base+JLEN]=bytes(JLEN)
 if new:
  for p,b in zip(expected['plan'],expected['new']):raw[p:p+B]=b
 return raw

def verify_final(img,base,seed,exp,new):
 assert jt.latest(img,base)[1]==0;assert jt.normalized(img,base)==normalized_expected(seed,base,exp,new),'exact image outside journal'
 stats=sf.oracle(img);want=exp['stats'].copy()
 if new:delta=exp['new_count']-exp['old_count'];want['files']+=delta;want['ffree']+=delta
 assert stats==want,(stats,want);assert vm.run('ntfscat',img,'/hello.txt',capture_output=True).stdout==vm.PAYLOAD['hello.txt']
 print('MFT_INIT_RAW_ORACLE',exp['old_count'],'->',exp['new_count'] if new else exp['old_count'],'free slots',stats['ffree'],'unchanged clusters',stats['free'])

def seed(root,partial=False,anchor_same=False):
 p=clone(root,'native-seed-'+str(partial)+'-'+str(anchor_same),vm.IMAGES/'good.img');d=p.parent;z=d/'zeros';vm.exclusive(z,data=bytes(JLEN))
 if anchor_same:vm.run('ntfscp','-f',p,vm.IMAGES/'hello.txt','/before-anchor.txt')
 vm.run('ntfscp','-f',p,z,'/'+jt.JNAME)
 if partial:vm.run('ntfscp','-f',p,vm.IMAGES/'hello.txt','/prefix-file.txt')
 mapping=jt.mapping(p,jt.JNAME);assert len(mapping)==1 and mapping[0][0]==0 and mapping[0][2]==JLEN;base=mapping[0][1]
 # Distinct synthetic stale bytes in the allocated but uninitialized tail.
 # No live FILE bytes change; undo must restore this entire old suffix, not
 # merely reset MFT count or zero the spare block.
 with p.open('r+b') as f:
  h=sf.header(f);prefix=h[2]%4*RS;loc=sf.physical(h[4],h[2]//4*B,B);sf.write_at(f,loc+prefix,bytes((i*37+19)%251 for i in range(B-prefix)))
 before=jt.normalized(p,base);guest('initialize',p);assert jt.normalized(p,base)==before;assert jt.latest(p,base)[1]==0
 return p,base

def grow(root,tag,seed,base):
 exp=oracle(seed);p=clone(root,tag,seed);guest('grow',p);gen,state,slot=jt.latest(p,base);assert state==0;h=check_header(p,base,exp,1-slot);assert h['status']==2 and h['generation']+1==gen
 verify_final(p,base,seed,exp,True);return p,exp

def patch_targets(img,exp,block0,block1,block2):
 with img.open('r+b') as f:
  for pos,val in zip(exp['plan'],[block0,block1,block2]):assert len(val)==B;sf.write_at(f,pos,val)
def partial_sector(a,b,offset=512):return a[:offset]+b[offset:]
def corrupt_primary(p,exp):
 with p.open('r+b') as f:
  pos=exp['plan'][0]+RS-2;sf.write_at(f,pos,bytes([sf.read_at(f,pos,1)[0]^0xff]))

def sweep(root,seed,base,exp):
 pending={};completed=False
 for ordinal in range(1,65):
  p=clone(root,'forward-%03d'%ordinal,seed);cfg=ct.ordinal_conf(p.parent/'fault.conf',ordinal);cut,_=guest('fail',p,cfg,True)
  _,status,slot=jt.latest(p,base)
  if not cut:
   assert status==0;verify_final(p,base,seed,exp,True);completed=True;print('KIND36_FORWARD_WRITES',ordinal-1);break
  if status in (1,2):
   h=check_header(p,base,exp,slot)
   if status not in pending:pending[status]=clone(root,'pending-%d'%status,p)
   expected=status==2
  else:
   raw=jt.normalized(p,base);expected=raw==normalized_expected(seed,base,exp,True);assert expected or raw==normalized_expected(seed,base,exp,False)
  q=clone(root,'forward-recover-%03d'%ordinal,p);guest('recover',q);verify_final(q,base,seed,exp,expected)
  p.unlink();q.unlink()
 assert completed and 1 in pending and 2 in pending,pending
 return pending

def tear_and_repeat(root,seed,base,exp,pending):
 old,new=exp['old'],exp['new'];od,nd=exp['old_dirty'],exp['new_dirty'];cases={}
 p=clone(root,'tear-spare',pending[1]);patch_targets(p,exp,od,partial_sector(new[1],old[1],512),old[2]);cases['spare']=p
 p=clone(root,'tear-mirror',pending[1]);patch_targets(p,exp,od,new[1],partial_sector(new[2],old[2],512));cases['mirror']=p
 p=clone(root,'tear-primary',pending[1]);patch_targets(p,exp,partial_sector(nd,od,512),new[1],new[2]);cases['primary']=p
 p=clone(root,'tear-committed-primary',pending[2]);patch_targets(p,exp,nd,new[1],new[2]);corrupt_primary(p,exp);cases['committed-primary']=p
 for tag,p in cases.items():
  want=tag=='committed-primary';q=clone(root,'tear-'+tag+'-recover',p);_,t=guest('recover',q);verify_final(q,base,seed,exp,want);q.unlink()
  # Independently interrupt each actual recovery write ordinal on each
  # selected torn target history. Every restart must retain a bootstrap.
  completed=False
  for n in range(1,24):
   q=clone(root,f'tear-{tag}-interrupt-{n}',p);cfg=ct.ordinal_conf(q.parent/'fault.conf',n);cut,_=guest('recovery-fail',q,cfg,True)
   if not cut:
    verify_final(q,base,seed,exp,want);q.unlink();completed=True;print('KIND36_RECOVERY_WRITES',tag,n-1);break
   _,status,_=jt.latest(q,base);assert status==0 or status==(2 if want else 1)
   final=clone(root,f'tear-{tag}-retry-{n}',q);guest('recover',final);verify_final(final,base,seed,exp,want);q.unlink();final.unlink()
  assert completed,tag
 print('KIND36_TEAR_REPEAT_PASS')

def refuse(root,tag,seed,mutate=None,mode='refuse'):
 p=clone(root,'refuse-'+tag,seed)
 if mutate:mutate(p)
 before=vm.sha(p);guest(mode,p);assert vm.sha(p)==before;print('KIND36_REFUSED_UNCHANGED',tag);p.unlink()

def corrupt_seed_bitmap(p,new_count):
 with p.open('r+b') as f:
  h=sf.header(f);a=sf.attr(sf.record(f,h,0),0xb0);runs=sf.runlist(a,h[0]);n=new_count-1;loc=sf.physical(runs,n//8,1);old=sf.read_at(f,loc,1)[0];assert not old&(1<<(n%8));sf.write_at(f,loc,bytes([old|(1<<(n%8))]))
def corrupt_mirror_bitmap(p):
 with p.open('r+b') as f:
  h=sf.header(f);n=h[5]//B;a=sf.attr(sf.record(f,h,6),0x80);loc=sf.physical(sf.runlist(a,h[0]),n//8,1);old=sf.read_at(f,loc,1)[0];assert old&(1<<(n%8));sf.write_at(f,loc,bytes([old&~(1<<(n%8))]))
def corrupt_alias_at(p,disk=None):
 number=rt.inode(vm.IMAGES/'good.img','large.bin')
 with p.open('r+b') as f:
  h=sf.header(f);r=sf.record(f,h,number);attrs=list(at.attrs(r));a=next(a for a in attrs if at.u32(a,0)==0x80);runs=sf.runlist(a,B);assert len(runs)==1
  pairs=at.runpair((h[5] if disk is None else disk)//B,runs[0][2]//B);off=at.u16(a,32);raw=bytearray(a[:off])+pairs;raw+=bytes((-len(raw))%8);at.p32(raw,4,len(raw));attrs[attrs.index(a)]=raw;sf.write_at(f,sf.physical(h[4],number*RS,RS),at.install(r,attrs))
def corrupt_mirror_owner(p):
 with p.open('r+b') as f:
  h=sf.header(f);r=sf.record(f,h,1);attrs=list(at.attrs(r));a=next(a for a in attrs if at.u32(a,0)==0x80);pairs=at.runpair(h[5]//B+1,1);off=at.u16(a,32);raw=bytearray(a[:off])+pairs;raw+=bytes((-len(raw))%8);at.p32(raw,4,len(raw));attrs[attrs.index(a)]=raw;sealed=at.install(r,attrs);sf.write_at(f,sf.physical(h[4],RS,RS),sealed);sf.write_at(f,h[5]+RS,sealed)
def corrupt_short_bitmap(p):
 with p.open('r+b') as f:
  h=sf.header(f);assert h[2]%8==0;r=sf.record(f,h,0);attrs=list(at.attrs(r));a=next(a for a in attrs if at.u32(a,0)==0xb0);size=h[2]//8;at.p64(a,48,size);at.p64(a,56,size);sealed=at.install(r,attrs);sf.write_at(f,sf.physical(h[4],0,RS),sealed);sf.write_at(f,h[5],sealed)
def corrupt_dirty_log(p,base):
 with p.open('r+b') as f:
  loc=base+9*B;sf.write_at(f,loc,bytes([sf.read_at(f,loc,1)[0]^1]))
def forged_target(p,base):
 _,_,slot=jt.latest(p,base)
 with p.open('r+b') as f:
  off=base+slot*B;h=bytearray(sf.read_at(f,off,B));at.p64(h,128+2*16,at.u64(h,128+2*16)+B);at.p32(h,B-4,jt.crc32c(h[:-4]));sf.write_at(f,off,h)
def forged_new_payload(p,base):
 _,_,slot=jt.latest(p,base)
 with p.open('r+b') as f:
  header_off=base+slot*B;h=bytearray(sf.read_at(f,header_off,B));loc=base+6*B;new=bytearray(sf.read_at(f,loc,B));new[100]^=0x5a;sf.write_at(f,loc,new)
  at.p32(h,128+16+12,jt.crc32c(new));at.p32(h,B-4,jt.crc32c(h[:-4]));sf.write_at(f,header_off,h)
def forged_dirty_payload(p,base):
 _,_,slot=jt.latest(p,base)
 with p.open('r+b') as f:
  header_off=base+slot*B;h=bytearray(sf.read_at(f,header_off,B));loc=base+8*B;page=bytearray(sf.read_at(f,loc,B));page[100]^=0x5a;sf.write_at(f,loc,page)
  at.p64(h,108,jt.crc32c(page));at.p32(h,B-4,jt.crc32c(h[:-4]));sf.write_at(f,header_off,h)
def wrong_kind_fallback(p,base,exp):
 n=rt.inode(vm.IMAGES/'good.img','large.bin');_,_,slot=jt.latest(p,base)
 with p.open('r+b') as f:
  h=sf.header(f);r=sf.record(f,h,n);a=sf.attr(r,0x80);target=sf.runlist(a,B)[0][1];payload=sf.read_at(f,target,B)
  off=base+slot*B;header=bytearray(sf.read_at(f,off,B));at.p32(header,12,1);at.p32(header,68,1);at.p64(header,72,n);at.p16(header,80,at.u16(r,16));at.p64(header,88,0);at.p64(header,96,B);at.p32(header,104,1);at.p64(header,108,0);at.p64(header,116,0);at.p32(header,124,0)
  header[128:128+32*16]=bytes(32*16);struct.pack_into('<QII',header,128,target,jt.crc32c(payload),0);at.p32(header,B-4,jt.crc32c(header[:-4]));sf.write_at(f,off,header)
 corrupt_primary(p,exp)
def corrupt_mirror_clean(p,exp):
 with p.open('r+b') as f:
  pos=exp['plan'][2]+RS-2;sf.write_at(f,pos,bytes([sf.read_at(f,pos,1)[0]^0xff]))
def corrupt_clean_primary(p,exp):corrupt_primary(p,exp)

# Recovery refusals need ordinary journal mount, not mft-init (which would
# itself be a valid request on a clean seed). Use the fallback-refuse guest
# for any malformed pending transaction; it checks both RO and explicit.
def rust_allocation():
 # Native libntfs creates an empty modern security-id directory; place the
 # journal in the next physical MFT block, then fill its final three slots.
 # Kind36 initializes the following already allocated spare block. Rust's
 # normal writer must find one of those new FILEs in the same growth mount.
 with tempfile.TemporaryDirectory(prefix='mft-init-rust-seed-',dir=vm.TMP) as path:
  d=pathlib.Path(path);p=vm.clone(vm.IMAGES/'good.img',d/'volume.img');helper=d/'native-dir';vm.run('cc','-Wall','-Wextra','-O2',vm.ROOT/'scripts/fixtures-src/mft-init-dir.c','-lntfs-3g','-o',helper);vm.run(helper,p)
  z=d/'zeros';vm.exclusive(z,data=bytes(JLEN));vm.run('ntfscp','-f',p,z,'/'+jt.JNAME)
  for i in range(3):vm.run('ntfscp','-f',p,vm.IMAGES/'hello.txt',f'/prefix-{i}.txt')
  exp=oracle(p);assert exp['old_count']==72 and exp['new_count']==76
  guest('initialize',p);before=vm.sha(p);q=clone(d,'same-mount-allocation',p);_,t=guest('rust-alloc',q);assert vm.sha(p)==before
  assert 'MFT_INIT_RUST_ALLOC ino=' in t;assert sf.oracle(q)['files']==exp['new_count'];print('KIND36_RUST_ALLOC_SAME_MOUNT_PASS')

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--smoke-only',action='store_true');args=ap.parse_args()
 assert vm.os.geteuid()!=0;vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple();vm.run('make','-j2');before=vm.sha(vm.IMAGES/'good.img')
 with tempfile.TemporaryDirectory(prefix='mft-init-suite-',dir=vm.TMP) as path:
  root=pathlib.Path(path);p,base=seed(root);grown,exp=grow(root,'growth-full',p,base);assert exp['old_count']%4==0
  q=clone(root,'stock-new-slot',grown);guest('native-alloc',q);q.unlink()
  partial,pbase=seed(root,partial=True);grown_partial,pexp=grow(root,'growth-partial',partial,pbase);assert pexp['old_count']%4!=0 and pexp['new_count']==pexp['old_count']+3
  # Prove the existing initialized prefix in the spare block is preserved.
  prefix=(pexp['old_count']%4)*RS;assert pexp['old'][1][:prefix]==pexp['new'][1][:prefix]
  full,fexp=grow(root,'growth-to-capacity',grown,base);assert fexp['new_count']*RS==fexp['allocated']
  refuse(root,'no-spare',full);refuse(root,'conflict',p,mode='conflict');refuse(root,'spare-bit',p,lambda q:corrupt_seed_bitmap(q,exp['new_count']));refuse(root,'mirror-bitmap',p,corrupt_mirror_bitmap);refuse(root,'mirror-alias',p,corrupt_alias_at);refuse(root,'mirror-owner',p,corrupt_mirror_owner);refuse(root,'short-mft-bitmap',grown,corrupt_short_bitmap)
  anchor,_=seed(root,anchor_same=True);refuse(root,'spare-shares-journal-anchor',anchor)
  refuse(root,'clean-primary-torn',p,lambda q:corrupt_clean_primary(q,exp),mode='fallback-refuse');refuse(root,'clean-mirror-torn',p,lambda q:corrupt_mirror_clean(q,exp))
  if not args.smoke_only:
   pending=sweep(root,p,base,exp);tear_and_repeat(root,p,base,exp,pending)
   refuse(root,'corrupt-dirty-log',pending[1],lambda q:corrupt_dirty_log(q,base),mode='fallback-refuse')
   refuse(root,'forged-mirror-target',pending[1],lambda q:forged_target(q,base),mode='fallback-refuse')
   refuse(root,'forged-new-payload-valid-crc',pending[1],lambda q:forged_new_payload(q,base),mode='fallback-refuse')
   refuse(root,'forged-dirty-payload-valid-crc',pending[1],lambda q:forged_dirty_payload(q,base),mode='fallback-refuse')
   refuse(root,'recovery-journal-alias',pending[1],lambda q:corrupt_alias_at(q,base),mode='fallback-refuse')
   refuse(root,'wrong-kind-mirror-fallback',pending[1],lambda q:wrong_kind_fallback(q,base,exp),mode='fallback-refuse')
 rust_allocation()
 assert vm.sha(vm.IMAGES/'good.img')==before
 print('MFT_INIT_SUITE=PASS: all original fixtures unchanged')
if __name__=='__main__':main()
