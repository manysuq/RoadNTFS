#!/usr/bin/env python3
"""Actual 2-link resident mutation, independent exact raw FILE/INDX root proof."""
import argparse,pathlib,tempfile,struct,os,shutil,importlib.util
import run as vm
def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
a=load('allocation-test');jt,rt,ct=a.jt,a.rt,a.ct;ms=load('metadata-fault-sweep');B=a.B
CROSS=False
def guest(mode,img,cfg=None,cut=False,allow_complete=False):
    d=img.parent;arc=vm.initramfs(("linkwc-" if CROSS else "linkw-")+mode,d);log=d/(mode+".log")
    vm.qemu(arc,[img],log,writable=True,fault_config=cfg,cut_marker="JOURNAL_POWER_CUT_READY" if cut else None,
            completed_marker="METADATA_FAULT_SWEEP_COMPLETE" if allow_complete else None)
    out=log.read_text();actual="JOURNAL_POWER_CUT_READY" in out
    if cut and not (allow_complete and "METADATA_FAULT_SWEEP_COMPLETE" in out):assert actual
    else:assert "LINKW_GUEST=PASS" in out
    vm.persist(log,('linkwc-' if CROSS else 'linkw-')+mode);return actual
def key_attrs(rec):
    out={}
    for pos,k,attr,name in a.attrs(rec):
        if k==0x30:
            n,vo=struct.unpack_from('<IH',attr,16);key=attr[vo:vo+n]
            name=key[66:].decode('utf-16le');assert name not in out
            out[name]=(pos,attr,key)
    return out
def align(x):return (x+7)//8*8
def parent_patch(rec,key,ref,remove):
    pos,attr=a.get_attr(rec,0x90,'$I30');value_len,vo=struct.unpack_from('<IH',attr,16)
    root=bytearray(attr[vo:vo+value_len]);h=root[16:];first,used,allocated=struct.unpack_from('<III',h)
    assert first==16 and used==allocated==len(h)
    at=first;where=None;terminal=None;previous=None;name=key[66:].decode('utf-16le')
    while at<used:
        r,l,kl,flags=struct.unpack_from('<QHHH',h,at);assert l>=16 and at+l<=used
        if flags==2:terminal=at;assert at+l==used;break
        assert flags==0;k=h[at+16:at+16+kl];n=k[66:].decode('utf-16le')
        assert previous is None or previous.upper()<n.upper();previous=n
        if remove and n==name:
            assert r==ref and k==key and where is None;where=(at,l)
        if not remove and where is None and n.upper()>name.upper():where=(at,0)
        if not remove:assert n.upper()!=name.upper()
        at+=l
    assert terminal is not None
    if where is None:
        assert not remove;where=(terminal,0)
    offset,length=where;delta=-length
    if remove:del root[16+offset:16+offset+length]
    else:
        length=align(16+len(key));entry=bytearray(length);struct.pack_into('<QHHH',entry,0,ref,length,len(key),0);entry[16:16+len(key)]=key
        root[16+offset:16+offset]=entry;delta=length
    struct.pack_into('<II',root,20,used+delta,allocated+delta)
    newattr=bytearray(align(vo+len(root)));newattr[:vo]=attr[:vo];newattr[vo:vo+len(root)]=root
    struct.pack_into('<I',newattr,4,len(newattr));struct.pack_into('<I',newattr,16,len(root))
    used=struct.unpack_from('<I',rec,24)[0];tail=rec[pos+len(attr):used];nu=used-len(attr)+len(newattr)
    assert nu<=len(rec); rec[pos:nu]=newattr+tail
    if nu<used:rec[nu:used]=bytes(used-nu)
    struct.pack_into('<I',rec,24,nu)
    return rt.seal(rec)
def oracle(clean,img,base,remove,slot=None):
    state,kind,num,seq,par,pseq,entries,old,new=ct.header(img,base,slot)
    assert kind==((40 if remove else 39) if CROSS else (34 if remove else 33)) and len(entries)==3 and num==rt.inode(clean,a.TARGET)
    at,rs=rt.record_loc(clean,num);dirty,_=rt.record_loc(clean,3);parent,_=rt.record_loc(clean,par)
    plan=[dirty//B*B,at//B*B,parent//B*B];assert [e[0] for e in entries]==plan
    oldrec=rt.decoded(old[1],at%B,rs);newrec=rt.decoded(new[1],at%B,rs)
    assert struct.unpack_from('<HH',oldrec,16)==(seq,2 if remove else 1);assert struct.unpack_from('<HH',newrec,16)==(seq,1 if remove else 2)
    ka,kb=key_attrs(oldrec),key_attrs(newrec);assert set(ka)==({"alloc.txt","alias.txt"} if remove else {"alloc.txt"});assert set(kb)==({"alloc.txt"} if remove else {"alloc.txt","alias.txt"})
    assert ka["alloc.txt"][1:]==kb["alloc.txt"][1:]
    key=(ka if remove else kb)["alias.txt"][2];assert struct.unpack_from('<Q',key)[0]==par|(pseq<<48)
    o,n=rt.attr_value(oldrec,0x10);nn,n2=rt.attr_value(newrec,0x10);assert o==nn and n==n2==72
    oldtimes=struct.unpack_from('<QQQQ',oldrec,o);newtimes=struct.unpack_from('<QQQQ',newrec,nn)
    assert oldtimes[:2]==newtimes[:2] and oldtimes[3]==newtimes[3] and 0<newtimes[2]<2**63
    if not remove:
        expected=bytearray(ka["alloc.txt"][2][:66])+bytearray("alias.txt".encode("utf-16le"))
        struct.pack_into('<Q',expected,0,par|(pseq<<48))
        struct.pack_into('<QQQQ',expected,8,*newtimes)
        _,size=rt.attr_value(oldrec,0x80)
        struct.pack_into('<QQ',expected,40,size,size);expected[64]=len("alias.txt");expected[65]=1
        assert expected==key

    # Independent reconstruct the precise FILE insertion/removal and monotonic instance ID.
    used=struct.unpack_from('<I',oldrec,24)[0];nextid=struct.unpack_from('<H',oldrec,40)[0]
    struct.pack_into('<Q',oldrec,o+16,newtimes[2])
    if remove:
        pos,attr,_=ka["alias.txt"];l=len(attr);oldrec[pos:used-l]=oldrec[pos+l:used];oldrec[used-l:used]=bytes(l)
        struct.pack_into('<I',oldrec,24,used-l);struct.pack_into('<H',oldrec,18,1)
    else:
        pos=ka["alloc.txt"][0]+len(ka["alloc.txt"][1])
        l=align(24+len(key));attr=bytearray(l)
        struct.pack_into('<II',attr,0,0x30,l);struct.pack_into('<H',attr,14,nextid);struct.pack_into('<IH',attr,16,len(key),24);attr[22]=1;attr[24:24+len(key)]=key
        assert attr==kb["alias.txt"][1] and pos==kb["alias.txt"][0]
        oldrec[pos+l:used+l]=oldrec[pos:used];oldrec[pos:pos+l]=attr
        struct.pack_into('<I',oldrec,24,used+l);struct.pack_into('<H',oldrec,18,2);struct.pack_into('<H',oldrec,40,nextid+1)
    want=bytearray(old[1]);want[at%B:at%B+rs]=rt.seal(oldrec);assert want==new[1]
    want=bytearray(old[2]);want[parent%B:parent%B+rs]=parent_patch(rt.decoded(old[2],parent%B,rs),key,num|(seq<<48),remove);assert want==new[2]
    want=bytearray(old[0]);rt.dirty(want,dirty%B,rs);assert want==new[0]
    print("Independent exact FILE_NAME attr, nlink, instance ID, SI ctime, I30 sorted key and dirty raw reconstruction.",flush=True)
    return state,plan,old,new
def forged_recovery(root,seed,base,remove):
    label="remove" if remove else "add"
    d,img=jt.new_guest_dir(root,"forged-"+label,seed)
    guest(label+"-fail",img,ct.ordinal_conf(d/"fault.conf",7),cut=True)
    _,img=jt.new_guest_dir(root,"forged-"+label+"-edit",img)
    state,kind,num,seq,par,pseq,entries,old,new=ct.header(img,base);assert state==1 and kind==((40 if remove else 39) if CROSS else (34 if remove else 33))
    target,rs=rt.record_loc(seed,num);at,loc=rt.attr_value(rt.decoded(new[1],target%B,rs),0x10)
    bad=bytearray(new[1]);raw_at=target%B+at;assert raw_at%512<504
    bad[raw_at]^=0x40 # dishonest creation tick, outside allowed SI ctime
    slot=jt.latest(img,base)[2];hdr_at=base+slot*B
    hdr=bytearray(img.read_bytes()[hdr_at:hdr_at+B])
    struct.pack_into('<I',hdr,128+16+12,jt.crc32c(bad))
    struct.pack_into('<I',hdr,B-4,jt.crc32c(hdr[:-4]))
    with vm.regular(img).open("r+b") as f:
        f.seek(base+(2+3+1)*B);f.write(bad)
        f.seek(hdr_at);f.write(hdr)
        f.seek(entries[1][0]);f.write(bad);f.flush();os.fsync(f.fileno())
    # Header + new data checksums now authenticate the dishonest log; exact
    # operation reconstruction must still refuse before replay.
    ct.header(img,base)
    before=vm.sha(img);guest("recovery-fail",img,cut=True);assert vm.sha(img)==before
    print(label,"CRC-consistent dishonest creation-time edit refused, whole image unchanged.",flush=True)
def other_parent_refused(root,seed,base):
    # The source parent's existing FILE_NAME index key is not a journal
    # target in a cross-directory ADD. Change only a timestamp byte in
    # that validly sealed resident I30 entry after a durable PREPARED cut.
    d,img=jt.new_guest_dir(root,"other-parent-cut",seed)
    guest("add-fail",img,ct.ordinal_conf(d/"fault.conf",7),cut=True)
    _,img=jt.new_guest_dir(root,"other-parent-mutated",img)
    state,kind,num,seq,par,pseq,entries,old,new=ct.header(img,base)
    assert state==1 and kind==39
    other=rt.inode(seed,"sandbox");at,rs=rt.record_loc(seed,other)
    assert at//B*B not in [e[0] for e in entries]
    with vm.regular(img).open("r+b") as f:
        f.seek(at);record=rt.decoded(f.read(rs),0,rs)
        pos,attr=a.get_attr(record,0x90,"$I30")
        length,vo=struct.unpack_from("<IH",attr,16)
        start=pos+vo+16
        first,used=struct.unpack_from("<II",record,start)
        entry=start+first;found=False
        while entry<start+used:
            ref,size,keylen,flags=struct.unpack_from("<QHHH",record,entry)
            assert size>=16
            if flags==2:break
            keyat=entry+16
            if ref&((1<<48)-1)==num:
                assert not found and ref>>48==seq and keylen>=68
                record[keyat+8]^=0x40;found=True
            entry+=size
        assert found
        f.seek(at);f.write(rt.seal(record));f.flush();os.fsync(f.fileno())
    # Log itself is unchanged, and the altered parent is valid at USA/
    # attribute level. Independent route/identity validation must refuse
    # BEFORE any recovery write.
    ct.header(img,base)
    before=vm.sha(img);guest("recovery-fail",img,cut=True);assert vm.sha(img)==before
    print("Cross-link recovery with corrupt untouched parent key refused, complete image unchanged.",flush=True)
def prepare_cross(root):
    d=root/'native-prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2)
    log=d/'prep.log';vm.qemu(vm.initramfs('alloc-prep-cross',d),[seed],log,writable=True);assert 'ALLOC_PREP=PASS' in log.read_text()
    before=vm.sha(seed);runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;base=runs[0][1]
    _,clean=jt.new_guest_dir(root,'init',seed);a.guest('init',clean)
    vol=a.RawVolume(clean);p=rt.inode(clean,"sandbox");q=rt.inode(clean,"linkdst");t=rt.inode(clean,a.TARGET)
    assert len({vol.location(p)//B,vol.location(q)//B,vol.location(t)//B})==3
    assert vm.sha(seed)==before and jt.latest(clean,base)[1]==0
    return clean,base
def main():
    global CROSS
    p=argparse.ArgumentParser();p.add_argument('--smoke-only',action='store_true');p.add_argument('--keep',action='store_true');p.add_argument('--cross',action='store_true');p.add_argument('--other-only',action='store_true');args=p.parse_args();CROSS=args.cross
    if os.geteuid()==0:raise RuntimeError('Never host root')
    os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);os.environ.setdefault("RNTFS_CPUSET","4-5");vm.run("make","-j2")
    root=pathlib.Path(tempfile.mkdtemp(prefix="linkw-",dir=vm.TMP));success=False
    try:
        seed,base=prepare_cross(root) if CROSS else a.prepare(root);before=vm.sha(seed)
        _,smoke=jt.new_guest_dir(root,"smoke",seed);guest("smoke",smoke)
        _,two=jt.new_guest_dir(root,"two",seed);guest("add-init",two)
        assert vm.sha(seed)==before
        if args.other_only:
            assert CROSS;other_parent_refused(root,seed,base)
        elif not args.smoke_only:
            ms.sweep(root,seed,base,"link-add",guest,"add-fail","one","two","recovery-fail",lambda img,slot=None:oracle(seed,img,base,False,slot))
            ms.sweep(root,two,base,"link-remove",guest,"remove-fail","two","one","recovery-fail",lambda img,slot=None:oracle(two,img,base,True,slot))
            forged_recovery(root,seed,base,False);forged_recovery(root,two,base,True)
            if CROSS:other_parent_refused(root,seed,base)
        print("HARDLINK_WRITE_SUITE=PASS: all original synthetic images unchanged",flush=True);success=True
    finally:
        if success and not args.keep:shutil.rmtree(root)
        else:print("Preserved synthetic fixture",root,flush=True)
if __name__=="__main__":main()
