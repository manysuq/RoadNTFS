#!/usr/bin/env python3
"""Actual strict staged-data interlocks, bulk allocation and allocated hardlinks.
Only isolated regular synthetic NTFS images; authenticate actual log, reconstruct
whole normalized raw volume and check stock ntfs3/read-only native tools.
"""
import argparse, pathlib, tempfile, os
import run as vm
from importlib.util import spec_from_file_location,module_from_spec
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');sp=spec_from_file_location(name,p);m=module_from_spec(sp);sp.loader.exec_module(m);return m
later=load('staginglater-test');plus=later.plus;bulk=load('bulk-test');nl=load('nrlink-test');a,jt,rt,ct=plus.a,plus.jt,plus.rt,plus.ct;B=4096
T=a.TARGET

def guest(fixture,mode,img,cfg=None,writable=True):
    d=img.parent;kind=f'stagingfinal2-{fixture}-{mode}';log=d/(mode+'.log');cut=not mode.startswith(('verify-','recover-'))
    vm.qemu(vm.initramfs(kind,d),[img],log,writable=writable,fault_config=cfg,cut_marker='STAGINGFINAL2_POWER_CUT_READY' if cut else None)
    t=log.read_text();assert ('STAGINGFINAL2_POWER_CUT_READY' if cut else 'STAGINGFINAL2_GUEST=PASS') in t
    vm.persist(log,kind)

def check_bytes(path,img,data):
    assert vm.run('ntfscat',img,'/'+path,capture_output=True).stdout==data,path

def successful(root,seed,base,fixture,mode,target,kind,oracle,wide,expected_bytes,alias=None,dest=None):
    sha=vm.sha(seed);oldstate=jt.latest(seed,base);assert oldstate[1]==0;runs=jt.mapping(seed,target)
    with tempfile.TemporaryDirectory(prefix=f'{fixture}-{mode}-',dir=root) as p:
        case=pathlib.Path(p);_,img=jt.new_guest_dir(case,'run',seed);guest(fixture,mode,img)
        state=jt.latest(img,base);assert state[1]==0 and state[0]==oldstate[0]+5,(fixture,mode,state,oldstate)
        slot=1-state[2];hdr=ct.header(img,base,slot);assert hdr[0]==2 and hdr[1]==kind
        view=plus.patch_view(case,seed,runs,wide);plan=oracle(view,img,base,hdr,slot);old,new=hdr[-2:];viewraw=view.read_bytes()
        for loc,block in zip(plan,old):assert viewraw[loc:loc+B]==block
        expected=jt.normalized(seed,base);plus.patched(expected,runs,wide)
        for loc,block in zip(plan[1:],new[1:]):expected[loc:loc+B]=block
        assert jt.normalized(img,base)==expected,(fixture,mode)
        h=vm.sha(img);_,copy=jt.new_guest_dir(case,'native',img);guest(fixture,'verify-'+mode,copy,writable=False)
        check_bytes(target,copy,expected_bytes)
        if alias is not None:check_bytes(alias,copy,expected_bytes);assert rt.inode(copy,target)==rt.inode(copy,alias)
        assert vm.sha(copy)==h==vm.sha(img)
        if dest is not None:
            _,saved=jt.new_guest_dir(dest,'bulk-grown',img);assert vm.sha(saved)==h
        print(f'STAGINGFINAL2 {fixture} {mode} kind {kind}: exact raw old/new CRC, prior data + metadata, native full data and inode identity',flush=True)
    assert vm.sha(seed)==sha
    if dest is not None:return saved

def fault(root,seed,base,fixture,mode,target,wide):
    previous=later.guest
    try:
        later.guest=lambda name,img,cfg=None,writable=True:guest(fixture,name,img,cfg,writable)
        later.failed_drain(root,seed,base,mode+'-fail',target,mode,wide)
        print(f'STAGINGFINAL2 {fixture} {mode} blocked by actual prior DATA target EIO, no metadata publication',flush=True)
    finally:later.guest=previous

def noop(root,seed,fixture,mode):
    sha=vm.sha(seed)
    with tempfile.TemporaryDirectory(prefix=f'{fixture}-{mode}-',dir=root) as p:
        _,img=jt.new_guest_dir(pathlib.Path(p),'run',seed);guest(fixture,mode,img);assert vm.sha(img)==sha==vm.sha(seed)
    print(f'STAGINGFINAL2 {fixture} {mode}: early unsupported/no-op operations with pending stage entirely byte-identical',flush=True)

def data_after(seed,target,wide):
    result=bytearray(vm.run('ntfscat',seed,'/'+target,capture_output=True).stdout)
    for off,b in plus.patches(wide):result[off:off+len(b)]=b
    return bytes(result)

def bulk_cases(root):
    clean,base=a.prepare(root);_,seed1=jt.new_guest_dir(root,'seed1',clean);a.guest('success',seed1);a.native_bytes(seed1,clean)
    _,seed2=jt.new_guest_dir(root,'seed2',seed1);bulk.two.guest('success',seed2);bulk.two.success(seed1,seed2,'success')
    _,forward=jt.new_guest_dir(root,'forward-prep',seed2);bulk.many.guest('prep-forward',forward);_,seed3=jt.new_guest_dir(root,'seed3',forward);bulk.many.guest('forward',seed3);bulk.many.success(forward,seed3,2,'forward')
    _,back=jt.new_guest_dir(root,'back-prep',seed3);bulk.many.guest('prep-back',back);_,seed4=jt.new_guest_dir(root,'seed4',back);bulk.many.guest('back',seed4);bulk.many.success(back,seed4,3,'back')
    v=a.RawVolume(seed4);disks,size,runs=bulk.mapped.mapping_info(v,rt.inode(seed4,T),4);assert len(runs)>=2 and size==len(bulk.original(4)),(disks,runs,size)
    seed=bulk.stale_seed(root,'stale4-12',seed4,4,12);print('STAGINGFINAL2 fragmented old 4-cluster physical mapping:',disks,flush=True)
    expected,size=bulk.expected(4,12,'pwrite');expected=bytearray(expected)
    for off,b in plus.patches(True):expected[off:off+len(b)]=b
    grown=successful(root,seed,base,'bulk4','bulk',T,46,lambda s,i,b,h,k:bulk.oracle(s,i,b,h,4,12,slot=k,prior_patches=plus.patches(True)),True,bytes(expected[:size]),dest=root)
    fault(root,seed,base,'bulk4','bulk',T,True)
    noop(root,grown,'bulk12','noop-wide')

def links_cases(root,fixture,n,cross,native=False):
    nl.CROSS,nl.NATIVE,nl.CLUSTERS=cross,native,n
    seed,base=nl.prepare(root);sha=vm.sha(seed);target=nl.target();alias=('linkdst' if cross else 'sandbox')+'/alias.txt';wide=n>1
    add_kind,remove_kind=(51,52) if cross else (49,50)
    def oracle(remove,s,i,b,h,k):return nl.oracle(s,i,b,remove,slot=k)[1]
    successful(root,seed,base,fixture,'add',target,add_kind,lambda s,i,b,h,k:oracle(False,s,i,b,h,k),wide,data_after(seed,target,wide),alias=alias)
    _,linked=jt.new_guest_dir(root,'linked',seed);nl.guest('add-init',linked)
    assert rt.inode(linked,target)==rt.inode(linked,alias)
    successful(root,linked,base,fixture,'remove',target,remove_kind,lambda s,i,b,h,k:oracle(True,s,i,b,h,k),wide,data_after(linked,target,wide))
    if fixture in ('link2','cross4'):
        fault(root,seed,base,fixture,'add',target,wide)
        fault(root,linked,base,fixture,'remove',target,wide)
    noop(root,linked,fixture,'noop-linked')
    assert vm.sha(seed)==sha

def main():
    p=argparse.ArgumentParser();p.add_argument('--group',choices=('all','bulk','links'),default='all');opts=p.parse_args()
    if os.geteuid()==0:raise RuntimeError('No host root')
    os.chdir(vm.ROOT)
    for d in (vm.TMP,vm.IMAGES):
        if d.is_symlink():raise RuntimeError('no symlink')
        d.mkdir(exist_ok=True)
    vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='stagingfinal2-',dir=vm.TMP) as path:
        root=pathlib.Path(path)
        if opts.group in ('all','bulk'):
            d=root/'bulk';d.mkdir();bulk_cases(d)
        if opts.group in ('all','links'):
            for fixture,n,cross,native in (('link1',1,False,False),('link2',2,False,False),('cross4',4,True,False),('native2',2,False,True),('crossnative2',2,True,True)):
                d=root/fixture;d.mkdir();links_cases(d,fixture,n,cross,native)
    print('STAGINGFINAL2_SUITE=PASS',opts.group,'all originals unchanged',flush=True)
if __name__=='__main__':main()
