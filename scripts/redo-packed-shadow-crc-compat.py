#!/usr/bin/env python3
"""Both directions of exact same-v2 checksum replay, private clones only."""
import argparse, importlib.util, os, pathlib, tempfile
import run as vm
p=pathlib.Path(__file__).with_name('redo-packed-shadow-test.py');sp=importlib.util.spec_from_file_location('shadow',p);sv=importlib.util.module_from_spec(sp);sp.loader.exec_module(sv)
BASE=pathlib.Path.home()/'projects/rust-ntfs-kernel-packed-shadow/tmp/redo-packed-shadow-delayed-suite-7gz5wc3_/fused-partial-cut/volume.img'
BASE_SHA='0bdc5f9e150a1dcb3169506373d810ff90d1b209639c30566bdbe270d435ee56'
OLD_SHA='3c794739fef7e72d330a7bd9f5e585ea35c12e95e3424d282d11ff58c7f04e82'

def main():
    p=argparse.ArgumentParser();p.add_argument('candidate_suite',type=pathlib.Path);args=p.parse_args();assert os.geteuid()!=0;os.chdir(vm.ROOT);sv.q.frag.guard();info=sv.q.source_info();module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes();assert b'RNTFS_PACKED_NATIVE_CRC32C' in mod and b'RNTFS_TEST_PACKED_SHADOW' not in mod
    old=vm.regular(vm.TMP/'packed-v2-rust-crc-control.ko');assert vm.sha(old)==OLD_SHA
    src=vm.regular(BASE);assert vm.sha(src)==BASE_SHA;root=args.candidate_suite.resolve();assert root.parent==vm.TMP.resolve() and root.name.startswith('redo-packed-shadow-delayed-suite-');candidate=vm.regular(root/'fused-partial-cut'/'volume.img');delayed=vm.regular(root/'fused-partial-cut'/'root'/'rust_ntfs.ko');assert vm.sha(delayed)==vm.sha(vm.TMP/'binaries'/'packed-shadow-delay-test-only.ko');assert b'RNTFS_PACKED_NATIVE_CRC32C' in delayed.read_bytes();cand_sha=vm.sha(candidate)
    root=pathlib.Path(tempfile.mkdtemp(prefix='redo-packed-shadow-crc-compat-suite-',dir=vm.TMP));print('CRC_COMPAT_ROOT',root,'SHA',module,flush=True)
    for tag,seed,kind,old_mod,expected_module in [('old-cut-new-recover',src,'redo-packed-shadow-recover-partial-three',None,module),('new-cut-old-recover',candidate,'redo-packed-shadow-crc-compat-old',old,OLD_SHA)]:
        raw=seed.read_bytes();t=sv.tail(raw,info[2]);assert t[1:4]==(1,8,25) and t[5]==(2,16,50);assert all(sv.check_group(info,raw,i+1,i,True) for i in range(3));sv.a.exact_data(info[1],raw,info[2],info[3],info[4]);img=sv.m2.clone(root,tag,seed);d=img.parent;archive=vm.initramfs(kind,d,old_mod);assert vm.sha(d/'root'/'rust_ntfs.ko')==expected_module;log=d/'recover.log';vm.qemu(archive,[img],log,writable=True);s=log.read_text();assert 'REDO_PACKED_GUEST=PASS' in s,s[-4000:];vm.persist(log,kind);sv.exact(info,img,sv.wanted(info,3,True),24);print(tag,'exact witness/header/postimages/native',flush=True)
    assert vm.sha(src)==BASE_SHA and vm.sha(candidate)==cand_sha and vm.sha(old)==OLD_SHA and vm.sha(vm.ROOT/'rust_ntfs.ko')==module
    print('PACKED_CRC_COMPAT=PASS',root,flush=True)
if __name__=='__main__':main()
