#!/usr/bin/env python3
"""Mutual old-fixed/packed on-media format refusal, private guest fixtures only."""
import importlib.util,os,pathlib,tempfile
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
p=load('redo-packed-test');frag=p.q.frag
home=pathlib.Path.home()/'projects';nroot=home/'rust-ntfs-kernel-tailguard';sp=importlib.util.spec_from_file_location('narrow_run',nroot/'scripts/run.py');nv=importlib.util.module_from_spec(sp);sp.loader.exec_module(nv)
fixed=home/'rust-ntfs-kernel-epoch-bio-queue/tmp/redo-multibio-queue-normal-suite-3enmavyr/options/volume.img';packed=home/'rust-ntfs-kernel-packed/tmp/redo-packed-normal-suite-_v4x5qab/options/volume.img';FSHA='45677ffa6e540a985517eac0c645dab1aa9039c1a1ed9e95bf75090cb496e60b';PSHA='4b1265dcb5c4ba17bd58d59414245e9a2e95318c98ee33a5a07998ff45790ed4'
def main():
    if os.geteuid()==0:raise RuntimeError('No host root tests')
    os.chdir(vm.ROOT);frag.guard();assert vm.sha(vm.regular(fixed))==FSHA and vm.sha(vm.regular(packed))==PSHA
    normal=vm.sha(vm.ROOT/'rust_ntfs.ko');assert not any(k in (vm.ROOT/'rust_ntfs.ko').read_bytes() for k in (b'RNTFS_TEST_EPOCH_QUEUE_DELAY',b'RNTFS_REDO_TEST_SNAPSHOT_DELAY',b'RNTFS_REDO_TEST_PACKED_CAPACITY'));assert nv.sha(nv.ROOT/'rust_ntfs.ko')=='2b3b1a699beb8ad50969fbe6a114367997a9207888d7f14f86595d46a70a8b3c'
    for v,src,side in ((vm,fixed,'packed'),(nv,packed,'fixed')):
        d=pathlib.Path(tempfile.mkdtemp(prefix='redo-format-cross-'+side+'-',dir=v.TMP));img=v.clone(src,d/'volume.img');kind='redo-format-cross-'+side;arc=v.initramfs(kind,d);log=d/'guest.log';v.qemu(arc,[img],log,writable=True)
        s=log.read_text();assert 'FORMAT_CROSS_GUEST=PASS' in s and 'PASS: opposite initialized on-media format refused' in s and 'PASS: opposite nonzero anchor explicit init refused' in s;assert img.read_bytes()==src.read_bytes();print('actual',side,'binary refused opposite format and nonzero init; entire private image unchanged',d,flush=True)
    assert vm.sha(fixed)==FSHA and vm.sha(packed)==PSHA and vm.sha(vm.ROOT/'rust_ntfs.ko')==normal;print('FORMAT_CROSS_SUITE=PASS',flush=True)
if __name__=='__main__':main()
