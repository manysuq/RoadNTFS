#!/usr/bin/env python3
"""Actual guest journal tests. Only private regular synthetic images.
QEMU is abruptly killed at a known pending recovery point, never host."""
import hashlib
import pathlib
import tempfile
import struct
import re
import run as vm

B=4096
JLEN=256*1024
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

def latest(img,base):
    raw=img.read_bytes()
    heads=[]
    for slot in (0,1):
        block=raw[base+slot*B:base+(slot+1)*B]
        if block[:8]!=b"RNTFSU01" or struct.unpack_from("<I",block,B-4)[0]!=crc32c(block[:-4]):
            continue
        version,state,generation=struct.unpack_from("<IIQ",block,8)
        assert version in (1,2,3)
        heads.append((generation,state,slot))
    assert heads
    result=max(heads)
    print("Independent header parse:",img.name,result)
    return result

def normalized(img,base):
    raw=bytearray(img.read_bytes())
    raw[base:base+JLEN]=b"\x00"*JLEN
    return raw

def payload_at(raw,runs,offset,data):
    remaining=memoryview(data)
    for logical,disk,n in runs:
        at=max(logical,offset)
        if at>=logical+n or at<offset:continue
        count=min(len(remaining),logical+n-at)
        raw[disk+at-logical:disk+at-logical+count]=remaining[:count]
        remaining=remaining[count:]
        offset+=count
        if not remaining:break
    assert not remaining

def conf(path,sector):
    vm.exclusive(path,data=(f'[inject-error]\nevent = "write_aio"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{sector}"\n').encode())
    return path

def guest(variant,disk,config=None,cut=False):
    # Every writable disposable image and its archive are in the same private
    # temp directory. Each boot gets a fresh initramfs subdirectory; move the
    # clone into it before invoking the generic guard.
    d=disk.parent
    arc=vm.initramfs("journal-"+variant,d)
    log=d/(variant+".log")
    vm.qemu(arc,[disk],log,writable=True,fault_config=config,
            cut_marker="JOURNAL_POWER_CUT_READY" if cut else None)
    if cut:
        assert "JOURNAL_POWER_CUT_READY" in log.read_text()
    else:
        assert "JOURNAL_GUEST=PASS" in log.read_text()
    vm.persist(log,"journal-"+variant)

def new_guest_dir(parent,tag,source):
    d=parent/tag;d.mkdir()
    disk=vm.clone(source,d/"volume.img")
    return d,disk

def main():
    if vm.os.geteuid()==0:raise RuntimeError("Do not run host script as root")
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError("No symlink directories")
        p.mkdir(exist_ok=True)
    vm.simple()
    vm.run("make","-j2")
    source=vm.IMAGES/"good.img";before=vm.sha(source)
    with tempfile.TemporaryDirectory(prefix="journal-suite-",dir=vm.TMP) as path:
        root=pathlib.Path(path)
        d,uninitialized=new_guest_dir(root,"uninitialized",source)
        zeros=d/"zeros.bin";vm.exclusive(zeros,data=b"\0"*JLEN)
        vm.run("ntfscp","-f",uninitialized,zeros,"/"+JNAME)
        runs=mapping(uninitialized,JNAME)
        assert len(runs)==1 and runs[0][0]==0 and runs[0][2]==JLEN
        jbase=runs[0][1]
        data_runs=mapping(uninitialized,"large.bin")
        assert data_runs[0][0]==0 and data_runs[0][2]>=3*B
        first=data_runs[0][1]
        baseline=normalized(uninitialized,jbase)
        expected=baseline.copy()
        payload_at(expected,data_runs,13,bytes((i*19+73)%251 for i in range(2*B)))
        d,clean=new_guest_dir(root,"init",uninitialized)
        guest("init",clean)
        state=latest(clean,jbase);assert state[1]==0
        assert normalized(clean,jbase)==expected
        print("Committed logged transaction has exact raw payload, no metadata mutations.")
        clean_baseline=normalized(clean,jbase)
        clean_slot=state[2]
        prep_slot=1-clean_slot
        # PREPARED header failure: no target data touched.
        # Third target block failure: first two blocks may be new, must undo.
        # CLEAN commit header failure: all targets written, must undo.
        scenarios=[("prepare",(jbase+prep_slot*B)//512,0),
                   ("target",(first+2*B)//512,2),
                   ("commit",(jbase+clean_slot*B)//512,3)]
        for label,sector,written in scenarios:
            d,failed=new_guest_dir(root,label+"-failure",clean)
            guest("fail",failed,conf(d/"fault.conf",sector),cut=True)
            st=latest(failed,jbase)
            assert st[1]==(1 if written else 0)
            partial=clean_baseline.copy()
            if written:payload_at(partial,data_runs,0,b"\xe7"*(written*B))
            assert normalized(failed,jbase)==partial
            source_for_recover=failed
            if label=="target":
                # Interrupt recovery itself at the second target block.
                d,interrupted=new_guest_dir(root,"rollback-failure",failed)
                guest("recovery-fail",interrupted,conf(d/"fault.conf",(first+B)//512),cut=True)
                assert latest(interrupted,jbase)[1]==1
                expected_partial=partial.copy()
                expected_partial[first:first+B]=clean_baseline[first:first+B]
                assert normalized(interrupted,jbase)==expected_partial
                source_for_recover=interrupted
            d,recovered=new_guest_dir(root,label+"-recovered",source_for_recover)
            guest("recover",recovered)
            assert latest(recovered,jbase)[1]==0
            assert normalized(recovered,jbase)==clean_baseline
            print("Exact whole-volume rollback after",label,"interruption.")
    assert vm.sha(source)==before
    print("JOURNAL_SUITE=PASS: all original fixtures unchanged.")

if __name__=="__main__":main()
