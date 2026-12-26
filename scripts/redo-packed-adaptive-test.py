#!/usr/bin/env python3
"""Adaptive strict N queue scheduling proof, private regular QEMU guest only."""
import importlib.util,os,pathlib,re,tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
q=load('redo-packed-partial-test');B=q.B;m2=q.m2;frag=q.frag;a=q.a

def main():
    if os.geteuid()==0:raise RuntimeError('No host root tests')
    os.chdir(vm.ROOT);frag.guard();module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes();assert b'RNTFS_TEST_EPOCH_QUEUE_DELAY' not in mod and b'RNTFS_REDO_TEST_SNAPSHOT_DELAY' not in mod
    single=q.source_info();multi=q.source_info(True);root=pathlib.Path(tempfile.mkdtemp(prefix='redo-packed-adaptive-suite-',dir=vm.TMP));print('ADAPTIVE_ROOT',root,'MODULE_SHA',module,flush=True)
    def stage(tag,info):
        img=m2.clone(root,tag,info[0]);d=img.parent;kind='redo-packed-adaptive-'+tag;arc=vm.initramfs(kind,d);log=d/(tag+'.log');vm.qemu(arc,[img],log,writable=True)
        s=log.read_text();assert 'REDO_EPOCH_QUEUE_GUEST=PASS' in s,s[-3000:];vm.persist(log,kind);return img,s
    img,_=stage('options',single);q.exact(single,img,single[4],0)
    for tag,info,want,count,rounded,mult,partial,group in (
        ('adapt-serial',single,q.contents(single[4],15,n=1),16,3,False,True,False),
        ('clean',single,q.contents(single[4],15),128,3,False,True,True),
        ('aligned',single,q.contents(single[4],15,part=B,aligned=True),128,1,False,False,True),
        ('multi-clean',multi,q.contents(multi[4],15,multi=True),128,3,True,True,True),
        ('control',single,q.contents(single[4],n=2,part=17,control=True),2,1,False,True,False),
    ):
        img,s=stage(tag,info);q.exact(info,img,want,count);hist=q.stats(s,count,rounded,mult,group,partial)
        m=re.search(r'RNTFS_REDO_EPOCH_ADAPTIVE direct=(\d+) gathered=(\d+) hint=(\d+)',s);assert m,s[-1000:];direct,gather,hint=map(int,m.groups());assert direct+gather==sum(hist) and hint<=gather
        if tag=='adapt-serial':assert (direct,gather,hint)==(16,0,0) and hist==[16,0,0,0,0,0,0,0]
        if group:assert gather>0
        print('actual adaptive scheduling',tag,'direct/gather/hint',direct,gather,hint,'exact native',flush=True)
    assert vm.sha(single[0])==q.SINGLE_SHA and vm.sha(multi[0])==q.MULTI_SHA and vm.sha(vm.ROOT/'rust_ntfs.ko')==module
    print('ADAPTIVE_SUITE=PASS',root,flush=True)
if __name__=='__main__':main()
