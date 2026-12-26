#!/usr/bin/env python3
"""Actual off-lock shadow-proof cut/error/native tests, private regular images only."""
import argparse, importlib.util, os, pathlib, tempfile, re
import run as vm
p=pathlib.Path(__file__).with_name('redo-packed-shadow-test.py')
sp=importlib.util.spec_from_file_location('shadow',p);sv=importlib.util.module_from_spec(sp);sp.loader.exec_module(sv)
B=sv.B
def main():
    arg=argparse.ArgumentParser();arg.add_argument('--delayed',action='store_true');o=arg.parse_args()
    assert os.geteuid()!=0;os.chdir(vm.ROOT);sv.q.frag.guard()
    module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes()
    for mark in (b'RNTFS_TEST_EPOCH_QUEUE_DELAY',b'RNTFS_TEST_PACKED_SHADOW_ASYNC_CAPTURE',b'RNTFS_TEST_PACKED_SHADOW'):
        assert (mark in mod)==o.delayed
    prefix='redo-packed-shadow-async-'+('delayed-' if o.delayed else 'normal-')+'suite-'
    root=pathlib.Path(tempfile.mkdtemp(prefix=prefix,dir=vm.TMP));info=sv.q.source_info()
    print('SHADOW_ASYNC_ROOT',root,'SHA',module,flush=True)
    def stage(tag,mode,source=None,cut=False,fault=None):
        src=info[0] if source is None else source
        img=sv.m2.clone(root,tag,src);d=img.parent;kind='redo-packed-shadow-'+mode;log=d/(mode+'.log');cfg=None
        if fault is not None:
            cfg=d/'fault.conf';typ,pos=fault
            if typ=='flush':sv.flush_conf(cfg,pos)
            else:sv.q.e.conf(cfg,'payload',pos)
        arc=vm.initramfs(kind,d);assert vm.sha(d/'root'/'rust_ntfs.ko')==module
        vm.qemu(arc,[img],log,writable=True,cut_marker='REDO_PACKED_CUT_READY' if cut else None,fault_config=cfg)
        s=log.read_text();assert ('REDO_PACKED_CUT_READY' if cut else 'REDO_PACKED_GUEST=PASS') in s,s[-5000:];vm.persist(log,kind);return img,s
    opt,s=stage('options','async-options');sv.exact(info,opt,info[4],0)
    if not o.delayed:
        for mode,part,wide in [('async-clean',False,False),('async-clean-wide',False,True),('async-clean-partial',True,False)]:
            img,s=stage(mode,mode);sv.exact(info,img,sv.wanted(info,32,part,wide=wide),256)
            m=re.search(r'ASYNC_CAPTURES=(\d+)\s+ASYNC_RETIRES=(\d+)\s+ASYNC_FALLBACKS=(\d+)\s+ASYNC_PROOF_ACKS=(\d+)',s);assert m
            c,r,b,a=map(int,m.groups());assert c==r+b
            print(mode,'actual captured/shadow/fallback/proof ACK epochs',c,r,b,a,flush=True)
    else:
        base=info[2];tp=sv.sectors(base)
        sets=[sv.sectors(sv.pck.payload(base,9),9),sv.sectors(sv.pck.marker(base,2)),sv.sectors(sv.pck.payload(base,18),9),sv.sectors(sv.pck.marker(base,3)),tp]
        def overlap(s):
            assert 'SHADOW_ASYNC_THIRD_ACK=8' in s and 'KMSG: RNTFS_REDO_PACKED_SHADOW_ASYNC_FIRST_ACK' in s
            assert 'KMSG: RNTFS_TEST_PACKED_SHADOW_ASYNC_CAPTURE' in s
        img,s=stage('cut','async-cut',opt,True);overlap(s)
        raw=img.read_bytes();t=sv.tail(raw,base)
        assert t[1:4]==(1,8,9) and t[5]==(2,16,18) and all(sv.check_group(info,raw,i+1,i) for i in range(3))
        sv.a.exact_data(info[1],raw,base,info[3],info[4]);sv.phase_check(s,'ASYNC_TRACE',sets,[0]*5)
        rec,_=stage('cut-recover','recover-three',img);sv.exact(info,rec,sv.wanted(info,3),24)
        print('actual off-lock proof: A/B captured, C durable ACK before exact witnessed A retirement, no HOME',flush=True)
        img,s=stage('tail-fail','async-tail-fail',opt,True,('write',base//512));overlap(s)
        raw=img.read_bytes();t=sv.tail(raw,base)
        assert t[1:4]==(0,0,0) and t[5]==(0,0,0) and all(sv.check_group(info,raw,i+1,i) for i in range(3))
        sv.a.exact_data(info[1],raw,base,info[3],info[4]);sv.phase_check(s,'ASYNC_TRACE',sets,[0]*4,base//512)
        rec,_=stage('tail-fail-recover','recover-three',img);sv.exact(info,rec,sv.wanted(info,3),24)
        img,s=stage('warm','async-warm',opt,False,('flush',7));overlap(s)
        sv.exact(info,img,sv.wanted(info,3),24);sv.phase_check(s,'ASYNC_TRACE',sets,[0,0,0,0,-5]);sv.warm_trace(s)
        img,s=stage('disjoint','async-disjoint',opt);sv.exact(info,img,sv.wanted(info,4,disjoint=True),32)
        assert 'SHADOW_RETIRES=0' in s
        m=re.search(r'ASYNC_CAPTURES=(\d+)\s+ASYNC_RETIRES=(\d+)\s+ASYNC_FALLBACKS=(\d+)\s+ASYNC_PROOF_ACKS=(\d+)',s);assert m and int(m[1])>0 and int(m[2])==0 and int(m[1])==int(m[3])
        home=set()
        for p in info[3][sv.a.A][2][:16]:home|=sv.sectors(p)
        sv.phase_check(s,'DISJOINT_TRACE',sets[:2]+[home,tp],[0]*4)
        print('actual disjoint captured proof falls back to ordinary complete HOME',flush=True)
    assert vm.sha(info[0])==sv.q.SINGLE_SHA and vm.sha(vm.ROOT/'rust_ntfs.ko')==module
    print('SHADOW_ASYNC_SUITE=PASS',root,flush=True)
if __name__=='__main__':main()
