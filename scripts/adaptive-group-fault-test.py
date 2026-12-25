#!/usr/bin/env python3
"""Normal adaptive burst/expiry and exact prior-compatible learned group cuts."""
import importlib.util,os,pathlib,re,shutil,tempfile
import run as vm

p=pathlib.Path(__file__).with_name('group-commit-fault-test.py')
sp=importlib.util.spec_from_file_location('static_faults',p)
static=importlib.util.module_from_spec(sp);sp.loader.exec_module(static)
g,prior,f,jt,a,B,SIZE=static.g,static.prior,static.f,static.jt,static.a,static.B,static.SIZE

def counters(s):
    out=static.counters(s)
    out.update({k:int(re.search(r'^ADAPTIVE_'+k+r'=(\d+)\s*$',s,re.M).group(1)) for k in ('DIRECT','LEARNED','HINT')})
    return out

def prime_reference(root,seed,jbase,layout,baseline):
    _,ref=jt.new_guest_dir(root,f'prime-reference-{layout}',seed)
    g.guest('group-commit-prime',ref,baseline)
    initial=jt.latest(seed,jbase)[0]
    assert jt.latest(ref,jbase)[:2]==(initial+4,0)
    static.exact_image(seed,ref,jbase,f.oldbytes)
    return ref

def main():
    if os.geteuid()==0:raise RuntimeError('No host root')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9');g.guard()
    baseline=vm.regular(vm.TMP/'group-commit-baseline.ko')
    assert vm.sha(baseline)=='f7b6ad6776f1d78a6ad1479c192f044bbd23cfddbeb9345d8cd3642b7acc0a84'
    vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    root=pathlib.Path(tempfile.mkdtemp(prefix='adaptive-group-faults-',dir=vm.TMP));passed=False
    try:
        seeds,jbase=f.seeds(root,(1,32))
        _,opt=jt.new_guest_dir(root,'adaptive-options',seeds[1]);sha=vm.sha(opt)
        s=g.guest('adaptive-group-options',opt);assert vm.sha(opt)==sha and not any(counters(s).values())
        print('ADAPTIVE_GROUP_OPTIONS=PASS exact image SHA unchanged',flush=True);shutil.rmtree(opt.parent)
        for layout,seed in seeds.items():
            initial=jt.latest(seed,jbase)[0]
            _,stress=jt.new_guest_dir(root,f'adaptive-stress-{layout}',seed)
            s=g.guest('adaptive-group-stress',stress);cs=counters(s)
            assert cs['LEARNED']>=1 and cs['DIRECT']>=2 and 0<cs['COMMITTED']<=13 and cs['ATTEMPTED']==cs['COMMITTED']
            assert jt.latest(stress,jbase)[0]==initial+2*(28-cs['COMMITTED'])
            static.exact_image(seed,stress,jbase,f.firstbytes)
            print('ADAPTIVE_GROUP_STRESS=PASS',layout,'28 real synchronous calls including cold learning, repeat/four-caller',cs,flush=True)
            shutil.rmtree(stress.parent)
            _,burst=jt.new_guest_dir(root,f'adaptive-burst-{layout}',seed)
            s=g.guest('adaptive-group-burst',burst);cs=counters(s)
            # Cold pair -> learn, hot pair -> group, only two singleton
            # credit waits, cold pair -> learn, hot pair -> group, expired
            # hint after 150 ms -> direct. All ordinary calls are genuine.
            assert cs['LEARNED']==2 and cs['DIRECT']==6 and cs['PAIRS']==cs['COMMITTED']==2 and cs['SOLO']==2 and cs['UNMERGED']==0,cs
            assert 4<=cs['HINT']<=6 and jt.latest(burst,jbase)[0]==initial+2*(12-2)
            static.exact_image(seed,burst,jbase,f.lastbytes)
            print('ADAPTIVE_GROUP_BURST=PASS',layout,'bounded two singleton waits; later direct, 150ms expiry direct',cs,flush=True)
            shutil.rmtree(burst.parent)
            ref=prime_reference(root,seed,jbase,layout,baseline)
            _,success=jt.new_guest_dir(root,f'adaptive-success-{layout}',seed)
            s=g.guest('adaptive-group-success-cut',success,cut=True)
            assert 'BOTH_SYNCHRONOUS_PWRITE_SUCCEEDED' in s
            assert jt.latest(success,jbase)[:2]==(initial+6,0)
            static.exact_image(seed,success,jbase,f.firstbytes)
            ok=static.exact_prior_recover(root,f'adaptive-prior-new-{layout}',success,seed,jbase,baseline,f.firstbytes)
            print('ADAPTIVE_GROUP_SUCCESS_CUT=PASS',layout,'cold two-call learn then actual grouped O_DSYNC, previous module retains new bytes',flush=True)
            for x in (success,ok):shutil.rmtree(x.parent)
            # The selected old data block is clear of the two small
            # priming writes. Inject the actual exact old-image READ of
            # a learned 128KiB group, before a PREPARED can be published.
            # The complete static borrowed-input suite separately tests
            # all post-read payload/header/target durability phases.
            if layout==32:
                _,_,ds,_=f.layout_info(seed,f.oldbytes)
                d,failed=jt.new_guest_dir(root,'adaptive-old-read-fail',seed)
                s=g.guest('adaptive-group-fail',failed,cfg=jt.conf(d/'fault.conf',ds[16]*B//512,'read_aio'),cut=True)
                assert '(READ)' in s and 'PASS: actual combined 128 KiB transaction failed' in s and 'PASS: both attempted synchronous writers return EIO' in s
                assert jt.latest(failed,jbase)==jt.latest(ref,jbase)
                assert jt.normalized(failed,jbase)==jt.normalized(ref,jbase)
                failedsha=vm.sha(failed)
                ok=static.exact_prior_recover(root,'adaptive-old-read-prior-recover',failed,seed,jbase,baseline)
                assert vm.sha(ok)==failedsha
                print('ADAPTIVE_GROUP_FAULT=PASS learned exact old-read EIO before PREPARED, primed CLEAN generation unchanged; full SHA preserved by original serial mount',flush=True)
                for x in (failed,ok):shutil.rmtree(x.parent)
            shutil.rmtree(ref.parent)
        print('ADAPTIVE_GROUP_FAULT_SUITE=PASS options, bounded credit/expiry, 2 stress, 2 successful power cuts, learned group old-read failure before PREPARED',flush=True);passed=True
    finally:
        if passed:shutil.rmtree(root)
        else:print('Preserved disposable failed adaptive fixture',root,flush=True)

if __name__=='__main__':main()
