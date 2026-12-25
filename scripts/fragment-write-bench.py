#!/usr/bin/env python3
"""Equal ordinary same-size 128KiB pwrite on 1/4/16/32 valid physical runs.
First write proof and repeat warm write timed separately. Synthetic QEMU images only.
"""
import argparse,csv,importlib.util,os,pathlib,random,re,shutil,statistics,struct,tempfile
import run as vm

def load(name):
 p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
bp=load('batch-phase-test');a=bp.a;jt,rt,ct=bp.jt,bp.rt,bp.ct;mapped=bp.bulk.mapped;many=bp.bulk.many;B=a.B;SIZE=32*B;TARGET='frag-write.bin'
LAYOUTS=(1,4,16,32)
FIELDS=tuple(p+'_'+k for p in ('FIRST','WARM') for k in ('TOTAL_NS','PWRITE_NS','FSYNC_NS','SYNCFS_NS','READ_IOS','WRITE_IOS','WRITE_SECTORS','FLUSH_IOS','READ_IO_MS','WRITE_IO_MS','FLUSH_IO_MS'))
oldbytes=bytes((i*17+9)%251+1 for i in range(SIZE));firstbytes=bytes((i*29+17)%251+1 for i in range(SIZE));lastbytes=bytes((i*37+41)%251+1 for i in range(SIZE))

def guard():
 if shutil.disk_usage(vm.TMP).free<10*1024**3:raise RuntimeError('10 GiB disk guard')
bp.disk_guard=guard

def guest(kind,img,old=None,cfg=None,cut=False):
 guard();d=img.parent;arc=vm.initramfs(kind,d,old_module=old);log=d/f'{kind}.log';vm.qemu(arc,[img],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
 s=log.read_text();assert ('JOURNAL_POWER_CUT_READY' if cut else 'FRAGMENT_WRITE_GUEST=PASS') in s;vm.persist(log,kind);return s

def layout_info(img,expected_bytes=None):
 v=a.RawVolume(img);num=rt.inode(img,TARGET);ds,size,runs=mapped.mapping_info(v,num,32);assert size==SIZE
 if expected_bytes is not None:
  assert b''.join(v.raw[d*B:(d+1)*B] for d in ds)==expected_bytes
  assert vm.run('ntfscat',img,'/'+TARGET,capture_output=True).stdout==expected_bytes
 return v,num,ds,runs

def native_source(root):
 guard();d=root/'native';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2);log=d/'prep.log';vm.qemu(vm.initramfs('fragment-write-prep',d),[seed],log,writable=True);assert 'ALLOC_PREP=PASS' in log.read_text()
 v,num,ds,runs=layout_info(seed,oldbytes);assert len(runs)==1,(runs,'native contiguous fixture required');print('Native exact contiguous source',ds,flush=True);return seed

def relocate(img,layout):
 assert layout in LAYOUTS and 32%layout==0
 v,num,old,runs=layout_info(img,oldbytes);assert len(runs)==1
 if layout==1:return old
 k=32//layout;groups=[];i=16
 while len(groups)<layout:
  if i+k>=v.total-1:raise RuntimeError('No suitable free contiguous group')
  if all(not v.bit(d) for d in range(i,i+k)):
   group=list(range(i,i+k));
   for d in group:v.assert_free(d)
   groups.append(group);i+=k+1
  else:i+=1
 # Interleave low and high groups for verified signed backward LCN deltas.
 order=[];lo,hi=0,len(groups)-1
 while lo<=hi:
  order+=groups[lo];lo+=1
  if lo<=hi:order+=groups[hi];hi-=1
 assert len(order)==len(set(order))==32 and not set(old)&set(order)
 bitupdates={}
 for d in old:
  at=v.bit_location(d);bitupdates[at]=bitupdates.get(at,v.raw[at])&~(1<<(d%8))
 for oldd,newd in zip(old,order):
  a.write_patch(img,newd*B,v.raw[oldd*B:(oldd+1)*B]);at=v.bit_location(newd);bitupdates[at]=bitupdates.get(at,v.raw[at])|(1<<(newd%8))
 for at,x in bitupdates.items():a.write_patch(img,at,bytes([x]))
 rec=v.record(num);off,attr=a.get_attr(rec,0x80);a.replace_raw_runlist(img,v.location(num),rec,off,attr,a.encode_runs(many.canonical(order)))
 w,nn,ds,runs=layout_info(img,oldbytes);assert nn==num and ds==order and len(runs)==layout
 assert [i for i in range(v.total) if v.bit(i)!=w.bit(i)]==sorted(set(old)^set(ds))
 vm.run('ntfsfix','-n',img);print('Valid independently relocated layout',layout,'LCNs',ds,'runs',runs,flush=True);return order

def seeds(root,layouts):
 source=native_source(root);before=vm.sha(source);runs=jt.mapping(source,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1];out={}
 for layout in layouts:
  _,raw=jt.new_guest_dir(root,'layout-'+str(layout),source);relocate(raw,layout);_,clean=jt.new_guest_dir(root,'clean-'+str(layout),raw);guest('fragment-write-init',clean);assert jt.latest(clean,jbase)[1]==0;_,_,ds,rr=layout_info(clean,oldbytes);assert len(rr)==layout
  out[layout]=clean;print('Exact seed',layout,vm.sha(clean),'LCNs',ds,flush=True)
 assert vm.sha(source)==before;return out,jbase

def independent(seed,img,layout,jbase,variant):
 v,num,ds,runs=layout_info(seed,oldbytes);w,nn,nd,rr=layout_info(img,lastbytes);assert num==nn and ds==nd and runs==rr and len(rr)==layout
 assert all(v.bit(i)==w.bit(i) for i in range(v.total));assert jt.latest(img,jbase)[1]==0
 if variant!='native':
  expect=jt.normalized(seed,jbase)
  for i,d in enumerate(ds):expect[d*B:(d+1)*B]=lastbytes[i*B:(i+1)*B]
  assert jt.normalized(img,jbase)==expect,'ordinary writer modified non-target bytes'
 vm.run('ntfsfix','-n',img);print('INDEPENDENT_FRAGMENT_VERIFIED',layout,variant,'exact full initialized same-size data, unchanged map and volume bitmap',flush=True)

def sample(root,seed,layout,jbase,variant,r,prior):
 guard();_,img=jt.new_guest_dir(root,f'bench-{r}-{layout}-{variant}',seed);kind=f'fragment-write-bench-{variant}-{layout}';s=guest(kind,img,prior if variant in ('prior','readprior') else None)
 row={k:int(re.search(r'^'+k+r'=(\d+)\s*$',s,re.M).group(1)) for k in FIELDS}
 for p in ('FIRST','WARM'):assert row[p+'_TOTAL_NS']==sum(row[p+'_'+k] for k in ('PWRITE_NS','FSYNC_NS','SYNCFS_NS'))
 independent(seed,img,layout,jbase,variant);print('BENCH',r,layout,variant,row,flush=True);shutil.rmtree(img.parent);return {'round':r,'runs':layout,'variant':variant,**row}

def main():
 p=argparse.ArgumentParser();p.add_argument('--rounds',type=int,default=6);p.add_argument('--layouts',nargs='+',type=int,choices=LAYOUTS,default=list(LAYOUTS));p.add_argument('--variants',nargs='+',choices=('prior','serial','grouped','native','readprior','readgroup'),default=['prior','grouped','native']);p.add_argument('--baseline-sha',required=True);p.add_argument('--output',default='fragment-write-compare.csv');o=p.parse_args()
 if os.geteuid()==0 or not 1<=o.rounds<=6 or len(set(o.layouts))!=len(o.layouts) or len(set(o.variants))!=len(o.variants) or ('prior' in o.variants and 'readprior' in o.variants) or not re.fullmatch(r'[A-Za-z0-9_-]+\.csv',o.output):raise RuntimeError('No unsafe arguments')
 os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');guard();prior=vm.regular(vm.TMP/('data-read-baseline.ko' if 'readprior' in o.variants else 'fragment-write-baseline.ko'));assert vm.sha(prior)==o.baseline_sha
 vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2');print('Prior module SHA',vm.sha(prior),'current',vm.sha(vm.ROOT/'rust_ntfs.ko'),'kernel',vm.KVER,vm.sha(vm.KERNEL),flush=True)
 root=pathlib.Path(tempfile.mkdtemp(prefix='fragment-write-bench-',dir=vm.TMP));passed=False
 try:
  sources,jbase=seeds(root,o.layouts);digests={k:vm.sha(v) for k,v in sources.items()};order=[(n,v) for n in o.layouts for v in o.variants];rng=random.Random(632198);rows=[];out=vm.TMP/o.output
  with out.open('x',newline='') as f:
   w=csv.DictWriter(f,fieldnames=('round','runs','variant',*FIELDS),lineterminator='\n');w.writeheader();f.flush()
   for r in range(1,o.rounds+1):
    rng.shuffle(order)
    for n,v in order:
     row=sample(root,sources[n],n,jbase,v,r,prior);rows.append(row);w.writerow(row);f.flush();assert vm.sha(sources[n])==digests[n]
  for n in o.layouts:
   for v in o.variants:
    xs=[r for r in rows if r['runs']==n and r['variant']==v]
    for phase in ('FIRST','WARM'):
     ms=[r[phase+'_TOTAL_NS']/1e6 for r in xs]
     print('SUMMARY',n,v,phase,'n',len(ms),'median_ms',statistics.median(ms),'range_ms',min(ms),max(ms),'median_pwrite_ms',statistics.median(r[phase+'_PWRITE_NS']/1e6 for r in xs),'median_reads',statistics.median(r[phase+'_READ_IOS'] for r in xs),'median_writes',statistics.median(r[phase+'_WRITE_IOS'] for r in xs),'median_sectors',statistics.median(r[phase+'_WRITE_SECTORS'] for r in xs),'median_flush',statistics.median(r[phase+'_FLUSH_IOS'] for r in xs),'median_write_io_ms',statistics.median(r[phase+'_WRITE_IO_MS'] for r in xs),'median_flush_io_ms',statistics.median(r[phase+'_FLUSH_IO_MS'] for r in xs),flush=True)
  passed=True;print('FRAGMENT_WRITE_BENCH_SUITE=PASS',out,flush=True)
 finally:
  if passed:shutil.rmtree(root)
  else:print('Preserved disposable benchmark fixture',root,flush=True)
if __name__=='__main__':main()
