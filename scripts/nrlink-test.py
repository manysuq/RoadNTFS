#!/usr/bin/env python3
"""Actual bounded nonresident hardlinks on private NTFS images."""
import argparse,pathlib,tempfile,struct,os,importlib.util
import run as vm
def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
a=load('allocation-test');jt,rt,ct=a.jt,a.rt,a.ct;lh=load('hardlink-write-test');ms=load('metadata-fault-sweep');two=load('two-test');B=4096
CROSS=False;NATIVE=False;CLUSTERS=2
def target():return 'sandbox/native.bin' if NATIVE else a.TARGET
def name():return target().split('/')[-1]
def guest(mode,img,cfg=None,cut=False,allow_complete=False):
    d=img.parent;kind='nrlink-'+(f'c{CLUSTERS}-' if CLUSTERS!=2 else '')+('native-' if NATIVE else '')+('cross-' if CROSS else '')+mode
    log=d/(mode+'.log');vm.qemu(vm.initramfs(kind,d),[img],log,writable=True,fault_config=cfg,
        cut_marker='JOURNAL_POWER_CUT_READY' if cut else None,completed_marker='METADATA_FAULT_SWEEP_COMPLETE' if allow_complete else None)
    out=log.read_text();actual='JOURNAL_POWER_CUT_READY' in out
    if cut and not (allow_complete and 'METADATA_FAULT_SWEEP_COMPLETE' in out):assert actual
    else:assert 'NRLINK_GUEST=PASS' in out
    vm.persist(log,kind);return actual
def oracle(clean,img,base,remove,slot=None):
    state,kind,num,seq,par,pseq,entries,old,new=ct.header(img,base,slot)
    assert kind==((52 if remove else 51) if CROSS else (50 if remove else 49)) and len(entries)==3 and num==rt.inode(clean,target())
    at,rs=rt.record_loc(clean,num);dirty,_=rt.record_loc(clean,3);parent,_=rt.record_loc(clean,par)
    plan=[dirty//B*B,at//B*B,parent//B*B];assert [e[0] for e in entries]==plan
    oldrec=rt.decoded(old[1],at%B,rs);newrec=rt.decoded(new[1],at%B,rs)
    assert struct.unpack_from('<HH',oldrec,16)==(seq,2 if remove else 1);assert struct.unpack_from('<HH',newrec,16)==(seq,1 if remove else 2)
    ka,kb=lh.key_attrs(oldrec),lh.key_attrs(newrec);src=name()
    assert set(ka)==({src,"alias.txt"} if remove else {src});assert set(kb)==({src} if remove else {src,"alias.txt"})
    assert ka[src][1:]==kb[src][1:]
    key=(ka if remove else kb)["alias.txt"][2];assert struct.unpack_from('<Q',key)[0]==par|(pseq<<48)
    data0=a.get_attr(oldrec,0x80)[1];data1=a.get_attr(newrec,0x80)[1];assert data0==data1 and data0[8]==1
    allocated,size,initialized=struct.unpack_from('<QQQ',data0,40);assert allocated==CLUSTERS*4096 and initialized==size
    if NATIVE:
        for t in (0xd0,0xe0):assert a.get_attr(oldrec,t)[1]==a.get_attr(newrec,t)[1]
    o,n=rt.attr_value(oldrec,0x10);nn,n2=rt.attr_value(newrec,0x10);assert o==nn and n==n2==72
    oldtimes=struct.unpack_from('<QQQQ',oldrec,o);newtimes=struct.unpack_from('<QQQQ',newrec,nn)
    assert oldtimes[:2]==newtimes[:2] and oldtimes[3]==newtimes[3] and 0<newtimes[2]<2**63
    if not remove:
        expected=bytearray(ka[src][2][:66])+bytearray("alias.txt".encode("utf-16le"))
        struct.pack_into('<Q',expected,0,par|(pseq<<48));struct.pack_into('<QQQQ',expected,8,*newtimes)
        struct.pack_into('<QQ',expected,40,allocated,size);expected[64]=len("alias.txt");expected[65]=1;assert expected==key
    used=struct.unpack_from('<I',oldrec,24)[0];nextid=struct.unpack_from('<H',oldrec,40)[0]
    struct.pack_into('<Q',oldrec,o+16,newtimes[2])
    if remove:
        pos,attr,_=ka["alias.txt"];l=len(attr);oldrec[pos:used-l]=oldrec[pos+l:used];oldrec[used-l:used]=bytes(l)
        struct.pack_into('<I',oldrec,24,used-l);struct.pack_into('<H',oldrec,18,1)
    else:
        pos=ka[src][0]+len(ka[src][1]);l=lh.align(24+len(key));attr=bytearray(l)
        struct.pack_into('<II',attr,0,0x30,l);struct.pack_into('<H',attr,14,nextid);struct.pack_into('<IH',attr,16,len(key),24);attr[22]=1;attr[24:24+len(key)]=key
        assert attr==kb["alias.txt"][1] and pos==kb["alias.txt"][0]
        oldrec[pos+l:used+l]=oldrec[pos:used];oldrec[pos:pos+l]=attr
        struct.pack_into('<I',oldrec,24,used+l);struct.pack_into('<H',oldrec,18,2);struct.pack_into('<H',oldrec,40,nextid+1)
    want=bytearray(old[1]);want[at%B:at%B+rs]=rt.seal(oldrec);assert want==new[1]
    want=bytearray(old[2]);want[parent%B:parent%B+rs]=lh.parent_patch(rt.decoded(old[2],parent%B,rs),key,num|(seq<<48),remove);assert want==new[2]
    want=bytearray(old[0]);rt.dirty(want,dirty%B,rs);assert want==new[0]
    print('Independent exact nonresident FILE_NAME/I30, identical full DATA runs and native EA when present, no bitmap writes.',flush=True)
    return state,plan,old,new
def prepare(root):
    if not NATIVE:
        clean,base=lh.prepare_cross(root)
        _,promoted=jt.new_guest_dir(root,'promoted',clean);a.guest('success',promoted)
        if CLUSTERS==1:return promoted,base
        _,mapped=jt.new_guest_dir(root,'mapped',promoted);two.guest('success',mapped)
        if CLUSTERS==4:
            _,large=jt.new_guest_dir(root,'large',mapped);guest('prep',large);return large,base
        return mapped,base
    d=root/'native-prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2)
    log=d/'prep.log';vm.qemu(vm.initramfs('alloc-prep-nrlink-native',d),[seed],log,writable=True);assert 'ALLOC_PREP=PASS' in log.read_text()
    before=vm.sha(seed);runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;base=runs[0][1]
    _,clean=jt.new_guest_dir(root,'init',seed);guest('init',clean)
    vol=a.RawVolume(clean);p=rt.inode(clean,"sandbox");q=rt.inode(clean,"linkdst");t=rt.inode(clean,target())
    assert len({vol.location(p)//B,vol.location(q)//B,vol.location(t)//B})==3
    assert vm.sha(seed)==before and jt.latest(clean,base)[1]==0
    return clean,base
def owner_refusal(root,seed):
    vol=a.RawVolume(seed);num=rt.inode(seed,target());rec=vol.record(num);data=a.get_attr(rec,0x80)[1];lcn=a.runlist(data)[0][1];assert lcn is not None
    other=rt.inode(seed,'occupied.bin');r=vol.record(other);off,attr=a.get_attr(r,0x80)
    _,bad=jt.new_guest_dir(root,'bad-owner',seed)
    a.replace_raw_runlist(bad,vol.location(other),r,off,attr,a.encode_runs([(0,lcn,1)]))
    before=vm.sha(bad);guest('refuse',bad);assert vm.sha(bad)==before
    print('Crosslinked physical file cluster refused byte-identically.',flush=True)
def recovery_refusals(root,seed,base):
    # Physical log payload coalescing differs between native and Rust
    # allocated layouts. Select a genuinely PREPARED actual cut rather
    # than assuming a fixed write ordinal for every image geometry.
    for ordinal in range(1,16):
        d,img=jt.new_guest_dir(root,f'pending-owner-{ordinal}',seed)
        guest('add-fail',img,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True,allow_complete=True)
        if jt.latest(img,base)[1]==1:break
        import shutil;shutil.rmtree(d)
    else:raise AssertionError('No actual PREPARED cut found')
    state,plan,old,new=oracle(seed,img,base,False);assert state==1
    vol=a.RawVolume(seed);num=rt.inode(seed,target());rec=vol.record(num);data=a.get_attr(rec,0x80)[1]
    lcn=a.runlist(data)[0][1];other=rt.inode(seed,'occupied.bin');r=vol.record(other);off,attr=a.get_attr(r,0x80)
    assert vol.location(other)//B*B not in plan
    _,bad=jt.new_guest_dir(root,'pending-owner-alias',img)
    a.replace_raw_runlist(bad,vol.location(other),r,off,attr,a.encode_runs([(0,lcn,1)]))
    before=vm.sha(bad);guest('recovery-fail',bad,cut=True);assert vm.sha(bad)==before
    print('Pending exact log with corrupt external physical owner refused before any replay, SHA identical.',flush=True)
    # Forge a CRC-consistent new FILE DATA size. Preserve the old bytes
    # and old map, authenticate the bad new picture and current target.
    _,bad=jt.new_guest_dir(root,'forged-map',img)
    at,rs=rt.record_loc(seed,num);rec=rt.decoded(new[1],at%B,rs)
    pos,attr=a.get_attr(rec,0x80);alloc=struct.unpack_from('<Q',attr,40)[0]
    struct.pack_into('<Q',rec,pos+40,alloc+B)
    changed=bytearray(new[1]);changed[at%B:at%B+rs]=rt.seal(rec)
    slot=jt.latest(bad,base)[2];hdr_at=base+slot*B
    hdr=bytearray(bad.read_bytes()[hdr_at:hdr_at+B]);struct.pack_into('<I',hdr,128+16+12,jt.crc32c(changed));struct.pack_into('<I',hdr,B-4,jt.crc32c(hdr[:-4]))
    with vm.regular(bad).open('r+b') as f:
        f.seek(base+(2+3+1)*B);f.write(changed);f.seek(hdr_at);f.write(hdr);f.seek(plan[1]);f.write(changed);f.flush();os.fsync(f.fileno())
    ct.header(bad,base)
    before=vm.sha(bad);guest('recovery-fail',bad,cut=True);assert vm.sha(bad)==before
    print('CRC-consistent dishonest DATA allocation size refused SHA-identically.',flush=True)
def main():
    global CROSS,NATIVE,CLUSTERS
    p=argparse.ArgumentParser();p.add_argument('--cross',action='store_true');p.add_argument('--native',action='store_true');p.add_argument('--smoke-only',action='store_true');p.add_argument('--refusals-only',action='store_true');p.add_argument('--clusters',type=int,choices=(1,2,4),default=2);args=p.parse_args();CROSS=args.cross;NATIVE=args.native;CLUSTERS=args.clusters
    assert not NATIVE or CLUSTERS==2
    if os.geteuid()==0:raise RuntimeError('Never host root')
    os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='nrlink-',dir=vm.TMP) as path:
        root=pathlib.Path(path);seed,base=prepare(root);before=vm.sha(seed)
        if args.refusals_only:
            owner_refusal(root,seed);recovery_refusals(root,seed,base)
        else:
            _,smoke=jt.new_guest_dir(root,'smoke',seed);guest('smoke',smoke);assert vm.sha(seed)==before
        if not args.smoke_only and not args.refusals_only:
            _,linked=jt.new_guest_dir(root,'linked',seed);guest('add-init',linked)
            ms.sweep(root,seed,base,'nrlink-add',guest,'add-fail','one','two','recovery-fail',lambda img,slot=None:oracle(seed,img,base,False,slot))
            ms.sweep(root,linked,base,'nrlink-remove',guest,'remove-fail','two','one','recovery-fail',lambda img,slot=None:oracle(linked,img,base,True,slot))
            owner_refusal(root,seed)
            recovery_refusals(root,seed,base)
        assert vm.sha(seed)==before
        print('NRLINK_SUITE=PASS: all original synthetic images unchanged.')
if __name__=='__main__':main()
