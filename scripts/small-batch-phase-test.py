#!/usr/bin/env python3
"""Small-map actual ordered batch tests; same existing serial recovery oracle.
Only disposable regular-file synthetic images in QEMU; 10 GiB disk reserve.
"""
import argparse, importlib.util, os, pathlib, shutil, tempfile
import run as vm

def load(name):
 p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
bp=load('batch-phase-test');a=bp.a;jt,rt,ct=bp.jt,bp.rt,bp.ct;B=a.B;TARGET=a.TARGET
rel=load('release-test');many=rel.many;mapped=rel.mapped;two=rel.two;grow=rel.grow;free=load('free-one-test')

def guard():
 if shutil.disk_usage(vm.TMP).free<10*1024**3:raise RuntimeError('Less than 10 GiB free; stop heavy guest tests')
bp.disk_guard=guard

def clone(root,name,seed):guard();return jt.new_guest_dir(root,name,seed)[1]

def places(seed):
 v=a.RawVolume(seed);num=rt.inode(seed,TARGET);par=rt.inode(seed,'sandbox');return v,num,[v.location(3)//B*B,v.location(num)//B*B,v.location(par)//B*B]

def growplan(seed,n,additional):
 v,num,meta=places(seed);ds=mapped.mapping_info(v,num,n)[0] if n else []
 if additional:
  candidate=two.choose(v,ds[-1]) if ds else v.first_free();v.assert_free(candidate)
  return [meta[0]]+[x*B for x in ds+[candidate]]+[v.bit_location(candidate)//B*B]+meta[1:]
 return [meta[0]]+[x*B for x in ds]+meta[1:]

def releaseplan(seed,n,keep):
 v,num,meta=places(seed);ds=mapped.mapping_info(v,num,n)[0];bits=[v.bit_location(x)//B*B for x in ds[keep:]];assert len(set(bits))==1
 if keep==0:return meta+[bits[0]]+[x*B for x in ds]
 return [meta[0]]+[x*B for x in ds]+[bits[0]]+meta[1:]

def main():
 p=argparse.ArgumentParser();p.add_argument('--smoke-only',action='store_true');p.add_argument('--keep',action='store_true');o=p.parse_args()
 if os.geteuid()==0:raise RuntimeError('Never host root')
 os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');guard();vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2');bp.option(False)
 root=pathlib.Path(tempfile.mkdtemp(prefix='small-batch-phase-',dir=vm.TMP));passed=False
 try:
  clean,jbase=a.prepare(root);one=clone(root,'one',clean);a.guest('success',one);a.native_bytes(one,clean)
  one_stale=clone(root,'one-stale',one);v,num,_=places(one_stale);first,_=grow.file_info(v,num);next_=two.choose(v,first);v.assert_free(next_);assert next_>first+1;a.write_patch(one_stale,next_*B,bytes((i%251)+1 for i in range(B)))
  seed2=clone(root,'two',one_stale);two.guest('success',seed2);two.success(one_stale,seed2,'success')
  seed4full=clone(root,'four-full',seed2);mapped.guest('prep4',seed4full);v,num,_=places(seed4full);_,size,_=mapped.mapping_info(v,num,4);assert size==4*B and vm.run('ntfscat',seed4full,'/'+TARGET,capture_output=True).stdout==mapped.original(4)
  forward=clone(root,'forward-prep',seed2);many.guest('prep-forward',forward);v,num,_=places(forward);ds,_,_=mapped.mapping_info(v,num,2);candidate=two.choose(v,ds[-1]);v.assert_free(candidate);assert candidate>ds[-1]+1;a.write_patch(forward,candidate*B,bytes((i%251)+1 for i in range(B)))
  grown=clone(root,'forward-grown',forward);many.guest('forward',grown);many.success(forward,grown,2,'forward')
  back=clone(root,'backward-prep',grown);many.guest('prep-back',back);v,num,_=places(back);ds,size,_=mapped.mapping_info(v,num,3);candidate=two.choose(v,ds[-1]);v.assert_free(candidate);assert candidate<ds[-1] and size==3*B
  seed4=clone(root,'four-back',back);many.guest('back',seed4);many.success(back,seed4,3,'back')
  seeds=(clean,one,one_stale,seed2,seed4full,forward,back,seed4);hashes={s:vm.sha(s) for s in seeds}
  # The identical pre-existing opt-in is the only mode change. Verify all
  # ordinary live paths under the expanded batch heap/phase implementation.
  bp.option(True)
  img=clone(root,'batch-alloc',clean);a.guest('success',img);a.native_bytes(img,clean)
  img=clone(root,'batch-grow-one',one);grow.guest('success',img);grow.smoke(one,img)
  for mode in ('single','success','witness'):
   img=clone(root,'batch-free-one-'+mode,one);v,num,_=places(one);d=grow.file_info(v,num)[0];cfg=rt.config(img.parent/'forbid-witness.conf',d*B//512) if mode=='witness' else None
   free.guest(mode,img,cfg);free.independent_success(one,img,mode)
  img=clone(root,'batch-two',one_stale);two.guest('success',img);two.success(one_stale,img,'success')
  for n,seed,mode in ((2,seed2,'two'),(4,seed4full,'four')):
   img=clone(root,'batch-mapped-'+str(n),seed);mapped.guest(mode,img);mapped.successful(seed,img,n)
  for n,seed,mode in ((2,forward,'forward'),(3,back,'back')):
   img=clone(root,'batch-many-'+str(n),seed);many.guest(mode,img);many.success(seed,img,n,mode)
  for mode in ('zero','tail','reallocate'):
   img=clone(root,'batch-release-'+mode,seed4);rel.guest('zero-trunc' if mode=='zero' else mode,img,4);rel.success(seed4,img,4,mode)
  bp.option(False);print('SMALL_BATCH_SMOKE=PASS all eight kinds, positive growth/append/truncate and real O_TRUNC/reuse, exact raw and native results',flush=True)
  if not o.smoke_only:
   def run(label,seed,plan,groups,fail,rec,oracle,immutable=set(),full=True):
    phase=root/label;phase.mkdir();bp.exercise(phase,label,seed,jbase,plan,groups,fail,rec,oracle,immutable,full)
    if not o.keep:shutil.rmtree(phase)
   run('kind7',clean,growplan(clean,0,True),[[0],[1],[2],[3,4]],lambda img,cfg:a.guest('fail',img,cfg,cut=True),lambda img:a.guest('recover-old',img),a.oracle)
   run('kind12',one,growplan(one,1,False),[[0],[1],[2,3]],lambda img,cfg:grow.guest('fail',img,cfg,cut=True),lambda img:grow.guest('recover-old',img),grow.oracle)
   run('kind13',one,releaseplan(one,1,0),[[0],[1,2],[3]],lambda img,cfg:free.guest('fail',img,cfg,cut=True),lambda img:free.guest('recover-old',img),free.oracle,{4})
   run('kind19',one_stale,growplan(one_stale,1,True),[[0],[1,2],[3],[4,5]],lambda img,cfg:two.guest('fail',img,cfg,cut=True),lambda img:two.guest('recover-old',img),two.oracle)
   run('kind20-two',seed2,growplan(seed2,2,False),[[0],[1,2],[3,4]],lambda img,cfg:mapped.guest('fail',img,cfg,cut=True),lambda img:mapped.guest('recover-old',img),lambda s,i,j,h:mapped.oracle(s,i,j,h,2,False))
   run('kind20-four',seed4full,growplan(seed4full,4,False),[[0],[1,2,3,4],[5,6]],lambda img,cfg:mapped.guest('four-fail',img,cfg,cut=True),lambda img:mapped.guest('four-recover-old',img),lambda s,i,j,h:mapped.oracle(s,i,j,h,4,True),full=False)
   run('kind21-forward',forward,growplan(forward,2,True),[[0],[1,2,3],[4],[5,6]],lambda img,cfg:many.guest('fail',img,cfg,cut=True),lambda img:many.guest('recover-old',img),lambda s,i,j,h:many.oracle(s,i,j,h,2))
   run('kind21-back',back,growplan(back,3,True),[[0],[1,2,3,4],[5],[6,7]],lambda img,cfg:many.guest('back-fail',img,cfg,cut=True),lambda img:many.guest('back-recover-old',img),lambda s,i,j,h:many.oracle(s,i,j,h,3),full=False)
   run('kind29',seed4,releaseplan(seed4,4,0),[[0],[1,2],[3]],lambda img,cfg:rel.guest('zero-fail',img,4,cfg,cut=True),lambda img:rel.guest('recover-old',img,4),lambda s,i,j,h:rel.oracle(s,i,j,h,4,'zero'),set(range(4,8)))
   run('kind30',seed4,releaseplan(seed4,4,2),[[0],[1,2],[6,7],[5]],lambda img,cfg:rel.guest('tail-fail',img,4,cfg,cut=True),lambda img:rel.guest('recover-old',img,4),lambda s,i,j,h:rel.oracle(s,i,j,h,4,'tail'),{3,4})
   bp.option(True);bad=root/'bad-owners';bad.mkdir();grow.corrupt_owners(bad,one);bp.option(False)
  assert all(vm.sha(s)==hashes[s] for s in seeds);passed=True;print('SMALL_BATCH_PHASE_SUITE=PASS',flush=True)
 finally:
  bp.option(False)
  if passed and not o.keep:shutil.rmtree(root)
  else:print('Preserved disposable fixture',root,flush=True)
if __name__=='__main__':main()
