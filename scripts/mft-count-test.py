#!/usr/bin/env python3
"""A genuine native ntfs3 volume with >65,536 initialized MFT slots."""
import tempfile,pathlib,importlib.util,os
import run as vm
spec=importlib.util.spec_from_file_location('hl',pathlib.Path(__file__).with_name('hardlinks-test.py'));hl=importlib.util.module_from_spec(spec);spec.loader.exec_module(hl);sf=hl.sf;at=hl.at

def prepare():
 vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple();p=vm.TMP/'native-large-mft.img'
 if p.exists():vm.regular(p)
 else:
  with tempfile.TemporaryDirectory(prefix='mft-count-prepare-',dir=vm.TMP) as path:
   d=pathlib.Path(path);fresh=d/'volume.img';vm.format_image(fresh,512*1024**2);log=d/'guest.log';vm.qemu(vm.initramfs('mft-count-prepare',d),[fresh],log,writable=True)
   assert 'MFT_COUNT_PREP=PASS' in log.read_text();os.link(fresh,p);fresh.unlink();vm.persist(log,'mft-count-prepare')
 with p.open('rb') as f:
  h=sf.header(f);assert h[2]>65536;print('NATIVE_MFT_SLOTS',h[2],'RUNS',len(h[4]));print('ORACLE',sf.oracle(p))
 number=hl.inode(p,'/bulk-069/item-999.dat');assert number>65535;print('HIGH_NATIVE_INODE',number)
 assert vm.run('ntfscat',p,'/bulk-069/item-999.dat',capture_output=True).stdout==b'Real NTFS MFT fixture group=069\n'
 return p
def corrupt_mapping(seed,out,mode):
 vm.clone(seed,out)
 with out.open('r+b') as f:
  h=sf.header(f);r=sf.record(f,h,0);attrs=list(at.attrs(r));a=next(a for a in attrs if at.u32(a,0)==0x80)
  if mode=='size':at.p64(a,56,at.u64(a,40)+h[3])
  elif mode=='overlap':
   runs=sf.runlist(a,h[0]);assert len(runs)>=2;lcn=runs[0][1]//h[0];pairs=at.native_pairs([(l//h[0],d//h[0] if i!=1 else lcn,n//h[0]) for i,(l,d,n) in enumerate(runs)],0,at.u64(a,24));off=at.u16(a,32);raw=bytearray(a[:off])+pairs;raw+=bytes((-len(raw))%8);at.p32(raw,4,len(raw));attrs[attrs.index(a)]=raw
  elif mode=='bitmap':
   a=next(a for a in attrs if at.u32(a,0)==0xb0);assert a[8];required=(h[2]+7)//8;at.p64(a,48,required-1);at.p64(a,56,required-1)
  else:raise ValueError(mode)
  sealed=at.install(r,attrs);sf.write_at(f,sf.physical(h[4],0,h[3]),sealed);sf.write_at(f,h[5],sealed)
def corrupt_high(seed,out,mode):
 vm.clone(seed,out);number=hl.inode(seed,'/bulk-069/item-999.dat')
 with out.open('r+b') as f:
  h=sf.header(f)
  if mode=='usa':
   off=sf.physical(h[4],number*h[3],h[3])+h[3]-2;sf.write_at(f,off,bytes([sf.read_at(f,off,1)[0]^0xff]));return
  parent=hl.inode(seed,'/bulk-069');r=sf.record(f,h,parent);attrs=list(at.attrs(r));root=next(a for a in attrs if at.u32(a,0)==0x90);allocation=next(a for a in attrs if at.u32(a,0)==0xa0);bitmap=next(a for a in attrs if at.u32(a,0)==0xb0)
  ro=at.u16(root,20);root_value=bytearray(root[ro:ro+at.u32(root,16)]);block=at.u32(root_value,8);runs=sf.runlist(allocation,h[0]);mask=bitmap[at.u16(bitmap,20):at.u16(bitmap,20)+at.u32(bitmap,16)] if not bitmap[8] else sf.read_runs(f,sf.runlist(bitmap,h[0]),0,at.u64(bitmap,56))
  def fix_key(node,header):
   first=header+at.u32(node,header);end=header+at.u32(node,header+4);p=first
   while p<end:
    n=at.u16(node,p+8);flags=at.u16(node,p+12);assert n>=16 and p+n<=end
    if flags&2:return False
    key=p+16;name=bytes(node[key+66:key+66+2*node[key+64]]).decode('utf-16-le')
    if name=='item-999.dat':
     ref=at.u64(node,p);assert ref&((1<<48)-1)==number;at.p64(node,p,ref^(1<<48));return True
    p+=n
   return False
  if fix_key(root_value,16):
   root[ro:ro+len(root_value)]=root_value;sf.write_at(f,sf.physical(h[4],parent*h[3],h[3]),at.install(r,attrs));return
  for i in range(at.u64(allocation,56)//block):
   if not mask[i//8]&(1<<(i%8)):continue
   loc=sf.physical(runs,i*block,block);node=bytearray(sf.read_at(f,loc,block));assert node[:4]==b'INDX';usa,c=at.u16(node,4),at.u16(node,6)
   for j in range(1,c):off=j*512-2;assert node[off:off+2]==node[usa:usa+2];node[off:off+2]=node[usa+j*2:usa+j*2+2]
   if fix_key(node,24):sf.write_at(f,loc,at.seal(node));return
  raise AssertionError('missing high key')
def main():
 p=prepare();vm.run('make','-j2');oracle=sf.oracle(p);groups=[0,64,65,66,69];expected={i:hl.inode(p,f'/bulk-{i:03d}/item-999.dat') for i in groups}
 with tempfile.TemporaryDirectory(prefix='mft-count-',dir=vm.TMP) as path:
  d=pathlib.Path(path);paths=[p]
  for mode in ('size','overlap','bitmap'):
   bad=d/(mode+'.img');corrupt_mapping(p,bad,mode);paths.append(bad)
  for mode in ('sequence','usa'):
   bad=d/(mode+'.img');corrupt_high(p,bad,mode);paths.append(bad)
  before=[vm.sha(p) for p in paths];log=d/'guest.log';vm.qemu(vm.initramfs('mft-count',d),paths,log)
  assert 'MFT_COUNT_GUEST=PASS' in log.read_text();assert [vm.sha(p) for p in paths]==before
  stats=markers=0
  for line in log.read_text().splitlines():
   if line.startswith('MFT_MARKER '):
    fields=dict(x.split('=',1) for x in line.split()[1:]);assert int(fields['ino'])==expected[int(fields['group'])];markers+=1
   elif line.startswith('MFT_STATFS '):
    fields=dict(x.split('=',1) for x in line.split()[1:]);assert int(fields['blocks'])==oracle['blocks'] and int(fields['free'])==oracle['free'];stats+=1
    if fields['fs']=='rustntfs':assert int(fields['files'])==oracle['files'] and int(fields['ffree'])==oracle['ffree']
  assert stats==2 and markers==10;print('Independent native MFT/statfs oracle exact',oracle,'markers',expected);vm.persist(log,'mft-count')
  rw=d/'rw';rw.mkdir();clone=vm.clone(p,rw/'volume.img');log=rw/'guest.log';vm.qemu(vm.initramfs('mft-count-rw',rw),[clone],log,writable=True)
  assert 'MFT_COUNT_RW_REFUSED' in log.read_text() and vm.sha(clone)==before[0];vm.persist(log,'mft-count-rw')
if __name__=='__main__':main()
