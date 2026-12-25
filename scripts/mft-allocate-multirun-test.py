#!/usr/bin/env python3
"""Independent native MFT multi-run fixture builder and kind53 tests.
Relocate exactly two tail clusters (ordinary DATA mapping pairs, no list),
update their volume bitmap ownership, preserve all MFT logical record bytes.
All writes are to generated ordinary image files only."""
import argparse,importlib.util,pathlib,tempfile
spec=importlib.util.spec_from_file_location('ma',pathlib.Path(__file__).with_name('mft-allocate-test.py'));ma=importlib.util.module_from_spec(spec);spec.loader.exec_module(ma)
mi,vm,sf,at,jt=ma.mi,ma.vm,ma.sf,ma.at,ma.jt
B,RS=ma.B,ma.RS

def mapping_record(raw,first,mirror_offset,runs,clusters):
 rec=at.decoded(raw,first*B,RS);attrs=list(at.attrs(rec));a=next(x for x in attrs if at.u32(x,0)==0x80);off=at.u16(a,32);pairs=at.native_pairs(runs,0,clusters-1)
 b=bytearray(a[:off])+pairs;b+=bytes((-len(b))%8);at.p32(b,4,len(b));attrs[attrs.index(a)]=b;out=at.install(rec,attrs);raw[first*B:first*B+RS]=out;raw[mirror_offset:mirror_offset+RS]=out

def bitops(raw,br):
 def loc(lcn):return sf.physical(br,lcn//8,1)
 def bit(lcn):return bool(raw[loc(lcn)]&(1<<(lcn%8)))
 def setbit(lcn,value):
  p=loc(lcn);m=1<<(lcn%8);assert bit(lcn)!=value;raw[p]=(raw[p]|m) if value else (raw[p]&~m)
 return bit,setbit

def fragment(seed,out,mode):
 raw=bytearray(vm.regular(seed).read_bytes())
 with seed.open('rb') as f:
  h=sf.header(f);c,blocks,count,rs,runs,mir,*_=h;assert c==B and rs==RS and len(runs)==1 and count==76;first=runs[0][1]//B;n=runs[0][2]//B;br=sf.runlist(sf.attr(sf.record(f,h,6),0x80),B)
 bit,setbit=bitops(raw,br)
 if mode=='two':
  target=next(k for k in range(1200,blocks-4) if all(not bit(k+i) for i in range(4)));newruns=[(0,first,n-2),(n-2,target,2)];targets=[target,target+1]
 elif mode=='negative':
  high=next(k for k in range(2500,blocks-3) if not bit(k));low=next(k for k in range(100,high-2) if all(not bit(k+i) for i in range(3)));newruns=[(0,first,n-2),(n-2,high,1),(n-1,low,1)];targets=[high,low]
 else:
  assert mode=='occupied-adjacent';high=next(k for k in range(2500,blocks-3) if not bit(k) and not bit(k-1));newruns=[(0,first,n-2),(n-2,high,1),(n-1,high-1,1)];targets=[high,high-1]
 for i,t in enumerate(targets):
  old=first+n-2+i;raw[t*B:(t+1)*B]=raw[old*B:(old+1)*B];setbit(t,True);setbit(old,False)
 mapping_record(raw,first,mir,newruns,n);vm.exclusive(out,data=raw)
 assert sf.oracle(out)==sf.oracle(seed);before=vm.sha(out);vm.run('ntfsfix','-n',out);assert vm.sha(out)==before;assert vm.run('ntfscat',out,'/hello.txt',capture_output=True).stdout==vm.PAYLOAD['hello.txt']
 # Stock ntfs3 and ordinary Rust custom-journal mount both independently
 # read the actual relocated MFT before any experimental allocation.
 mi.guest('recover',out);assert vm.sha(out)==before;print('MFT_MULTIRUN_STOCK_SEED',mode,newruns)
 return newruns

def altered_prefix(q):
 raw=bytearray(vm.regular(q).read_bytes())
 with q.open('rb') as f:
  h=sf.header(f);c,blocks,count,rs,runs,mir,*_=h;assert count==76 and len(runs)==3;first=runs[0][1]//B;allruns=[(v//B,l//B,n//B) for v,l,n in runs];br=sf.runlist(sf.attr(sf.record(f,h,6),0x80),B)
 bit,setbit=bitops(raw,br);v,old,n=allruns[1];assert n==1;target=next(k for k in range(old+1,blocks-1) if not bit(k));raw[target*B:(target+1)*B]=raw[old*B:(old+1)*B];allruns[1]=(v,target,n)
 mapping_record(raw,first,mir,allruns,count//4)
 # Deliberately leave the journal-target bitmap byte-exact. The current
 # candidate now references a different (free) physical prefix cluster;
 # recovery must detect the mismatching logged mapping, not rely on an
 # unrelated live bitmap difference. All edits are private fixture only.
 with q.open('r+b') as f:sf.write_at(f,0,raw)

def compatibility(root,legacy):
 assert not legacy.is_symlink();legacy=legacy.resolve();assert legacy.parent==vm.TMP.resolve() and legacy.name=='compat53'
 seed=vm.regular(legacy/'seed/volume.img');base=jt.mapping(seed,jt.JNAME)[0][1];e=ma.oracle(seed)
 for role,want in [('pending-prepared',False),('pending-committed',True)]:
  source=vm.regular(legacy/role/'volume.img');before=vm.sha(source);assert ma.header(source,base,e)==(2 if want else 1);p=mi.clone(root,'legacy-'+role,source);mi.guest('recover',p);ma.verify(p,base,seed,e,want);assert vm.sha(source)==before;print('MFT53_LEGACY_LOG_COMPAT',role)

def rust_new_slot_multirun():
 # The native journal anchor itself lies in the moved tail extent. Its
 # logical record identity and ordinary file allocation must survive both
 # fragmented bootstrap and the new final-pair extension.
 with tempfile.TemporaryDirectory(prefix='mft-init-rust-seed-multi-',dir=vm.TMP) as path:
  d=pathlib.Path(path);p=vm.clone(vm.IMAGES/'good.img',d/'volume.img');helper=d/'native-dir';vm.run('cc','-Wall','-Wextra','-O2',vm.ROOT/'scripts/fixtures-src/mft-init-dir.c','-lntfs-3g','-o',helper);vm.run(helper,p)
  z=d/'zeros';vm.exclusive(z,data=bytes(ma.JLEN));vm.run('ntfscp','-f',p,z,'/'+jt.JNAME)
  for i in range(3):vm.run('ntfscp','-f',p,vm.IMAGES/'hello.txt',f'/prefix-{i}.txt')
  assert mi.oracle(p)['new_count']==76;mi.guest('initialize',p);base=jt.mapping(p,jt.JNAME)[0][1];p,_=mi.grow(d,'fill-existing',p,base)
  q=d/'fragmented';q.mkdir();q=q/'volume.img';fragment(p,q,'negative');e=ma.oracle(q);before=vm.sha(q);r=mi.clone(d,'new-slot',q);_,t=mi.guest('allocate-rust-alloc',r);assert vm.sha(q)==before and sf.oracle(r)['files']==e['new_count'];assert 'MFT_INIT_RUST_ALLOC ino=' in t;print('MFT_MULTIRUN_RUST_NEW_SLOT_PASS')

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--smoke-only',action='store_true');ap.add_argument('--legacy-dir',type=pathlib.Path);args=ap.parse_args()
 assert vm.os.geteuid()!=0;vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple();vm.run('make','-j2');before=vm.sha(vm.IMAGES/'good.img')
 with tempfile.TemporaryDirectory(prefix='mft53-multirun-',dir=vm.TMP) as path:
  root=pathlib.Path(path);p,base,_=ma.seed(root);original=vm.sha(p)
  for mode in ('two','negative'):
   d=root/mode;d.mkdir();q=d/'volume.img';fragment(p,q,mode);e=ma.oracle(q);baseline=vm.sha(q);grown=ma.grow(root,mode+'-grown',q,base,e);next_e=ma.oracle(grown);ma.grow(root,mode+'-again',grown,base,next_e)
   ma.refuse(root,mode+'-occupied-candidate',q,lambda t:ma.set_bit(t,e));ma.refuse(root,mode+'-false-free-reference',q,lambda t:mi.corrupt_alias_at(t,e['plan'][1]));assert vm.sha(q)==baseline
   if mode=='negative' and not args.smoke_only:
    pending=ma.sweep(root,q,base,e);ma.repeat(root,q,base,e,pending)
    ma.refuse(root,'alter-earlier-run-prefix',pending[1],altered_prefix,'fallback-refuse')
  d=root/'occupied';d.mkdir();occupied=d/'volume.img';fragment(p,occupied,'occupied-adjacent');ma.refuse(root,'occupied-by-earlier-MFT-run',occupied)
  if args.legacy_dir:compatibility(root,args.legacy_dir)
  assert vm.sha(p)==original
 rust_new_slot_multirun();assert vm.sha(vm.IMAGES/'good.img')==before;print('MFT_MULTIRUN_SUITE=PASS: all original fixtures unchanged')
if __name__=='__main__':main()
