#!/usr/bin/env python3
"""Actual coherent old DATA batch capture faults. Private regular-file QEMU only."""
import importlib.util,os,pathlib,shutil,tempfile
import run as vm

p=pathlib.Path(__file__).with_name('fragment-write-fault-test.py')
sp=importlib.util.spec_from_file_location('fragment_fails',p)
prior=importlib.util.module_from_spec(sp);sp.loader.exec_module(prior)
f=prior.f;a,jt,B,SIZE=f.a,f.jt,f.B,f.SIZE

def check_exact_unchanged(seed,img,jbase):
    assert vm.sha(img)==vm.sha(seed), 'old-image capture failure must never alter any byte'
    assert jt.latest(img,jbase)==jt.latest(seed,jbase)
    f.layout_info(img,f.oldbytes)

def old_failures(root,seed,jbase,layout):
    before=vm.sha(seed)
    _,_,ds,_=f.layout_info(seed,f.oldbytes)
    # Include first/late physical requests; if native batch merges a
    # contiguous extent use the beginning of that extent for injection.
    indices={1:(0,),4:(0,16,24),32:(0,16,31)}[layout]
    for i in indices:
        f.guard();d,img=jt.new_guest_dir(root,f'old-{layout}-{i}',seed)
        f.guest('fragment-write-old-read-fail',img,
                cfg=jt.conf(d/'fault.conf',ds[i]*B//512,'read_aio'),cut=True)
        check_exact_unchanged(seed,img,jbase)
        _,ok=jt.new_guest_dir(root,f'old-{layout}-{i}-recover',img)
        f.guest('fragment-write-recover',ok);check_exact_unchanged(seed,ok,jbase)
        prior.recovered(seed,ok,jbase)
        print('DATA_OLD_CAPTURE_FAIL=PASS',layout,i,'exact whole-volume SHA unchanged before and after serial mount, native reader',flush=True)
        shutil.rmtree(d);shutil.rmtree(ok.parent)
    assert vm.sha(seed)==before
    return len(indices)

def combined_write_faults(root,seed,jbase):
    before=vm.sha(seed);_,_,ds,_=f.layout_info(seed,f.oldbytes)
    generation,state,slot=jt.latest(seed,jbase);assert state==0
    cases=[('old-log',jbase+2*B,False),
           ('prepared',jbase+(1-slot)*B,False),
           ('target',ds[16]*B,True),
           ('clean',jbase+slot*B,True)]
    for name,off,pending in cases:
        f.guard();d,img=jt.new_guest_dir(root,'combined-'+name,seed)
        f.guest('fragment-write-read-write-fail',img,cfg=jt.conf(d/'fault.conf',off//512),cut=True)
        if pending:prior.check_pending(seed,img,jbase,complete=name=='clean')
        else:
            assert jt.latest(img,jbase)==(generation,state,slot)
            assert jt.normalized(seed,jbase)==jt.normalized(img,jbase)
        _,ok=jt.new_guest_dir(root,'combined-'+name+'-recover',img)
        f.guest('fragment-write-recover',ok);prior.recovered(seed,ok,jbase)
        print('DATA_READ_AND_WRITE_FAULT=PASS',name,'exact old payload, prior serial recovery',flush=True)
        shutil.rmtree(d);shutil.rmtree(ok.parent)
    assert vm.sha(seed)==before
    return len(cases)

def main():
    if os.geteuid()==0:raise RuntimeError('No host root')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');f.guard()
    vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    root=pathlib.Path(tempfile.mkdtemp(prefix='data-read-faults-',dir=vm.TMP));passed=False
    try:
        seeds,jbase=f.seeds(root,(1,4,32))
        _,opt=jt.new_guest_dir(root,'read-option-guards',seeds[4]);sha=vm.sha(opt)
        f.guest('fragment-write-read-options',opt);assert vm.sha(opt)==sha
        print('DATA_READ_OPTION_GUARDS=PASS unchanged image SHA',flush=True);shutil.rmtree(opt.parent)
        # Existing unaligned RMW workload with both grouping flags; old
        # capture may see a mixture of cached partial and cold whole blocks.
        _,partial=jt.new_guest_dir(root,'combined-partial',seeds[32])
        f.guest('fragment-write-read-partial',partial)
        want=bytearray(f.oldbytes)
        for off,n in ((17,41),(B-23,2*B+41),(19*B+101,9*B+19),(SIZE-4097,4097)):
            want[off:off+n]=f.firstbytes[off:off+n]
        _,_,ds,_=f.layout_info(seeds[32],f.oldbytes)
        _,_,actual_ds,_=f.layout_info(partial,bytes(want));assert actual_ds==ds
        full=jt.normalized(seeds[32],jbase)
        for i,lcn in enumerate(ds):full[lcn*B:(lcn+1)*B]=want[i*B:(i+1)*B]
        assert jt.normalized(partial,jbase)==full and jt.latest(partial,jbase)[1]==0
        vm.run('ntfsfix','-n',partial);shutil.rmtree(partial.parent)
        print('DATA_READ_PARTIAL_O_SYNC=PASS exact untouched bytes and original allocation',flush=True)
        n=sum(old_failures(root,seed,jbase,layout) for layout,seed in seeds.items())
        m=combined_write_faults(root,seeds[32],jbase)
        assert (n,m)==(7,4)
        print('DATA_READ_FAULT_SUITE=PASS',n,'old read failures,',m,'combined post-read log/target failures, option/partial controls',flush=True);passed=True
    finally:
        if passed:shutil.rmtree(root)
        else:print('Preserved disposable failed fixture',root,flush=True)

if __name__=='__main__':main()
