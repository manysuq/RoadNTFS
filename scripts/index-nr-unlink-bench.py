#!/usr/bin/env python3
"""Durable indexed unlink+syncfs on identical guest clones, Rust vs stock ntfs3.
No host mounts/modules, no real devices, no system changes.
"""
import argparse, csv, importlib.util, os, pathlib, random, re, shutil, statistics, struct, tempfile
import run as vm

def load(name):
 p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
large=load('index-nr-large-test');legacy=large.legacy;a,jt,rt,ct,mapped,B=large.a,large.jt,large.rt,large.ct,large.mapped,large.B
fields=('UNLINK_BENCH_NS','UNLINK_NS','SYNCFS_NS','READ_IOS','WRITE_IOS','WRITE_SECTORS','FLUSH_IOS')

def independent(seed,img,n,jbase,variant):
 if variant=='rust':
  legacy.success(seed,img,n,other=1)
  gen,state,slot=jt.latest(img,jbase);assert state==0;prior=1-slot;hdr=ct.header(img,jbase,slot=prior);assert hdr[0]==2 and hdr[1]==58
  raw=img.read_bytes();assert struct.unpack_from('<Q',raw,jbase+prior*B+16)[0]+1==gen
  plan=legacy.oracle(seed,img,jbase,hdr,n,slot=prior);expected=jt.normalized(seed,jbase)
  for i in range(1,len(plan)):expected[plan[i]:plan[i]+B]=hdr[-1][i]
  assert jt.normalized(img,jbase)==expected
 else:
  # Native is not expected to produce our private journal's exact physical
  # metadata picture. Demand the same semantic operation and independently
  # prove exact released DATA allocation, retired FILE, name and sibling.
  old=a.RawVolume(seed);new=a.RawVolume(img);num=rt.inode(seed,legacy.target(n));disks,size,_=mapped.mapping_info(old,num,n);assert size==len(large.original(n))
  assert __import__('subprocess').run(['ntfscat',str(img),'/'+legacy.target(n)],capture_output=True).returncode!=0
  assert vm.run('ntfscat',img,'/'+legacy.target(1),capture_output=True).stdout==large.original(1)
  assert [i for i in range(old.total) if old.bit(i)!=new.bit(i)]==sorted(disks)
  for d in disks:new.assert_free(d)
  before=a.stream_location(old.mftbits,num//8);after=a.stream_location(new.mftbits,num//8)
  assert old.raw[before]&(1<<(num%8)) and not new.raw[after]&(1<<(num%8))
  assert struct.unpack_from('<H',new.record(num),22)[0]&1==0
  # The native benchmark starts and ends with our private journal clean;
  # it only sees the reserved file as an ordinary existing NTFS file.
  assert jt.latest(img,jbase)[1]==0
  vm.run('ntfsfix','-n',img)
 print('INDEPENDENT_BENCH_VERIFIED',variant,n,flush=True)

def sample(root,seed,n,jbase,variant,r):
 large.guard();d,img=jt.new_guest_dir(root,f'bench-{r}-{n}-{variant}',seed);kind=f'index-nr-bench-{variant}-{n}';log=d/'serial.log';arc=vm.initramfs(kind,d)
 vm.qemu(arc,[img],log,writable=True);s=log.read_text();assert 'INDEX_NR_GUEST=PASS' in s and 'INDEX_NR_BENCH=PASS' in s
 row={k:int(re.search(r'^'+k+r'=(\d+)\s*$',s,re.M).group(1)) for k in fields}
 assert row['UNLINK_BENCH_NS']==row['UNLINK_NS']+row['SYNCFS_NS'] and row['UNLINK_BENCH_NS']>0
 independent(seed,img,n,jbase,variant);vm.persist(log,kind);print('BENCH',r,n,variant,row,flush=True);shutil.rmtree(d)
 return {'round':r,'clusters':n,'variant':variant,**row}

def main():
 p=argparse.ArgumentParser();p.add_argument('--rounds',type=int,default=6);p.add_argument('--counts',nargs='+',type=int,choices=(3,8,11),default=[3,8,11]);p.add_argument('--output',default='index-nr-unlink-benchmark.csv');o=p.parse_args()
 if os.geteuid()==0 or not 1<=o.rounds<=6 or len(set(o.counts))!=len(o.counts) or not re.fullmatch(r'[A-Za-z0-9_-]+\.csv',o.output):raise RuntimeError('Refuse unsafe benchmark arguments')
 os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');large.guard();vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
 root=pathlib.Path(tempfile.mkdtemp(prefix='index-nr-unlink-bench-',dir=vm.TMP));passed=False
 try:
  native=large.native_source(root);large.relocate_last(native,11,False);seed,jbase=large.initialized(root,native);digest=vm.sha(seed)
  print('Identical starting image SHA',digest,'Rust module',vm.sha(vm.ROOT/'rust_ntfs.ko'),'kernel',vm.KVER,vm.sha(vm.KERNEL),'cpuset',os.environ['RNTFS_CPUSET'],flush=True)
  order=[(n,v) for n in o.counts for v in ('rust','native')];rng=random.Random(582621);rows=[];out=vm.TMP/o.output
  with out.open('x',newline='') as f:
   w=csv.DictWriter(f,fieldnames=('round','clusters','variant',*fields),lineterminator='\n');w.writeheader();f.flush()
   for r in range(1,o.rounds+1):
    rng.shuffle(order)
    for n,v in order:
     row=sample(root,seed,n,jbase,v,r);rows.append(row);w.writerow(row);f.flush();assert vm.sha(seed)==digest
  for n in o.counts:
   for v in ('rust','native'):
    xs=[r for r in rows if r['variant']==v and r['clusters']==n];ms=[r['UNLINK_BENCH_NS']/1e6 for r in xs]
    print('SUMMARY',n,v,'n',len(ms),'median_ms',statistics.median(ms),'range_ms',min(ms),max(ms),'median_unlink_ms',statistics.median(r['UNLINK_NS']/1e6 for r in xs),'median_syncfs_ms',statistics.median(r['SYNCFS_NS']/1e6 for r in xs),'median_read_ios',statistics.median(r['READ_IOS'] for r in xs),'median_write_ios',statistics.median(r['WRITE_IOS'] for r in xs),'median_sectors',statistics.median(r['WRITE_SECTORS'] for r in xs),'median_flush_ios',statistics.median(r['FLUSH_IOS'] for r in xs),flush=True)
  passed=True;print('INDEX_NR_UNLINK_BENCH_SUITE=PASS',out,flush=True)
 finally:
  if passed:shutil.rmtree(root)
  else:print('Preserved disposable benchmark fixture',root,flush=True)
if __name__=='__main__':main()
