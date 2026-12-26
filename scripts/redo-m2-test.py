#!/usr/bin/env python3
"""Experimental redo DATA M2, private regular images, no host mounts."""
import hashlib
import pathlib
import tempfile
import struct
import re
import os
import run as vm

B=4096
SLOTS=8
SLOT_BLOCKS=34
JLEN=(2+SLOTS*SLOT_BLOCKS)*B
JNAME=".rustntfs-journal"
def mapping(img,name):
    text=vm.run("ntfscluster","-F","/"+name,img,capture_output=True,text=True).stdout
    return [(int(v)*B,int(l)*B,int(n)*B) for v,l,n in re.findall(r"^\s*(\d+)\s+(\d+)\s+(\d+)\s*$",text,re.M)]
def crc32c(buf):
    crc=0xffffffff
    for b in buf:
        crc^=b
        for _ in range(8):
            crc=(crc>>1)^(0x82f63b78 if crc&1 else 0)
    return crc^0xffffffff
def sealed(b,magic):
    return len(b)==B and b[:8]==magic and struct.unpack_from("<I",b,B-4)[0]==crc32c(b[:-4])
def latest(raw,base):
    heads=[]
    for i in (0,1):
        block=raw[base+i*B:base+(i+1)*B]
        if sealed(block,b"RNTFSR02"):
            heads.append((*struct.unpack_from("<QQ",block,64),i))
    assert heads
    return max(heads)
def marker(raw,base,seq):
    slot=(seq-1)%SLOTS
    at=base+(2+slot*SLOT_BLOCKS+1+32)*B
    block=raw[at:at+B]
    return sealed(block,b"RNTFRC02") and struct.unpack_from("<Q",block,64)[0]==seq
def norm(raw,base):
    result=bytearray(raw);result[base:base+JLEN]=b"\0"*JLEN
    return result
def patch(raw,runs,offset,data):
    remaining=memoryview(data)
    for logical,disk,n in runs:
        at=max(logical,offset)
        if at>=logical+n or at<offset:continue
        count=min(len(remaining),logical+n-at)
        raw[disk+at-logical:disk+at-logical+count]=remaining[:count]
        remaining=remaining[count:];offset+=count
        if not remaining:break
    assert not remaining
def clone(root,tag,source):
    d=root/tag;d.mkdir()
    return vm.clone(source,d/"volume.img")
def guest(kind,img,config=None,cut=False):
    d=img.parent;arc=vm.initramfs("redo-m2-"+kind,d);log=d/(kind+".log")
    vm.qemu(arc,[img],log,writable=True,fault_config=config,
            cut_marker="REDO_M2_POWER_CUT_READY" if cut else None)
    if cut:assert "REDO_M2_POWER_CUT_READY" in log.read_text()
    else:assert "REDO_M2_GUEST=PASS" in log.read_text(),log.read_text()[-4000:]
    vm.persist(log,"redo-m2-"+kind)
def conf(path,off):
    return vm.exclusive(path,data=(f'[inject-error]\nevent = "write_aio"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{off//512}"\n').encode())
def main():
    if os.geteuid()==0:raise RuntimeError("No host root tests")
    os.chdir(vm.ROOT)
    source=vm.IMAGES/"good.img";before=vm.sha(source)
    vm.TMP.mkdir(exist_ok=True)
    # Retain this private directory and all logs on failure; only regular
    # clone images inside this checkout can be attached by guarded vm.qemu.
    root=pathlib.Path(tempfile.mkdtemp(prefix="redo-m2-suite-",dir=vm.TMP))
    print("Private suite:",root,flush=True)
    seed=clone(root,"seed",source)
    zero=seed.parent/"zeros.bin";vm.exclusive(zero,data=b"\0"*JLEN)
    vm.run("ntfscp","-f",seed,zero,"/"+JNAME)
    runs=mapping(seed,JNAME);assert len(runs)==1 and runs[0][0]==0 and runs[0][2]==JLEN,runs
    base=runs[0][1]
    data=mapping(seed,"large.bin");assert data[0][0]==0 and data[0][2]>=3*B
    first=data[0][1]
    old=norm(seed.read_bytes(),base)
    initialized=old.copy();patch(initialized,data,13,bytes((i*19+73)%251 for i in range(2*B)))
    clean=clone(root,"init",seed);guest("init",clean)
    raw=clean.read_bytes();assert norm(raw,base)==initialized
    generation,retired,tail_slot=latest(raw,base);assert retired==1
    print("M2 normal commit: raw exact, retired",retired,"generation",generation,flush=True)
    new=initialized.copy();patch(new,data,0,b"\xe7"*(3*B))
    for label,off in (("payload",base+(3+SLOT_BLOCKS)*B),
                      ("marker",base+(2+SLOT_BLOCKS+33)*B),
                      ("home",first),
                      ("tail",base+(1-tail_slot)*B)):
        failed=clone(root,label+"-failure",clean)
        fault=failed.parent/"fault.conf";conf(fault,off)
        guest("fail",failed,fault,True)
        raw=failed.read_bytes();tg,tr,ts=latest(raw,base)
        valid=marker(raw,base,2) or tr>=2
        if not valid:
            assert norm(raw,base)==initialized,"home changed before durable marker"
        else:
            actual=norm(raw,base)
            # Failed checkpoint may have any target subset; no other raw
            # bytes differ. Final recovery validates whole exact image below.
            partial=initialized.copy()
            for at in (first,first+B,first+2*B):
                assert actual[at:at+B] in (initialized[at:at+B],new[at:at+B])
                partial[at:at+B]=actual[at:at+B]
            assert actual==partial
        recovered=clone(root,label+"-recovered",failed)
        guest("recover-new" if valid else "recover-old",recovered)
        raw=recovered.read_bytes()
        assert norm(raw,base)==(new if valid else initialized)
        assert latest(raw,base)[1]==(2 if valid else 1)
        print("M2 ordinary cut",label,"durable marker",valid,"exact recovered raw home",flush=True)
    assert vm.sha(source)==before
    print("REDO_M2_SUITE=PASS",flush=True)
if __name__=="__main__":main()
