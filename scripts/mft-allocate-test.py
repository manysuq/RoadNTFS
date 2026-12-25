#!/usr/bin/env python3
"""Kind53 adjacent MFT cluster allocation: independent raw oracle, native
stock mounts, every real write-cut ordinal and repeated recovery. Private
regular fixture images only; generic kind36 fixture helpers are reused."""
import argparse,importlib.util,pathlib,struct,tempfile
spec=importlib.util.spec_from_file_location('mi',pathlib.Path(__file__).with_name('mft-init-test.py'));mi=importlib.util.module_from_spec(spec);spec.loader.exec_module(mi)
vm,sf,at,rt,jt,ct=mi.vm,mi.sf,mi.at,mi.rt,mi.jt,mi.ct
B,RS,JLEN=mi.B,mi.RS,mi.JLEN

def oracle(seed):
 with seed.open('rb') as f:
  h=sf.header(f);c,blocks,count,rs,runs,mirror,*_=h;assert c==B and rs==RS and count%4==0 and sum(r[2] for r in runs)==count*RS;data=sf.attr(sf.record(f,h,0),0x80);assert at.u64(data,40)==at.u64(data,48)==at.u64(data,56)==count*RS
  first=runs[0][1];spare=runs[-1][1]+runs[-1][2];lcn=spare//B;bitmap=sf.attr(sf.record(f,h,6),0x80);br=sf.runlist(bitmap,B);byte=lcn//8;bitmap_block=sf.physical(br,byte&~4095,B);inner=byte%4096;mask=1<<(lcn%8);plan=[first,spare,mirror,bitmap_block];old=[sf.read_at(f,p,B) for p in plan];assert not old[3][inner]&mask;assert len(set(plan))==4
 assert old[0]==old[2];rec=rt.decoded(old[0],0,RS);seq=at.u16(rec,16);a=mi.attr_at(rec,0x80);off=a+at.u16(rec,a+32);total=0;last=None
 while rec[off]:
  head=rec[off];width=head&15;ow=head>>4;length=int.from_bytes(rec[off+1:off+1+width],'little');assert width and ow and length;last=(off,width,length);total+=length;off+=1+width+ow
 assert total==count//4;off,width,length=last
 # Independently modify exact mapping-pair length, highest VCN, three size
 # fields; no reliance on Rust's layout/reconstruction or journal parsing.
 rec[off+1:off+1+width]=(length+1).to_bytes(width,'little');at.p64(rec,a+24,total)
 for o in (40,48,56):at.p64(rec,a+o,(count+4)*RS)
 primary=bytearray(old[0]);primary[:RS]=rt.seal(rec);bitmap_new=bytearray(old[3]);bitmap_new[inner]|=mask;new=[bytes(primary),b''.join(mi.free_record(n) for n in range(count,count+4)),bytes(primary),bytes(bitmap_new)]
 od=bytearray(old[0]);rt.dirty(od,3*RS,RS);nd=bytearray(new[0]);rt.dirty(nd,3*RS,RS)
 return dict(old_count=count,new_count=count+4,seq=seq,lcn=lcn,inner=inner,mask=mask,plan=plan,old=old,new=new,old_dirty=bytes(od),new_dirty=bytes(nd),stats=sf.oracle(seed))

def header(img,base,exp,slot=None):
 if slot is None:slot=jt.latest(img,base)[2]
 with img.open('rb') as f:
  h=sf.read_at(f,base+slot*B,B);assert h[:8]==b'RNTFSU01' and jt.crc32c(h[:-4])==at.u32(h,B-4);assert at.u32(h,8)==3 and at.u32(h,104)==53 and at.u32(h,68)==4
  old=[sf.read_at(f,base+(2+i)*B,B) for i in range(4)];new=[sf.read_at(f,base+(6+i)*B,B) for i in range(4)];dirty=[sf.read_at(f,base+i*B,B) for i in (10,11)];entries=[struct.unpack_from('<QII',h,128+i*16) for i in range(4)]
 for (p,c,nc),o,n in zip(entries,old,new):assert jt.crc32c(o)==c and jt.crc32c(n)==nc
 assert at.u64(h,72)==0 and at.u32(h,124)==0 and at.u64(h,108)==jt.crc32c(dirty[0]) and at.u64(h,116)==jt.crc32c(dirty[1]);assert at.u32(h,12) in (1,2)
 got=dict(old_count=at.u64(h,88),seq=at.u16(h,80),plan=[x[0] for x in entries],old=old,new=new,old_dirty=dirty[0],new_dirty=dirty[1]);assert at.u64(h,96)==4
 for k,v in got.items():assert exp[k]==v,k
 return at.u32(h,12)
def verify(img,base,seed,e,new):
 assert jt.latest(img,base)[1]==0;assert jt.normalized(img,base)==mi.normalized_expected(seed,base,e,new),'exact normalized image'
 stats=sf.oracle(img);want=e['stats'].copy()
 if new:want['free']-=1;want['avail']-=1;want['files']+=4;want['ffree']+=4
 assert stats==want,(stats,want);assert vm.run('ntfscat',img,'/hello.txt',capture_output=True).stdout==vm.PAYLOAD['hello.txt']
 print('KIND53_RAW',e['old_count'],'->',stats['files'],'free MFT',stats['ffree'],'free clusters',stats['free'])
def seed(root):
 p,base=mi.seed(root);p,_=mi.grow(root,'grow1',p,base);p,_=mi.grow(root,'grow2',p,base);e=oracle(p)
 with p.open('r+b') as f:sf.write_at(f,e['plan'][1],bytes((i*73+17)%251 for i in range(B)))
 return p,base,oracle(p)
def grow(root,tag,p,base,e):
 q=mi.clone(root,tag,p);mi.guest('allocate-grow',q);gen,state,slot=jt.latest(q,base);assert state==0 and header(q,base,e,1-slot)==2;verify(q,base,p,e,True);before=vm.sha(q);vm.run("ntfsfix","-n",q);assert vm.sha(q)==before;return q

def sweep(root,p,base,e):
 pending={}
 for n in range(1,65):
  q=mi.clone(root,f'forward-{n}',p);cfg=ct.ordinal_conf(q.parent/'fault.conf',n);cut,_=mi.guest('allocate-fail',q,cfg,True);_,state,slot=jt.latest(q,base)
  if not cut:assert state==0;verify(q,base,p,e,True);print('KIND53_FORWARD_WRITES',n-1);q.unlink();break
  if state:
   assert header(q,base,e,slot)==state
   if state not in pending:pending[state]=mi.clone(root,f'pending-{state}',q)
   want=state==2
  else:
   raw=jt.normalized(q,base);want=raw==mi.normalized_expected(p,base,e,True);assert want or raw==mi.normalized_expected(p,base,e,False)
  r=mi.clone(root,f'forward-recover-{n}',q);mi.guest('recover',r);verify(r,base,p,e,want);q.unlink();r.unlink()
 else:raise AssertionError('forward cut bound')
 assert set(pending)=={1,2};return pending

def patch(q,e,*parts):
 with q.open('r+b') as f:
  for pos,val in zip(e['plan'],parts):assert len(val)==B;sf.write_at(f,pos,val)
def repeat(root,p,base,e,pending):
 old,new=e['old'],e['new'];od,nd=e['old_dirty'],e['new_dirty'];tear=mi.partial_sector
 cases={
  'bitmap':(od,old[1],old[2],tear(new[3],old[3])),
  'spare':(od,tear(new[1],old[1]),old[2],new[3]),
  'mirror':(od,new[1],tear(new[2],old[2]),new[3]),
  'primary':(tear(nd,od),new[1],new[2],new[3]),
  'committed-primary':(nd,new[1],new[2],new[3]),
 }
 for tag,parts in cases.items():
  want=tag=='committed-primary';q=mi.clone(root,'tear-'+tag,pending[2 if want else 1]);patch(q,e,*parts)
  if want:mi.corrupt_primary(q,e)
  r=mi.clone(root,'repair-'+tag,q);mi.guest('recover',r);verify(r,base,p,e,want);r.unlink()
  for n in range(1,24):
   r=mi.clone(root,f'tear-{tag}-interrupt-{n}',q);cfg=ct.ordinal_conf(r.parent/'fault.conf',n);cut,_=mi.guest('recovery-fail',r,cfg,True)
   if not cut:verify(r,base,p,e,want);r.unlink();print('KIND53_RECOVERY_WRITES',tag,n-1);break
   _,state,_=jt.latest(r,base);assert state==0 or state==(2 if want else 1)
   t=mi.clone(root,f'tear-{tag}-retry-{n}',r);mi.guest('recover',t);verify(t,base,p,e,want);r.unlink();t.unlink()
  else:raise AssertionError('recovery cut bound')
 print('KIND53_TEAR_REPEAT_PASS')

def refuse(root,tag,p,mut=None,mode='allocate-refuse'):
 q=mi.clone(root,'refuse-'+tag,p)
 if mut:mut(q)
 before=vm.sha(q);mi.guest(mode,q);assert vm.sha(q)==before,tag;q.unlink();print('KIND53_REFUSED_UNCHANGED',tag)
def set_bit(q,e):
 with q.open('r+b') as f:
  n=e['plan'][3]+e['inner'];b=sf.read_at(f,n,1)[0];sf.write_at(f,n,bytes([b|e['mask']]))
def forge_bitmap(q,base):
 _,_,slot=jt.latest(q,base)
 with q.open('r+b') as f:
  loc=base+9*B;new=bytearray(sf.read_at(f,loc,B));new[-2]^=1;sf.write_at(f,loc,new);pos=base+slot*B;hdr=bytearray(sf.read_at(f,pos,B));at.p32(hdr,128+3*16+12,jt.crc32c(new));at.p32(hdr,B-4,jt.crc32c(hdr[:-4]));sf.write_at(f,pos,hdr)
def forge_target(q,base):
 _,_,slot=jt.latest(q,base)
 with q.open('r+b') as f:
  pos=base+slot*B;hdr=bytearray(sf.read_at(f,pos,B));at.p64(hdr,128+3*16,at.u64(hdr,128+3*16)+B);at.p32(hdr,B-4,jt.crc32c(hdr[:-4]));sf.write_at(f,pos,hdr)
def forge_dirty(q,base):
 _,_,slot=jt.latest(q,base)
 with q.open('r+b') as f:
  loc=base+10*B;page=bytearray(sf.read_at(f,loc,B));page[100]^=1;sf.write_at(f,loc,page);pos=base+slot*B;hdr=bytearray(sf.read_at(f,pos,B));at.p64(hdr,108,jt.crc32c(page));at.p32(hdr,B-4,jt.crc32c(hdr[:-4]));sf.write_at(f,pos,hdr)

def rust_new_slot():
 with tempfile.TemporaryDirectory(prefix='mft-init-rust-seed-53-',dir=vm.TMP) as path:
  d=pathlib.Path(path);p=vm.clone(vm.IMAGES/'good.img',d/'volume.img');helper=d/'native-dir';vm.run('cc','-Wall','-Wextra','-O2',vm.ROOT/'scripts/fixtures-src/mft-init-dir.c','-lntfs-3g','-o',helper);vm.run(helper,p)
  z=d/'zeros';vm.exclusive(z,data=bytes(JLEN));vm.run('ntfscp','-f',p,z,'/'+jt.JNAME)
  for i in range(3):vm.run('ntfscp','-f',p,vm.IMAGES/'hello.txt',f'/prefix-{i}.txt')
  assert mi.oracle(p)['new_count']==76;mi.guest('initialize',p);base=jt.mapping(p,jt.JNAME)[0][1];p,_=mi.grow(d,'fill-existing',p,base)
  e=oracle(p);before=vm.sha(p);q=mi.clone(d,'new-slot',p);_,t=mi.guest('allocate-rust-alloc',q);assert vm.sha(p)==before and sf.oracle(q)['files']==e['new_count'];assert 'MFT_INIT_RUST_ALLOC ino=' in t;print('KIND53_RUST_NEW_SLOT_PASS')
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--smoke-only',action='store_true');args=ap.parse_args()
 assert vm.os.geteuid()!=0;vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple();vm.run('make','-j2');before=vm.sha(vm.IMAGES/'good.img')
 with tempfile.TemporaryDirectory(prefix='mft53-suite-',dir=vm.TMP) as path:
  root=pathlib.Path(path);p,base,e=seed(root);original=vm.sha(p);q=grow(root,'new',p,base,e);native=mi.clone(root,'stock-new-slot',q);mi.guest('allocate-native-alloc',native);native.unlink();next_e=oracle(q);assert next_e['old_count']==80;grow(root,'again',q,base,next_e)
  refuse(root,'allocated-lcn',p,lambda t:set_bit(t,e));refuse(root,'free-but-referenced-lcn',p,lambda t:mi.corrupt_alias_at(t,e['plan'][1]));refuse(root,'new-mft-bit-occupied',p,lambda t:mi.corrupt_seed_bitmap(t,e['new_count']));refuse(root,'short-mft-bitmap',q,mi.corrupt_short_bitmap)
  refuse(root,'wrong-mirror',p,lambda t:mi.corrupt_mirror_clean(t,e));refuse(root,'primary-torn-without-pending',p,lambda t:mi.corrupt_primary(t,e),mode='fallback-refuse')
  if not args.smoke_only:
   pending=sweep(root,p,base,e);repeat(root,p,base,e,pending)
   for tag,mut in [('forged-bitmap-valid-crc',lambda t:forge_bitmap(t,base)),('forged-bitmap-target',lambda t:forge_target(t,base)),('forged-dirty-valid-crc',lambda t:forge_dirty(t,base)),('recovery-free-but-owned-lcn',lambda t:mi.corrupt_alias_at(t,e['plan'][1]))]:refuse(root,tag,pending[1],mut,'fallback-refuse')
   refuse(root,'prepared-unrelated-bitmap-damage',pending[1],lambda t:patch(t,e,e['old_dirty'],e['old'][1],e['old'][2],e['old'][3][:-1]+bytes([e['old'][3][-1]^1])),'fallback-refuse')
   refuse(root,'committed-bitmap-damaged',pending[2],lambda t:patch(t,e,e['new_dirty'],e['new'][1],e['new'][2],e['old'][3]),'fallback-refuse')
  assert vm.sha(p)==original
 rust_new_slot();assert vm.sha(vm.IMAGES/'good.img')==before;print('MFT_ALLOCATE_SUITE=PASS: all original fixtures unchanged')
if __name__=='__main__':main()
