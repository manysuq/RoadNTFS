#!/usr/bin/env python3
"""Second independent WOF benchmark: adaptive encoded, varied entropy data."""
import argparse,ctypes as c,importlib.util,pathlib,shutil,tempfile,statistics
import run as vm
def load(name):
 s=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
w=load('wof-test');lx=load('wof-lzx-test');xp=load('wof-xpress-oracle-test');bench=load('wof-bench')
TOTAL=32*1024**2
def fixture(d,unit,codec,fill):
 d.mkdir();p=d/'seed.img';vm.format_image(p,64*1024**2);count=TOTAL//unit
 compressor=codec.compressor(unit,20) if unit<32768 else codec.compressor(20)
 rawbuf=c.create_string_buffer(unit);chunks=[];raw_count=0;compressed_sizes=[]
 for index in range(count):
  fill(rawbuf,unit,index);raw=rawbuf.raw;packed=codec.pack(compressor,raw)
  if len(packed)>=unit:
   packed=raw;raw_count+=1
  else:compressed_sizes.append(len(packed))
  chunks.append(packed)
 codec.lib.wimlib_free_compressor(compressor)
 packed=lx.combine(chunks)
 assert 0<raw_count<count and compressed_sizes
 w.st.put(p,d,'/wof.bin',None,bytes(4096));w.st.put(p,d,'/wof.bin','WofCompressedData',packed);q=d/'volume.img';w.make_sparse(p,q,TOTAL)
 helper=d/'wof-tag';vm.run('cc','-Wall','-Wextra','-O2',vm.ROOT/'scripts/fixtures-src/wof-tag.c','-lntfs-3g','-o',helper);vm.run(helper,q,{4096:0,8192:2,16384:3,32768:1}[unit])
 before=vm.sha(q);vm.run('ntfsfix','-n',q);assert vm.sha(q)==before;assert vm.run('ntfscat','-n','WofCompressedData',q,'/wof.bin',capture_output=True).stdout==packed
 print('WOF_VARIED_FIXTURE',unit,'logical',TOTAL,'packed',len(packed),'raw',raw_count,'compressed',len(compressed_sizes),'minmedmax',min(compressed_sizes),statistics.median(compressed_sizes),max(compressed_sizes),'sha',before)
 return q
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--wimlib',required=True,type=pathlib.Path);args=ap.parse_args();vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);assert vm.os.geteuid()!=0
 if shutil.disk_usage(vm.ROOT).free<(4<<30)+(1024<<20):raise RuntimeError('Free disk reserve below 4GiB + benchmark budget')
 vm.run('make','-j2')
 with tempfile.TemporaryDirectory(prefix='wof-fixture-bench-varied-',dir=vm.TMP) as path:
  d=pathlib.Path(path);pattern=d/'pattern.so';vm.run('cc','-Wall','-Wextra','-O2','-fPIC','-shared',vm.ROOT/'scripts/fixtures-src/wof-bench-pattern.c','-o',pattern)
  fill=c.CDLL(str(pattern)).wof_bench_fill;fill.argtypes=[c.c_void_p,c.c_size_t,c.c_size_t];fill.restype=None
  x=xp.Xpress(args.wimlib.resolve());l=lx.Wim(args.wimlib.resolve());paths=[fixture(d/str(unit),unit,x if unit<32768 else l,fill) for unit in (4096,8192,16384,32768)]
  before=[vm.sha(p) for p in paths];log=d/'wofbench-varied.log';vm.qemu(vm.initramfs('wofbench-varied',d),paths,log)
  raw=log.read_text();assert 'WOF_GUEST=PASS' in raw and before==[vm.sha(p) for p in paths];vm.persist(log,'wofbench-varied');bench.summarize(raw)
 print('WOF_VARIED_BENCH_SUITE=PASS original images unchanged')
if __name__=='__main__':main()
