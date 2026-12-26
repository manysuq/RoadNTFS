#!/usr/bin/env python3
"""Representative legacy v2 M10 max-cut control on a new private guest image."""
import importlib.util,os,pathlib,tempfile,struct
import run as vm
def load(name):
    p=pathlib.Path(__file__).with_name(name+'.py');spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
f=load('redo-fua-test');m2=f.m2;m5=f.m5;B=m2.B
if __name__=='__main__':
    if os.geteuid()==0:raise RuntimeError('No host root tests')
    os.chdir(vm.ROOT);source=pathlib.Path('/workspace/roadntfs-home/projects/rust-ntfs-kernel-redo/tmp/redo-m2-suite-7x_9bf2w/init/volume.img');before=vm.sha(vm.regular(source));root=pathlib.Path(tempfile.mkdtemp(prefix='epoch-v2-control-',dir=vm.TMP));print('PRIVATE_V2_CONTROL',root,flush=True)
    data=m2.mapping(source,'large.bin');jr=m2.mapping(source,m2.JNAME);assert jr==[(0,jr[0][1],m2.JLEN)];base=jr[0][1];old=m2.norm(source.read_bytes(),base)
    img=m2.clone(root,'max-cut',source);f.guest('max-cut',img,True);raw=img.read_bytes();assert m2.latest(raw,base)[1]==1 and m2.marker(raw,base,2) and m2.norm(raw,base)==old
    at=base+(2+34)*B;d=raw[at:at+B];assert m2.sealed(d,b'RNTFRD02') and struct.unpack_from('<QQI',d,88)==(0,32*B,32) and d[108:128]==bytes(20)
    payload=b'\xd5'*(32*B);assert raw[at+B:at+B+32*B]==payload
    rec=m2.clone(root,'recover',img);m5.guest('recover-max',rec);want=old.copy();m2.patch(want,data,0,payload);assert m2.norm(rec.read_bytes(),base)==want and m2.latest(rec.read_bytes(),base)[1]==2 and vm.sha(source)==before
    print('EPOCH_LEGACY_V2_CONTROL=PASS',root,flush=True)
