#!/usr/bin/env python3
"""Matched cold/warm WOF benchmarks using only regular synthetic images."""
import argparse,importlib.util,pathlib,shutil,struct,tempfile,re,statistics
import run as vm
def load(name):
 s=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
w=load('wof-test');lx=load('wof-lzx-test')
TOTAL=32*1024**2
def fixture(d,unit,codec):
 d.mkdir();p=d/'seed.img';vm.format_image(p,64*1024**2);count=TOTAL//unit
 raw=bytes((i*37+19)%251 for i in range(unit))
 if unit<32768:
  a=w.rep(65,unit);b=w.rep(66,unit);third=w.varied(unit)[0]
 else:
  cp=codec.compressor(50);pattern=b'\xe8\x32\x00\x00\x00\xe8\xea\xff\xff\xffABC';third_raw=(pattern*((unit+len(pattern)-1)//len(pattern)))[:unit];a=codec.pack(cp,b'A'*unit);b=codec.pack(cp,b'B'*unit);third=codec.pack(cp,third_raw);codec.lib.wimlib_free_compressor(cp)
 assert all(len(v)<unit for v in (a,b,third))
 packed=lx.combine([a,raw,third,b]*(count//4));w.st.put(p,d,'/wof.bin',None,bytes(4096));w.st.put(p,d,'/wof.bin','WofCompressedData',packed);q=d/'volume.img';w.make_sparse(p,q,TOTAL)
 helper=d/'wof-tag';vm.run('cc','-Wall','-Wextra','-O2',vm.ROOT/'scripts/fixtures-src/wof-tag.c','-lntfs-3g','-o',helper);vm.run(helper,q,{4096:0,8192:2,16384:3,32768:1}[unit])
 before=vm.sha(q);vm.run('ntfsfix','-n',q);assert vm.sha(q)==before;assert vm.run('ntfscat','-n','WofCompressedData',q,'/wof.bin',capture_output=True).stdout==packed
 print('WOF_BENCH_FIXTURE',unit,TOTAL,len(packed),before);return q
def summarize(log):
 rows={}
 for d,u,r,work,ns,bytes_ in re.findall(r'WOF_BENCH driver=(\S+) unit=(\d+) round=(\d+) work=(\S+) ns=(\d+) bytes=(\d+)',log):
  rows.setdefault((int(u),work,d),[]).append(int(bytes_)*1e9/1048576/int(ns))
 for u in (4096,8192,16384,32768):
  for work in ('cold_seq','warm_seq','cold_mmap','cold_random4k'):
   n=rows[u,work,'ntfs3'];r=rows[u,work,'rustntfs'];assert len(n)==len(r)==3
   print(f'WOF_BENCH_MEDIAN unit={u:5} work={work:13} native={statistics.median(n):7.2f} rust={statistics.median(r):7.2f} ratio={statistics.median(r)/statistics.median(n):.3f} native_samples={n} rust_samples={r}')
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--wimlib',required=True,type=pathlib.Path);args=ap.parse_args();codec=lx.Wim(args.wimlib.resolve());vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);assert vm.os.geteuid()!=0
 if shutil.disk_usage(vm.ROOT).free<(4<<30)+(1024<<20):raise RuntimeError('Free disk reserve below 4GiB + benchmark budget')
 vm.run('make','-j2')
 with tempfile.TemporaryDirectory(prefix='wof-fixture-bench-',dir=vm.TMP) as path:
  d=pathlib.Path(path);paths=[fixture(d/str(unit),unit,codec) for unit in (4096,8192,16384,32768)]
  before=[vm.sha(p) for p in paths];log=d/'wofbench.log';vm.qemu(vm.initramfs('wofbench',d),paths,log)
  raw=log.read_text();assert 'WOF_GUEST=PASS' in raw and before==[vm.sha(p) for p in paths];vm.persist(log,'wofbench');summarize(raw)
 print('WOF_BENCH_SUITE=PASS original images unchanged')
if __name__=='__main__':main()
