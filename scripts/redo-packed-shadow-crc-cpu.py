#!/usr/bin/env python3
"""Separate correctness-only emulated SSE4.2 CRC path, never a timed run."""
import importlib.util,os,pathlib,tempfile
import run as vm
p=pathlib.Path(__file__).with_name('redo-packed-shadow-test.py');sp=importlib.util.spec_from_file_location('shadow',p);sv=importlib.util.module_from_spec(sp);sp.loader.exec_module(sv)

def main():
    assert os.geteuid()!=0;os.chdir(vm.ROOT);sv.q.frag.guard();info=sv.q.source_info();module=vm.sha(vm.ROOT/'rust_ntfs.ko');mod=(vm.ROOT/'rust_ntfs.ko').read_bytes();assert b'RNTFS_PACKED_NATIVE_CRC32C' in mod and b'RNTFS_TEST_PACKED_SHADOW' not in mod
    normal=vm.TMP/'native-crc-normal-suite.log';root=pathlib.Path(next(x.split()[1] for x in normal.read_text().splitlines() if x.startswith('SHADOW_ROOT ')));assert root.resolve().parent==vm.TMP.resolve() and root.name.startswith('redo-packed-shadow-normal-suite-');seed=vm.regular(root/'options'/'volume.img');seed_sha=vm.sha(seed);sv.exact(info,seed,info[4],0)
    delay=vm.regular(vm.TMP/'packed-crc-accelerated-delay.ko');assert vm.sha(delay)==vm.sha(vm.TMP/'binaries'/'packed-shadow-delay-test-only.ko');old=vm.regular(vm.TMP/'packed-v2-rust-crc-control.ko');assert vm.sha(old)=='3c794739fef7e72d330a7bd9f5e585ea35c12e95e3424d282d11ff58c7f04e82'
    root=pathlib.Path(tempfile.mkdtemp(prefix='redo-packed-shadow-crc-cpu-suite-',dir=vm.TMP));print('CRC_CPU_ROOT',root,flush=True)
    img=sv.m2.clone(root,'accelerated-cut',seed);d=img.parent;kind='redo-packed-shadow-crc-cpu-cut';arc=vm.initramfs(kind,d,delay);assert vm.sha(d/'root'/'rust_ntfs.ko')==vm.sha(delay);log=d/'cut.log';vm.qemu(arc,[img],log,writable=True,cut_marker='REDO_PACKED_CUT_READY',guest_cpu='Nehalem-v1');s=log.read_text();assert 'actual CPU-optimized CRC32C dispatch, not presumed' in s and 'SHADOW_THIRD_ACK=8' in s;saw=[x for x in s.splitlines() if 'RNTFS_PACKED_NATIVE_CRC32C flags=' in x];print(saw,flush=True);vm.persist(log,kind)
    raw=img.read_bytes();base=info[2];t=sv.tail(raw,base);assert t[1:4]==(1,8,25) and t[5]==(2,16,50);assert all(sv.check_group(info,raw,i+1,i,True) for i in range(3));sv.a.exact_data(info[1],raw,base,info[3],info[4]);sv.phase_check(s,'SHADOW_TRACE',[sv.sectors(sv.pck.payload(base,50),25),sv.sectors(base)|sv.sectors(sv.pck.marker(base,3))],[0,0])
    rec=sv.m2.clone(root,'software-recover',img);d=rec.parent;kind='redo-packed-shadow-crc-compat-old';arc=vm.initramfs(kind,d,old);log=d/'recover.log';vm.qemu(arc,[rec],log,writable=True);assert 'REDO_PACKED_GUEST=PASS' in log.read_text();vm.persist(log,kind);sv.exact(info,rec,sv.wanted(info,3,True),24);assert vm.sha(seed)==seed_sha and vm.sha(vm.ROOT/'rust_ntfs.ko')==module
    print('PACKED_CRC_CPU=PASS',root,flush=True)
if __name__=='__main__':main()
