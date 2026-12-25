#!/usr/bin/env python3
"""Repack an actual native 180-entry I30 tree into wider valid blocks."""
import tempfile,pathlib,struct,importlib.util
import run as vm
spec=importlib.util.spec_from_file_location('hl',pathlib.Path(__file__).with_name('hardlinks-test.py'));hl=importlib.util.module_from_spec(spec);spec.loader.exec_module(hl);sf=hl.sf;at=hl.at
B=4096

def fix_indx(raw):
 r=bytearray(raw);assert r[:4]==b'INDX';usa,count=at.u16(r,4),at.u16(r,6);assert usa>=40 and count==len(r)//512+1
 for i in range(1,count):
  off=i*512-2;assert r[off:off+2]==r[usa:usa+2];r[off:off+2]=r[usa+i*2:usa+i*2+2]
 return r

def entries(f,runs,root,block):
 seen=set();result=[]
 def walk(raw,header):
  first,used,allocated=struct.unpack_from('<III',raw,header);p=header+first;end=header+used
  assert first>=16 and used<=allocated and end<=len(raw)
  while p<end:
   n,key,flags=struct.unpack_from('<HHH',raw,p+8);assert n>=16 and p+n<=end
   if flags&1:
    vcn=at.u64(raw,p+n-8);assert vcn not in seen;seen.add(vcn);walk(fix_indx(sf.read_runs(f,runs,vcn*B,block)),24)
   if flags&2:assert key==0 and p+n==end;return
   e=bytearray(raw[p:p+n-(8 if flags&1 else 0)]);at.p16(e,8,len(e));at.p16(e,12,0);result.append(e);p+=n
  raise AssertionError('missing terminal')
 walk(root,16);return result

def last(child=None):
 v=bytearray(24 if child is not None else 16);at.p16(v,8,len(v));at.p16(v,12,2|(1 if child is not None else 0));
 if child is not None:at.p64(v,16,child)
 return v

def internal(key,child):
 v=bytearray(key)+struct.pack('<Q',child);at.p16(v,8,len(v));at.p16(v,12,1);return v

def node(block,vcn,keys,children):
 r=bytearray(block);r[:4]=b'INDX';count=block//512+1;at.p16(r,4,40);at.p16(r,6,count);at.p64(r,16,vcn);first=(40+2*count+7)&~7;relative=first-24
 at.p32(r,24,relative);at.p32(r,32,block-24);r[36]=int(bool(children))
 if children:
  assert len(children)==len(keys)+1;keys=[internal(k,c) for k,c in zip(keys,children)]+[last(children[-1])]
 else:keys=[*keys,last()]
 off=first
 for k in keys:assert off+len(k)<=block;r[off:off+len(k)]=k;off+=len(k)
 at.p32(r,28,off-24);return at.seal(r)

def repack(seed,out,block,boot=True):
 vm.clone(seed,out);number=hl.inode(seed,'/wide')
 with out.open('r+b') as f:
  h=sf.header(f);r=sf.record(f,h,number);attrs=list(at.attrs(r));root=next(a for a in attrs if at.u32(a,0)==0x90);alloc=next(a for a in attrs if at.u32(a,0)==0xa0);bitmap=next(a for a in attrs if at.u32(a,0)==0xb0)
  vo=at.u16(root,20);root_bytes=bytearray(root[vo:vo+at.u32(root,16)]);runs=sf.runlist(alloc,B);assert len(runs)==1
  keys=entries(f,runs,root_bytes,B);assert len(keys)==180
  names=[bytes(e[16+66:16+66+2*e[16+64]]).decode('utf-16-le') for e in keys];assert names==[f'entry-{i:03d}-long-name.txt' for i in range(180)]
  first=(40+2*(block//512+1)+7)&~7;groups=[];separators=[];current=[];used=first+16
  for e in keys:
   if used+len(e)>block:
    assert current;separators.append(current.pop());groups.append(current);current=[];used=first+16
   current.append(e);used+=len(e)
  groups.append(current)
  clusters=block//B
  if len(groups)==1:blocks=[node(block,0,groups[0],None)]
  else:
   children=[i*clusters for i in range(1,len(groups)+1)];blocks=[node(block,0,separators,children)]
   blocks += [node(block,vcn,group,None) for vcn,group in zip(children,groups)]
  data=b''.join(blocks);old=at.u64(alloc,40);logical,disk,physical=runs[0];assert logical==0
  n=len(data)//B;old_disk=disk
  # Independently allocate contiguous replacement blocks only if larger
  # geometry exceeds the native directory's existing initialized extent.
  a=sf.attr(sf.record(f,h,6),0x80);br=sf.runlist(a,B);size=at.u64(a,56);bmp=sf.read_runs(f,br,0,size)
  if len(data)>old:
   candidate=0;free=0
   for c in range(32,h[1]):
    if bmp[c//8]&(1<<(c%8)):free=0;continue
    if not free:candidate=c
    free+=1
    if free==n:break
   assert free==n;disk=candidate*B
   for cluster in range(candidate,candidate+n):bmp[cluster//8]|=1<<(cluster%8)
  if disk!=old_disk or len(data)<old:
   for cluster in range(old_disk//B+(n if disk==old_disk else 0),old_disk//B+old//B):
    assert bmp[cluster//8]&(1<<(cluster%8));bmp[cluster//8]&=~(1<<(cluster%8))
  sf.write_at(f,sf.physical(br,0,size),bmp)
  sf.write_at(f,disk,data)
  pairs=at.runpair(disk//B,n);ro=at.u16(alloc,32);assert len(pairs)<=len(alloc)-ro;alloc[ro:]=pairs+bytes(len(alloc)-ro-len(pairs));at.p64(alloc,24,n-1)
  for off in (40,48,56):at.p64(alloc,off,len(data))
  bv=at.u16(bitmap,20);ln=at.u32(bitmap,16);bitmap[bv:bv+ln]=((1<<len(blocks))-1).to_bytes(ln,'little')
  assert len(root_bytes)==56 and at.u16(root_bytes,16+16+12)==3;at.p32(root_bytes,8,block);root_bytes[12]=clusters;at.p64(root_bytes,48,0);root[vo:vo+len(root_bytes)]=root_bytes
  sf.write_at(f,sf.physical(h[4],number*h[3],h[3]),at.install(r,attrs))
  if boot:
   for off in (0,at.u64(sf.read_at(f,0,512),40)*512):
    b=bytearray(sf.read_at(f,off,512));assert b[3:11]==b'NTFS    ';b[68]=clusters;sf.write_at(f,off,b)
 print('INDEX_REPACK block',block,'nodes',len(blocks),'entries',len(keys),'boot',boot)

def corrupt(seed,out,mode):
 vm.clone(seed,out);number=hl.inode(seed,'/wide')
 with out.open('r+b') as f:
  h=sf.header(f);r=sf.record(f,h,number);attrs=list(at.attrs(r));root=next(a for a in attrs if at.u32(a,0)==0x90);alloc=next(a for a in attrs if at.u32(a,0)==0xa0);bitmap=next(a for a in attrs if at.u32(a,0)==0xb0);vo=at.u16(root,20);block=at.u32(root,vo+8);runs=sf.runlist(alloc,B)
  if mode=='units':root[vo+12]=1
  elif mode=='size':at.p32(root,vo+8,12288)
  elif mode=='bitmap':bitmap[at.u16(bitmap,20)]&=~2 # first child of internal node
  elif mode in ('usa','cycle'):
   loc=sf.physical(runs,0,block)
   if mode=='usa':p=loc+block-2;sf.write_at(f,p,bytes([sf.read_at(f,p,1)[0]^0xff]));return
   node0=fix_indx(sf.read_at(f,loc,block));first=24+at.u32(node0,24);n=at.u16(node0,first+8);assert at.u16(node0,first+12)==1;at.p64(node0,first+n-8,0);sf.write_at(f,loc,at.seal(node0));return
  else:raise ValueError(mode)
  sf.write_at(f,sf.physical(h[4],number*h[3],h[3]),at.install(r,attrs))

def main():
 vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.complex_images();vm.run('make','-j2')
 with tempfile.TemporaryDirectory(prefix='index-geometry-',dir=vm.TMP) as path:
  d=pathlib.Path(path);paths=[]
  for block,boot in ((8192,False),(16384,False),(32768,False),(65536,False)):
   p=d/(f'index-{block}.img');repack(vm.IMAGES/'complex.img',p,block,boot);paths.append(p)
  spec=importlib.util.spec_from_file_location('dl',pathlib.Path(__file__).with_name('dirlist-test.py'));dl=importlib.util.module_from_spec(spec);spec.loader.exec_module(dl)
  listed=d/'listed-16k.img';dl.build(paths[1],listed,'good');paths.append(listed)
  boot=d/'boot16k.img';repack(vm.IMAGES/'complex.img',boot,16384,True);paths.append(boot)
  for p in paths:
   names=vm.run('ntfsls','-p','/wide',p,capture_output=True,text=True).stdout.splitlines();assert set(names)-{'.','..'}=={f'entry-{i:03d}-long-name.txt' for i in range(180)}
   for i in (0,79,179):assert vm.run('ntfscat',p,f'/wide/entry-{i:03d}-long-name.txt',capture_output=True).stdout==f'Indexed directory record {i:03d}\n'.encode()
  for mode,source in (('units',paths[0]),('size',paths[0]),('bitmap',paths[1]),('usa',paths[3]),('cycle',paths[0])):
   p=d/(mode+'.img');corrupt(source,p,mode);paths.append(p)
  host=d/'parser-tests';vm.run('/usr/bin/rustc','--test','--edition=2021','-C','overflow-checks=yes',vm.ROOT/'parser.rs','-o',host)
  env=vm.os.environ.copy();env['RNTFS_WIDE_INDEX_TEST_IMAGE']=str(paths[3]);env['RNTFS_WIDE_INDEX_LISTED_IMAGE']=str(listed);vm.run(host,'--ignored','--exact','tests::native_wide_index_retry_is_pre_emission',env=env)
  before=[vm.sha(p) for p in paths];log=d/'guest.log';vm.qemu(vm.initramfs('index-geometry',d),paths,log)
  assert 'INDEX_GEOMETRY_GUEST=PASS' in log.read_text();assert [vm.sha(p) for p in paths]==before;vm.persist(log,'index-geometry')
  rw=d/'rw';rw.mkdir();clones=[vm.clone(paths[i],rw/(str(i)+'.img')) for i in (0,5)];log=rw/'guest.log';vm.qemu(vm.initramfs('index-geometry-rw',rw),clones,log,writable=True)
  assert 'INDEX_GEOMETRY_RW_REFUSED' in log.read_text() and 'INDEX_GEOMETRY_GUEST=PASS' in log.read_text();assert [vm.sha(p) for p in clones]==[before[0],before[5]];vm.persist(log,'index-geometry-rw')
if __name__=='__main__':main()
