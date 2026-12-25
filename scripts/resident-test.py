#!/usr/bin/env python3
"""Independent raw MFT USA and dirty-flag oracle + real VM resident
metadata transaction, abrupt QEMU interruption, and native remount."""
import pathlib
import tempfile
import struct
import re
import run as vm
import importlib.util
spec=importlib.util.spec_from_file_location("jt",pathlib.Path(__file__).with_name("journal-test.py"))
jt=importlib.util.module_from_spec(spec);spec.loader.exec_module(jt)
B=4096

def inode(img,name):
    text=vm.run("ntfsinfo","-F","/"+name,img,capture_output=True,text=True).stdout
    return int(re.search(r"Dumping Inode (\d+)",text)[1])

def mftmap(img):
    boot=img.open("rb").read(512)
    cluster=struct.unpack_from("<H",boot,11)[0]*boot[13]
    assert cluster==4096
    rs=struct.unpack_from("<b",boot,64)[0]
    rs=2**-rs if rs<0 else cluster*rs
    text=vm.run("ntfscluster","-I","0",img,capture_output=True,text=True).stdout
    data=text.split("0x80 - non-resident")[1].split("0xb0")[0]
    pairs=[(int(v)*cluster,int(l)*cluster,int(n)*cluster) for v,l,n in re.findall(r"^\s*(\d+)\s+(\d+)\s+(\d+)\s*$",data,re.M)]
    return rs,pairs

def record_loc(img,n):
    rs,pairs=mftmap(img);logical=n*rs
    for v,l,length in pairs:
        if v<=logical and logical+rs<=v+length:
            loc=l+logical-v
            assert loc%B+rs<=B
            return loc,rs
    raise RuntimeError("record layout")

def decoded(raw,loc,rs):
    rec=bytearray(raw[loc:loc+rs])
    assert rec[:4]==b"FILE"
    usa,num=struct.unpack_from("<HH",rec,4)
    marker=rec[usa:usa+2]
    for i in range(1,num):
        trailer=i*512-2
        assert rec[trailer:trailer+2]==marker
        rec[trailer:trailer+2]=rec[usa+2*i:usa+2*i+2]
    return rec

def attr_value(rec,typ):
    off=struct.unpack_from("<H",rec,20)[0]
    while True:
        t,l=struct.unpack_from("<II",rec,off)
        assert t!=0xffffffff and l>=24
        if t==typ and rec[off+9]==0:
            assert rec[off+8]==0
            n,p=struct.unpack_from("<IH",rec,off+16)
            return off+p,n
        off+=l

def seal(rec):
    usa,num=struct.unpack_from("<HH",rec,4)
    marker=(struct.unpack_from("<H",rec,usa)[0]+1)&0xffff
    if marker in (0,0xffff):marker=1
    marker=struct.pack("<H",marker)
    for i in range(1,num):
        trailer=i*512-2
        rec[usa+2*i:usa+2*i+2]=rec[trailer:trailer+2]
        rec[trailer:trailer+2]=marker
    rec[usa:usa+2]=marker
    return rec

def patch_resident(raw,loc,rs,off,data):
    r=decoded(raw,loc,rs);at,n=attr_value(r,0x80)
    assert off+len(data)<=n
    r[at+off:at+off+len(data)]=data
    raw[loc:loc+rs]=seal(r)

def dirty(raw,loc,rs):
    r=decoded(raw,loc,rs);at,n=attr_value(r,0x70);assert n>=12 and r[at+8:at+12]==b"\x03\x01\0\0"
    r[at+10]=1
    raw[loc:loc+rs]=seal(r)

def state(img,base):
    generation,status,slot=jt.latest(img,base)
    raw=img.read_bytes()
    kind=struct.unpack_from("<I",raw,base+slot*B+104)[0]
    print("Independent metadata journal state",generation,status,kind,slot)
    return generation,status,slot,kind

def config(path,sector,ordinal=None):
    text='[inject-error]\nevent = "write_aio"\nerrno = "5"\nonce = "on"\nimmediately = "on"\n'
    text+=f'sector = "{sector}"\n'
    if ordinal is not None:
        text+=f'state = "{ordinal}"\n'
        for i in range(1,ordinal):
            text+=f'\n[set-state]\nevent = "write_aio"\nstate = "{i}"\nnew_state = "{i+1}"\n'
    vm.exclusive(path,data=text.encode())
    return path

def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs("resident-"+variant,d);log=d/(variant+".log")
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker="JOURNAL_POWER_CUT_READY" if cut else None)
    if cut:assert "JOURNAL_POWER_CUT_READY" in log.read_text()
    else:assert "RESIDENT_GUEST=PASS" in log.read_text()
    vm.persist(log,"resident-"+variant)

def main():
    if vm.os.geteuid()==0:raise RuntimeError("Do not run host script as root")
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError("No symlink directories")
        p.mkdir(exist_ok=True)
    vm.simple();vm.run("make","-j2")
    source=vm.IMAGES/"good.img";before=vm.sha(source)
    with tempfile.TemporaryDirectory(prefix="resident-suite-",dir=vm.TMP) as path:
        root=pathlib.Path(path);d,seed=jt.new_guest_dir(root,"uninitialized",source)
        tiny=d/"tiny";vm.exclusive(tiny,data=b"anchor")
        # Give the journal anchor a distinct physical MFT block.
        for n in range(8):vm.run("ntfscp","-f",seed,tiny,f"/filler-{n}")
        zeros=d/"zeros.bin";vm.exclusive(zeros,data=b"\0"*jt.JLEN)
        vm.run("ntfscp","-f",seed,zeros,"/"+jt.JNAME)
        runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN
        jbase=runs[0][1]
        target,rs=record_loc(seed,inode(seed,"hello.txt"))
        dirtyloc,_=record_loc(seed,3)
        anchor,_=record_loc(seed,inode(seed,jt.JNAME))
        tb=target//B*B;db=dirtyloc//B*B
        assert tb!=anchor//B*B and tb!=db
        baseline=jt.normalized(seed,jbase)
        expected=baseline.copy();patch_resident(expected,target,rs,6,b"TEST")
        d,clean=jt.new_guest_dir(root,"init",seed);guest("init",clean)
        st=state(clean,jbase);assert st[1]==0
        assert jt.normalized(clean,jbase)==expected
        print("Exact independent resident MFT and USA oracle; dirty block restored.")
        clean_baseline=jt.normalized(clean,jbase)
        dirty_only=clean_baseline.copy();dirty(dirty_only,dirtyloc,rs)
        dirty_new=dirty_only.copy();patch_resident(dirty_new,target,rs,0,b"ABCDE")
        clean_new=clean_baseline.copy();patch_resident(clean_new,target,rs,0,b"ABCDE")
        prep_slot=1-st[2];commit_slot=st[2]
        scenarios=[
            ("dirty-write",db//512,None,1,clean_baseline,False),
            ("target",tb//512,None,1,dirty_only,False),
            ("commit",(jbase+commit_slot*B)//512,None,1,dirty_new,False),
            # Old block payload writes x2, PREPARED, dirty, target,
            # COMMITTED, restore dirty, CLEAN. Fault second dirty write
            # or second header-slot write, not the earlier same sector.
            ("dirty-clear",db//512,7,2,dirty_new,True),
            ("clean-header",(jbase+prep_slot*B)//512,8,2,clean_new,True),
        ]
        for label,sector,ordinal,expected_state,pending,committed in scenarios:
            d,failed=jt.new_guest_dir(root,label+"-failure",clean)
            guest("fail",failed,config(d/"fault.conf",sector,ordinal),cut=True)
            stf=state(failed,jbase);assert stf[1]==expected_state and stf[3]==2
            assert jt.normalized(failed,jbase)==pending,"Pending raw image mismatch "+label
            # Independently inspect dirty flag; no mount of pending image.
            rec=decoded(failed.read_bytes(),dirtyloc,rs)
            at,_=attr_value(rec,0x70)
            flags=struct.unpack_from("<H",rec,at+10)[0]
            want_dirty=pending in (dirty_only,dirty_new)
            assert bool(flags&1)==want_dirty
            # ntfsinfo without force refuses native access to the dirty
            # synthetic volume. Independent raw oracle still checks flag.
            info=vm.sp.run(["ntfsinfo","-m",str(failed)],capture_output=True,text=True)
            if want_dirty:
                print("Independent NTFS volume dirty flag set; ntfsinfo rc=",info.returncode)
            else:
                assert info.returncode==0
                print("Independent NTFS volume clean flag confirmed.")
            src=failed
            if label=="commit":
                d,interrupted=jt.new_guest_dir(root,"rollback-failure",failed)
                guest("recovery-fail",interrupted,config(d/"fault.conf",tb//512),cut=True)
                assert state(interrupted,jbase)[1]==1
                assert jt.normalized(interrupted,jbase)==pending
                src=interrupted
            d,recovered=jt.new_guest_dir(root,label+"-recover",src)
            guest("recover-new" if committed else "recover-old",recovered)
            assert state(recovered,jbase)[1]==0
            assert jt.normalized(recovered,jbase)==(clean_new if committed else clean_baseline)
            print("Exact metadata rollback/finalization after",label,"interruption.")
    assert vm.sha(source)==before
    print("RESIDENT_SUITE=PASS: original synthetic seed unchanged.")
if __name__=="__main__":main()
