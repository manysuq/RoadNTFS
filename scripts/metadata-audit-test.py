#!/usr/bin/env python3
"""Independent full-image refusal for generic journal metadata ownership.
All volumes made by mkntfs and purpose-built QEMU fixture only.
"""
import argparse, importlib.util, pathlib, os, shutil, tempfile, struct
import run as vm

def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
a=load('allocation-test')
jt,rt,ct=a.jt,a.rt,a.ct
ms=load('metadata-fault-sweep')
B=a.B

def guest(mode,img,cfg=None):
    d=img.parent;arc=vm.initramfs("audit-"+mode,d);log=d/(mode+".log")
    before=vm.sha(img)
    try:
        vm.qemu(arc,[img],log,writable=True,fault_config=cfg,cut_marker="JOURNAL_POWER_CUT_READY" if cfg else None)
    except RuntimeError as err:
        # One observed TCG guest scheduler int3 before userspace/module load.
        # Treat ONLY this stock boot fault as a retry, with image exact and
        # original log retained. Never retry a module panic as success.
        out=log.read_text()
        if ("Guest kernel error" not in str(err) or "enqueue_task_fair" not in out
                or "Not tainted" not in out or "PASS: devtmpfs" in out
                or "Modules linked in:" not in out or vm.sha(img)!=before):
            raise
        vm.persist(log,'audit-stock-boot-fault')
        log=d/(mode+"-retry.log")
        print("Stock scheduler exception BEFORE guest PID1 or module load; image unchanged; retrying same VM fixture once.",flush=True)
        vm.qemu(arc,[img],log,writable=True,fault_config=cfg,cut_marker="JOURNAL_POWER_CUT_READY" if cfg else None)
    if cfg:assert "JOURNAL_POWER_CUT_READY" in log.read_text()
    else:assert "AUDIT_GUEST=PASS" in log.read_text()
    vm.persist(log,'audit-'+mode)

def claim(img,seed,lcn):
    vol=a.RawVolume(seed)
    number=rt.inode(seed,"occupied.bin");where=vol.location(number)
    assert lcn!=where//B and vol.bit(lcn)
    owners=[r for r in vol.owners() if r[3]<=lcn<r[3]+r[4]]
    assert len(owners)==1 and owners[0][0] in (0,6),owners
    assert img.read_bytes()[where:where+vol.rs]==vol.raw[where:where+vol.rs]
    rec=vol.record(number);off,attr=a.get_attr(rec,0x80)
    a.replace_raw_runlist(img,where,rec,off,attr,a.encode_runs([(0,lcn,1)]))
    _,attr=a.get_attr(rt.decoded(img.read_bytes(),where,vol.rs),0x80)
    assert a.runlist(attr)==[(0,lcn,1)]

def clear_bit(img,off,bit):
    with vm.regular(img).open('r+b') as f:
        f.seek(off);old=f.read(1)[0];assert old&(1<<bit)
        f.seek(off);f.write(bytes([old&~(1<<bit)]));f.flush();os.fsync(f.fileno())

def matrix(root,seed,source,mode,pending=False):
    vol=a.RawVolume(seed)
    charge={"MFT-DATA":vol.location(3)//B,"MFT-bitmap":vol.mftbits[0][1],"volume-bitmap":vol.bits[0][1]}
    for label,lcn in charge.items():
        _,img=jt.new_guest_dir(root,mode+"-alias-"+label,source)
        claim(img,seed,lcn);before=vm.sha(img);guest(mode,img);assert vm.sha(img)==before
        print(mode,label,"crosslinked exclusive metadata range refused; whole image incl journal unchanged.",flush=True)
    if not pending:
        for label,lcn in charge.items():
            _,img=jt.new_guest_dir(root,mode+"-clear-"+label,source)
            clear_bit(img,vol.bit_location(lcn),lcn%8);before=vm.sha(img);guest(mode,img);assert vm.sha(img)==before
            print(mode,label,"clear native allocation bit refused; whole image unchanged.",flush=True)
        number=rt.inode(seed,"occupied.bin")
        _,img=jt.new_guest_dir(root,mode+"-clear-active",source)
        clear_bit(img,a.stream_location(vol.mftbits,number//8),number%8)
        before=vm.sha(img);guest(mode,img);assert vm.sha(img)==before
        print(mode,"active FILE with clear MFT bit refused; whole image unchanged.",flush=True)

def sibling_matrix(root,seed,source,mode,pending=False):
    vol=a.RawVolume(seed)
    # Pick initialized FREE non-first record in a raw 4KiB group. It has a
    # valid FILE signature and USA, so a grouped audit must decode it even
    # though its MFT allocation bit is clear. Exclude all journal overlays
    # in recovery, plus anchor and target groups in clean checks.
    raw=vol.raw
    forbidden={vol.location(3)//B,vol.location(rt.inode(seed,jt.JNAME))//B}
    if pending:
        hdr=ct.header(source,jt.mapping(seed,jt.JNAME)[0][1]);forbidden.update(x[0]//B for x in hdr[6])
    candidates=[]
    for n in range(24,vol.n):
        at=vol.location(n);bit_at=a.stream_location(vol.mftbits,n//8)
        if at%B==0 or at//B in forbidden or raw[at:at+4]!=b'FILE':continue
        rec=vol.record(n);used=bool(raw[bit_at]&(1<<(n%8)))
        assert used==bool(struct.unpack_from('<H',rec,22)[0]&1)
        if not used:candidates.append((n,at,bit_at,rec))
    assert candidates,'Need actual initialized free record inside grouped block'
    n,at,bit_at,rec=candidates[-1]
    for label in ('free-bit-set','free-bad-usa','free-active-record'):
        _,img=jt.new_guest_dir(root,mode+"-sibling-"+label,source)
        if label=='free-bit-set':
            value=img.read_bytes()[bit_at];assert not value&(1<<(n%8));a.write_patch(img,bit_at,bytes([value|(1<<(n%8))]))
        elif label=='free-bad-usa':
            value=img.read_bytes()[at+510];a.write_patch(img,at+510,bytes([value^1]))
        else:
            record=bytearray(rec);flags=struct.unpack_from('<H',record,22)[0];struct.pack_into('<H',record,22,flags|1);a.write_patch(img,at,rt.seal(record))
        before=vm.sha(img);guest(mode,img);assert vm.sha(img)==before
        print(mode,label,'initialized sibling record',n,'offset',at%B,'refused exact image.',flush=True)

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--keep",action="store_true");parser.add_argument("--siblings-only",action="store_true");args=parser.parse_args()
    if os.geteuid()==0:raise RuntimeError("Never run as host root")
    os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True)
    os.environ.setdefault("RNTFS_CPUSET","4-5");vm.run("make","-j2")
    root=pathlib.Path(tempfile.mkdtemp(prefix="metadata-audit-",dir=vm.TMP));success=False
    try:
        clean,jbase=a.prepare(root)
        pristine=root/"native-prep"/"volume.img"
        hashes=[vm.sha(pristine),vm.sha(clean)]
        assert pristine.read_bytes()[jbase:jbase+2*B]==bytes(2*B)
        if not args.siblings_only:matrix(root,pristine,pristine,"init-refuse")
        sibling_matrix(root,pristine,pristine,"init-refuse")
        if not args.siblings_only:matrix(root,clean,clean,"clean-refuse")
        sibling_matrix(root,clean,clean,"clean-refuse")
        d,pending=jt.new_guest_dir(root,"create-pending",clean)
        guest("cut-create",pending,ct.ordinal_conf(d/"fault.conf",8))
        hdr=ct.header(pending,jbase);assert hdr[0:2]==(1,3)
        plan=[x[0] for x in hdr[6]];old,new=hdr[7:9]
        assert a.RawVolume(clean).location(rt.inode(clean,"occupied.bin"))//B*B not in plan
        baseline=jt.normalized(clean,jbase)
        ms.classify_image(jt.normalized(pending,jbase),baseline,plan,old,new,False)
        if not args.siblings_only:matrix(root,clean,pending,"recovery-refuse",pending=True)
        sibling_matrix(root,clean,pending,"recovery-refuse",pending=True)
        _,mixed=jt.new_guest_dir(root,"mixed",pending)
        ms.write_blocks(mixed,plan,[new[0],ms.torn(old[1],new[1]),*new[2:]])
        guest("recover-old",mixed);assert jt.normalized(mixed,jbase)==baseline
        print("Generic kind3 engineered torn FILE and new MFT allocation bitmap: validated old overlay recovered EXACT normalized volume.",flush=True)
        assert [vm.sha(pristine),vm.sha(clean)]==hashes
        count=9 if args.siblings_only else 26
        print(f"METADATA_AUDIT_GUEST_SUITE=PASS: {count} malicious images refused SHA-identically, actual pending/torn positive recovery.",flush=True)
        success=True
    finally:
        if success and not args.keep:shutil.rmtree(root)
        else:print("Preserved synthetic test fixtures",root,flush=True)
if __name__=="__main__":main()
