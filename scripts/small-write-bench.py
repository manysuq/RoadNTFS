#!/usr/bin/env python3
"""Equal ordinary write/append/truncate/fsync on synthetic guest images.
No host mounts/modules or real devices. Preserve benchmark samples and prior build.
"""
import argparse,csv,importlib.util,os,pathlib,random,re,shutil,statistics,struct,tempfile
import run as vm

def load(name):
 p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
promo=load('promote-test');retry=load('batch-phase-test');a=promo.a;jt,rt,ct=promo.jt,promo.rt,promo.ct;mapped=promo.mapped;B=a.B;TARGET=a.TARGET
CASES={1:'append1',2:'pwrite12',3:'append2',4:'pwrite23',5:'tail4',6:'overwrite4'}
FIELDS=('SMALL_BENCH_NS','OP_NS','FSYNC_NS','SYNCFS_NS','READ_IOS','WRITE_IOS','WRITE_SECTORS','FLUSH_IOS','READ_IO_MS','WRITE_IO_MS','FLUSH_IO_MS','FINAL_ST_BLOCKS')
RAW_FIELDS=('allocated','initialized','size','slack_zero','physical_runs','map_lcns')

def guard():
 if shutil.disk_usage(vm.TMP).free<10*1024**3:raise RuntimeError('Disk guard: reserve at least 10 GiB')
retry.disk_guard=guard

def baseline(root):
 guard();clean,jbase=a.prepare(root);_,one=jt.new_guest_dir(root,'one',clean);a.guest('success',one);a.native_bytes(one,clean)
 _,two=jt.new_guest_dir(root,'two',one);promo.two.guest('success',two);promo.two.success(one,two,'success')
 stale=promo.stale_seed(root,'four-stale',clean,0,4);_,four=jt.new_guest_dir(root,'four',stale);promo.guest('pwrite',four,0,4);promo.success(stale,four,0,4,'pwrite')
 seeds={1:one,2:one,3:two,4:two,5:four,6:four}
 for n,seed in seeds.items():print('Case seed',CASES[n],vm.sha(seed),flush=True)
 return seeds,jbase

def expected(case,before):
 if case==1:off,len_,size=len(before),300,len(before)+300
 elif case==2:off,len_,size=0,5000,5000
 elif case==3:off,len_,size=len(before),1024,len(before)+1024
 elif case==4:off,len_,size=0,9000,9000
 elif case==5:off,len_,size=0,0,4417
 elif case==6:off,len_,size=B,B,len(before)
 else:raise AssertionError(case)
 data=bytearray(size);data[:min(size,len(before))]=before[:size];data[off:off+len_]=bytes((i*29+17)%251+1 for i in range(len_));return bytes(data)

def independent(seed,img,case,variant,jbase,row):
 before=vm.run('ntfscat',seed,'/'+TARGET,capture_output=True).stdout;want=expected(case,before)
 assert vm.run('ntfscat',img,'/'+TARGET,capture_output=True).stdout==want
 old=a.RawVolume(seed);new=a.RawVolume(img);num=rt.inode(img,TARGET);assert num==rt.inode(seed,TARGET)
 _,at0=a.get_attr(old.record(num),0x80);_,at1=a.get_attr(new.record(num),0x80)
 alloc0=struct.unpack_from('<Q',at0,40)[0];allocated,size,init=struct.unpack_from('<QQQ',at1,40)
 assert allocated%B==0 and size==len(want)==init and allocated>=size and row['FINAL_ST_BLOCKS']==allocated//512
 ds0,_,_=mapped.mapping_info(old,num,alloc0//B);ds,sz,runs=mapped.mapping_info(new,num,allocated//B);assert sz==size
 data=b''.join(new.raw[d*B:(d+1)*B] for d in ds);assert data[:size]==want
 assert sorted(set(ds0)^set(ds))==[i for i in range(old.total) if old.bit(i)!=new.bit(i)]
 for d in set(ds0)-set(ds):new.assert_free(d)
 if variant!='native':
  assert allocated==((size+B-1)//B)*B and data[size:]==bytes(allocated-size)
  assert ds[:min(len(ds),len(ds0))]==ds0[:min(len(ds),len(ds0))]
 assert jt.latest(img,jbase)[1]==0;vm.run('ntfsfix','-n',img)
 print('INDEPENDENT_SMALL_WRITE_VERIFIED',CASES[case],variant,'alloc',allocated,'init',init,'size',size,'runs',runs,flush=True)
 return {'allocated':allocated,'initialized':init,'size':size,'slack_zero':int(data[size:]==bytes(allocated-size)),'physical_runs':len(runs),'map_lcns':':'.join(map(str,ds))}

def sample(root,seed,case,variant,roundnum,jbase,previous):
 guard();d,img=jt.new_guest_dir(root,f'bench-{roundnum}-{case}-{variant}',seed);kind=f'small-write-bench-{variant}-{case}';log=d/'serial.log';arc=vm.initramfs(kind,d,old_module=previous if variant=='prior' else None)
 vm.qemu(arc,[img],log,writable=True);s=log.read_text();assert 'SMALL_WRITE_BENCH=PASS' in s
 row={k:int(re.search(r'^'+k+r'=(\d+)\s*$',s,re.M).group(1)) for k in FIELDS};assert row['SMALL_BENCH_NS']==row['OP_NS']+row['FSYNC_NS']+row['SYNCFS_NS']
 row.update(independent(seed,img,case,variant,jbase,row));vm.persist(log,kind);print('BENCH',roundnum,CASES[case],variant,row,flush=True);shutil.rmtree(d)
 return {'round':roundnum,'case':CASES[case],'variant':variant,**row}

def main():
 p=argparse.ArgumentParser();p.add_argument('--rounds',type=int,default=6);p.add_argument('--cases',nargs='+',type=int,choices=tuple(CASES),default=list(CASES));p.add_argument('--variants',nargs='+',choices=('prior','serial','batch','native'),default=['prior','batch','native']);p.add_argument('--baseline-sha',required=True);p.add_argument('--output',default='small-write-bench.csv');o=p.parse_args()
 if os.geteuid()==0 or not 1<=o.rounds<=6 or len(set(o.cases))!=len(o.cases) or len(set(o.variants))!=len(o.variants) or not re.fullmatch(r'[A-Za-z0-9_-]+\.csv',o.output):raise RuntimeError('No unsafe arguments')
 os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');guard();prior=vm.regular(vm.TMP/'small-batch-baseline.ko');assert vm.sha(prior)==o.baseline_sha
 vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2');print('Prior module SHA',vm.sha(prior),'current',vm.sha(vm.ROOT/'rust_ntfs.ko'),'kernel',vm.KVER,vm.sha(vm.KERNEL),flush=True)
 root=pathlib.Path(tempfile.mkdtemp(prefix='small-write-bench-',dir=vm.TMP));passed=False
 try:
  seeds,jbase=baseline(root);digests={k:vm.sha(v) for k,v in seeds.items()};order=[(c,v) for c in o.cases for v in o.variants];rng=random.Random(43749);rows=[];out=vm.TMP/o.output
  with out.open('x',newline='') as f:
   w=csv.DictWriter(f,fieldnames=('round','case','variant',*FIELDS,*RAW_FIELDS),lineterminator='\n');w.writeheader();f.flush()
   for n in range(1,o.rounds+1):
    rng.shuffle(order)
    for c,v in order:
     row=sample(root,seeds[c],c,v,n,jbase,prior);rows.append(row);w.writerow(row);f.flush();assert vm.sha(seeds[c])==digests[c]
  # Exact candidate allocation and initialized bytes must remain identical
  # across prior/new serial/opt-in Rust modes for each equal syscall case.
  for c in o.cases:
   rs=[r for r in rows if r['case']==CASES[c] and r['variant']!='native']
   if rs:
    assert len({(r['allocated'],r['initialized'],r['map_lcns']) for r in rs})==1
    print('EQUAL_RUST_FINAL_MAP',CASES[c],rs[0]['map_lcns'],flush=True)
  for c in o.cases:
   for v in o.variants:
    xs=[r for r in rows if r['case']==CASES[c] and r['variant']==v];ms=[r['SMALL_BENCH_NS']/1e6 for r in xs]
    print('SUMMARY',CASES[c],v,'n',len(ms),'median_ms',statistics.median(ms),'range_ms',min(ms),max(ms),'median_op_ms',statistics.median(r['OP_NS']/1e6 for r in xs),'median_write_ios',statistics.median(r['WRITE_IOS'] for r in xs),'median_sectors',statistics.median(r['WRITE_SECTORS'] for r in xs),'median_flush_ios',statistics.median(r['FLUSH_IOS'] for r in xs),'median_flush_io_ms',statistics.median(r['FLUSH_IO_MS'] for r in xs),'median_write_io_ms',statistics.median(r['WRITE_IO_MS'] for r in xs),'allocated',sorted({r['allocated'] for r in xs}),'init',sorted({r['initialized'] for r in xs}),flush=True)
  passed=True;print('SMALL_WRITE_BENCH_SUITE=PASS',out,flush=True)
 finally:
  if passed:shutil.rmtree(root)
  else:print('Preserved disposable benchmark fixture',root,flush=True)
if __name__=='__main__':main()
