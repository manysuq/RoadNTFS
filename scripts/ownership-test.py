#!/usr/bin/env python3
"""Exclusive ownership of all 3 mutated MFT blocks for alloc+grow.
Known regular fixture only; guest-only modules, never host root.
"""
import argparse, importlib.util, pathlib, os, shutil, tempfile
import run as vm

def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod

grow=load('grow-test');a=grow.alloc;jt,rt,ct=a.jt,a.rt,a.ct
B=a.B

def bad_claim(root,tag,seed,source,record):
    _,img=jt.new_guest_dir(root,tag,source)
    vol=a.RawVolume(seed)
    number=rt.inode(seed,'occupied.bin')
    assert number!=record
    lcn=vol.location(record)//B
    assert vol.bit(lcn)
    owners=[r for r in vol.owners() if r[3]<=lcn<r[3]+r[4]]
    assert len(owners)==1 and owners[0][0:3]==(0,0x80,'')
    where=vol.location(number);assert where//B!=lcn
    # In pending case, independent source image's populated occupied FILE
    # must not be a touched old/new journal block. The corrupting writer
    # only claims a metadata cluster, does not alter any of its contents.
    with img.open('rb') as f:f.seek(where);assert f.read(vol.rs)==vol.raw[where:where+vol.rs]
    rec=vol.record(number);off,attr=a.get_attr(rec,0x80)
    a.replace_raw_runlist(img,where,rec,off,attr,a.encode_runs([(0,lcn,1)]))
    raw=img.read_bytes()
    after=rt.decoded(raw,where,vol.rs);_,attr=a.get_attr(after,0x80)
    assert a.runlist(attr)==[(0,lcn,1)]
    assert raw[lcn*B:(lcn+1)*B]==source.read_bytes()[lcn*B:(lcn+1)*B]
    return img

def suite(root,seed,guest,kind):
    baseline=vm.sha(seed)
    target=rt.inode(seed,a.TARGET);parent=rt.inode(seed,'sandbox')
    vol=a.RawVolume(seed)
    jbase=jt.mapping(seed,jt.JNAME)[0][1]
    cases=[('dirty',3),('target',target),('parent',parent)]
    for label,record in cases:
        img=bad_claim(root,kind+'-claim-'+label,seed,seed,record)
        before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
        print(kind, label, 'MFT block crosslink refused before transaction, full image SHA unchanged.')
    d,pending=jt.new_guest_dir(root,kind+'-pending',seed)
    # PREPARED state with all target updates written and dirty still set:
    # recovery should not blindly replay a previously valid journal onto
    # an externally cross-linked MFT block.
    ordinal=17 if kind=='alloc7' else 14
    guest('fail',pending,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
    hdr=ct.header(pending,jbase);assert hdr[0]==1
    other=rt.inode(seed,'occupied.bin')
    assert vol.location(other)//B*B not in [x[0] for x in hdr[6]]
    for label,record in cases:
        img=bad_claim(root,kind+'-pending-claim-'+label,seed,pending,record)
        before=vm.sha(img);guest('recovery-refuse',img);assert vm.sha(img)==before
        print(kind, label, 'old-overlay recovery crosslink refused, full image SHA unchanged.')
    assert vm.sha(seed)==baseline

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--reuse-synthetic',action='store_true');parser.add_argument('--keep',action='store_true');opts=parser.parse_args()
    if os.geteuid()==0:raise RuntimeError('Never host root')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9')
    vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    root=pathlib.Path(tempfile.mkdtemp(prefix='ownership-suite-',dir=vm.TMP));print('Private MFT ownership suite',root,flush=True)
    passed=False
    try:
        if opts.reuse_synthetic:
            seeds=[vm.IMAGES/'alloc-baseline.img',vm.IMAGES/'alloc-promoted.img']
            assert all(p.is_file() and not p.is_symlink() for p in seeds)
            source_hashes=[vm.sha(p) for p in seeds]
            _,clean=jt.new_guest_dir(root,'resident-seed',seeds[0])
            _,promoted=jt.new_guest_dir(root,'promoted-seed',seeds[1])
            assert [vm.sha(p) for p in seeds]==source_hashes
        else:
            clean,_=a.prepare(root)
            _,promoted=jt.new_guest_dir(root,'promoted-seed',clean)
            a.guest('success',promoted);a.native_bytes(promoted,clean)
        suite(root,clean,a.guest,'alloc7')
        suite(root,promoted,grow.guest,'grow12')
        print('MFT_BLOCK_OWNERSHIP_SUITE=PASS (six preflight + six pending recovery corrupt aliases, whole images unchanged).')
        passed=True
    finally:
        if passed and not opts.keep:shutil.rmtree(root)
        else:print('Preserved disposable fixture',root,flush=True)
if __name__=='__main__':main()
