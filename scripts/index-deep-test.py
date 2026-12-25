#!/usr/bin/env python3
"""Real multi-level native I30 routing and stack-safe recovery verification."""
import pathlib,tempfile,importlib.util
import run as vm
s=importlib.util.spec_from_file_location('ic',pathlib.Path(__file__).with_name('index-create-test.py'));ic=importlib.util.module_from_spec(s);s.loader.exec_module(ic)
jt,ct=ic.jt,ic.ct;B=4096

def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('index-deep-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    assert ('JOURNAL_POWER_CUT_READY' if cut else 'INDEX_CREATE_GUEST=PASS') in log.read_text()
    vm.persist(log,'index-deep-'+variant)

def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='index-deep-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'native-prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,128*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-deep-prep',d),[seed],log,writable=True);assert 'INDEX_PREP=PASS' in log.read_text();vm.persist(log,'index-deep-prep')
        before=vm.sha(seed);runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1]
        # Prove this fixture actually enters at least two allocated INDX
        # levels, rather than relying on nominal file count.
        ic.route(seed,min_depth=2);print('Independent native I30 path has at least two allocated INDX levels.')
        d,clean=jt.new_guest_dir(root,'base',seed);guest('base',clean);baseline=jt.normalized(clean,jbase)
        d,success=jt.new_guest_dir(root,'success',clean);guest('success',success)
        h=ic.header(success,jbase,previous=True);plan=ic.oracle(clean,h);new=h[-1];expected=baseline.copy()
        for i in range(1,4):expected[plan[i]:plan[i]+B]=new[i]
        assert jt.normalized(success,jbase)==expected
        # Stack guard previously failed during recovery on even one INDX
        # level. Force actual pending and committed recovery on deeper tree.
        for ordinal in (10,14,16):
            d,img=jt.new_guest_dir(root,'fail-'+str(ordinal),clean);guest('fail',img,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
            h=ic.header(img,jbase);plan=ic.oracle(clean,h);old,new=h[-2:]
            d,out=jt.new_guest_dir(root,'recover-'+str(ordinal),img);guest('new' if ordinal==16 else 'old',out)
            exp=baseline.copy()
            if ordinal==16:
                for i in range(1,4):exp[plan[i]:plan[i]+B]=new[i]
            assert jt.normalized(out,jbase)==exp
            print('Actual deep-tree stack-safe recovery and raw/native oracle PASS at ordinal',ordinal)
        assert vm.sha(seed)==before
    print('INDEX_DEEP_SUITE=PASS: native multi-level tree, all original images unchanged.')
if __name__=='__main__':main()
