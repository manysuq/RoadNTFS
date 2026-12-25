#!/usr/bin/env python3
"""Actual >4GiB sparse WOF logical file with 64-bit table offsets.
Only a bounded 128MiB regular synthetic NTFS image; reads near the logical
4GiB boundary, never allocates a 4GiB buffer/image or reads the whole file."""
import importlib.util,pathlib,shutil,struct,tempfile
spec=importlib.util.spec_from_file_location('wt',pathlib.Path(__file__).with_name('wof-test.py'));wt=importlib.util.module_from_spec(spec);spec.loader.exec_module(wt)
vm,sf,rt,st,at=wt.vm,wt.sf,wt.rt,wt.st,wt.at
B=4096;UNIT=16384;BOUNDARY=1<<32;LOGICAL=BOUNDARY+123

def main():
 assert vm.os.geteuid()!=0;vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True)
 if shutil.disk_usage(vm.ROOT).free< (4<<30)+(512<<20):raise RuntimeError('Free disk reserve below 4GiB + fixture budget')
 vm.run('make','-j2')
 with tempfile.TemporaryDirectory(prefix='wof-fixture-large-',dir=vm.TMP) as path:
  d=pathlib.Path(path);p=d/'seed.img';vm.format_image(p,128*1024**2);count=BOUNDARY//UNIT;chunk=wt.rep(65,UNIT);tail=bytes((i*13+3)%251 for i in range(123));assert len(chunk)==263
  # Actual WOF uses 64-bit offsets for >4GiB logical files, even when
  # compressed offsets themselves are small. Offset table 2MiB, backing 69MiB.
  table=b''.join(struct.pack('<Q',(i+1)*len(chunk)) for i in range(count));packed=table+chunk*count+tail
  st.put(p,d,'/wof.bin',None,bytes(B));st.put(p,d,'/wof.bin','WofCompressedData',packed);q=d/'volume.img';wt.make_sparse(p,q,LOGICAL)
  helper=d/'wof-tag';vm.run('cc','-Wall','-Wextra','-O2',vm.ROOT/'scripts/fixtures-src/wof-tag.c','-lntfs-3g','-o',helper);vm.run(helper,q,3)
  num=rt.inode(q,'wof.bin')
  with q.open('rb') as f:
   h=sf.header(f);attrs=list(at.attrs(sf.record(f,h,num)));a=wt.data(attrs);stream=wt.named(attrs);assert at.u64(a,48)==LOGICAL and at.u64(a,56)==LOGICAL and at.u64(stream,48)==len(packed);r=sf.read_runs(f,sf.runlist(stream,h[0]),0,len(table));assert r==table
  before=vm.sha(q);vm.run('ntfsfix','-n',q);assert vm.sha(q)==before
  wt.guest('wof-large',[q]);print('WOF_64BIT_TABLE_SUITE=PASS',LOGICAL,'packed',len(packed),'table',len(table),'all bytes of original image unchanged')
if __name__=='__main__':main()
