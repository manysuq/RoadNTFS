#!/usr/bin/env python3
"""Native short-name aliases in real nonresident I30, cached/uncached, corrupt copies."""
import tempfile,pathlib,re,struct,importlib.util
import run as vm
def load(name):
 s=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
sf=load('statfs-test');at=sf.at;dl=load('dirlist-test');hl=load('hardlinks-test')
B=4096

def fix_indx(raw):
 r=bytearray(raw);assert r[:4]==b'INDX';off,count=at.u16(r,4),at.u16(r,6);mark=r[off:off+2]
 for i in range(1,count):
  end=i*512-2;assert r[end:end+2]==mark;r[end:end+2]=r[off+i*2:off+i*2+2]
 return r

def edit_index(seed,out,mode):
 vm.clone(seed,out);number=hl.inode(seed,'/wide');target=hl.inode(seed,'/wide/entry-090-long-name.txt')
 with out.open('r+b') as f:
  h=sf.header(f);r=sf.record(f,h,number);alloc=next(a for a in at.attrs(r) if at.u32(a,0)==0xa0);runs=sf.runlist(alloc,h[0]);size=at.u64(alloc,56)
  found=False
  for off in range(0,size,B):
   loc=sf.physical(runs,off,B);node=fix_indx(sf.read_at(f,loc,B));first,used,allocated=struct.unpack_from('<III',node,24);end=24+used;pos=24+first
   while pos<end:
    n=at.u16(node,pos+8);keylen=at.u16(node,pos+10);flags=at.u16(node,pos+12)
    if flags&2:break
    key=pos+16;name=bytes(node[key+66:key+66+2*node[key+64]]).decode('utf-16-le')
    if name=='E090~1.TXT':
     assert node[key+65]==2
     if mode=='bad-index-ns':node[key+65]=1
     elif mode=='bad-index-parent':at.p64(node,key,at.u64(node,key)^(1<<48))
     else:
      assert not flags and used+n<=allocated,(flags,used,allocated,n)
      entry=bytearray(node[pos:pos+n]);node[pos+n:end+n]=node[pos:end];node[pos:pos+n]=entry;at.p32(node,28,used+n)
      if mode=='fold-collision':
       node[key+65]=0;node[key+66:key+66+2*node[key+64]]='e090~1.txt'.encode('utf-16-le')
       # The additional POSIX FN is a valid same-inode hardlink on disk.
       # Both index keys individually verify; folded query must be ambiguous.
       rec=sf.record(f,h,target);attrs=list(at.attrs(rec));dos=next(a for a in attrs if at.u32(a,0)==0x30 and hl.fn(a)[0]==2)
       added=bytearray(dos);vo=at.u16(added,20);added[vo+65]=0;added[vo+66:vo+66+20]='e090~1.txt'.encode('utf-16-le')
       ident=at.u16(rec,40);at.p16(rec,40,ident+1);at.p16(added,14,ident);at.p16(rec,18,at.u16(rec,18)+1);attrs.insert(attrs.index(dos)+1,added)
       sf.write_at(f,sf.physical(h[4],target*h[3],h[3]),at.install(rec,attrs))
     sf.write_at(f,loc,at.seal(node));found=True;break
    pos+=n
   if found:break
  assert found,mode

def main():
 vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple();vm.complex_images();vm.run('make','-j2')
 with tempfile.TemporaryDirectory(prefix='dos-lookup-',dir=vm.TMP) as path:
  d=pathlib.Path(path);p=vm.clone(vm.IMAGES/'complex.img',d/'volume.img');helper=d/'dos-alias';vm.run('cc','-Wall','-Wextra','-O2',vm.ROOT/'scripts/fixtures-src/dos-alias.c','-lntfs-3g','-o',helper);vm.run(helper,vm.regular(p),'wide')
  for i in (0,90,179):assert vm.run('ntfscat',p,f'/wide/E{i:03d}~1.TXT',capture_output=True).stdout==f'Indexed directory record {i:03d}\n'.encode()
  listed=d/'listed-wide.img';dl.build(p,listed,'good');root=d/'listed-root.img';dl.build(p,root,'root')
  badns=d/'bad-index-ns.img';edit_index(p,badns,'bad-index-ns')
  badparent=d/'bad-index-parent.img';edit_index(p,badparent,'bad-index-parent')
  dup=d/'duplicate.img';edit_index(p,dup,'duplicate')
  collision=d/'fold-collision.img';edit_index(p,collision,'fold-collision')
  badfn=d/'bad-fn-namespace.img'
  def wrong(r,attrs,h,f):
   a=next(a for a in attrs if at.u32(a,0)==0x30 and hl.fn(a)[0]==2);a[at.u16(a,20)+65]=1
  hl.alter(p,badfn,'/wide/entry-090-long-name.txt',wrong)
  host=d/'parser-tests';vm.run('/usr/bin/rustc','--test','--edition=2021','-C','overflow-checks=yes',vm.ROOT/'parser.rs','-o',host)
  env=vm.os.environ.copy();env['RNTFS_DOS_TEST_IMAGE']=str(p);env['RNTFS_DOS_LISTED_IMAGE']=str(listed);vm.run(host,'--ignored','--exact','tests::native_dos_alias_cache_fixture',env=env)
  paths=[p,listed,root,badns,badparent,dup,collision,badfn];before=[vm.sha(p) for p in paths];log=d/'guest.log';vm.qemu(vm.initramfs('dos-lookup',d),paths,log)
  assert 'DOS_LOOKUP_GUEST=PASS' in log.read_text() and [vm.sha(p) for p in paths]==before;vm.persist(log,'dos-lookup')
if __name__=='__main__':main()
