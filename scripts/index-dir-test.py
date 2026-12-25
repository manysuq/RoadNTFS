#!/usr/bin/env python3
"""Actual allocated I30 mkdir/rmdir/directory rename with independent oracle."""
import pathlib,tempfile,struct,importlib.util
import run as vm
s=importlib.util.spec_from_file_location('ic',pathlib.Path(__file__).with_name('index-create-test.py'))
ic=importlib.util.module_from_spec(s);s.loader.exec_module(ic)
jt,rt,ct=ic.jt,ic.rt,ic.ct;B=4096
NAME='entry-015-dir';NEW='entry-015-dir-renamed'
def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('index-dir-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    assert ('JOURNAL_POWER_CUT_READY' if cut else 'INDEX_DIR_GUEST=PASS') in log.read_text(),log
    vm.persist(log,'index-dir-'+variant)
def directory_record(rs,num,seq,marker,security,time,key):
    # Independent regular record constructor, then replace empty DATA
    # with a named empty resident directory index root, exact USA reseal.
    r=ic.decode(ic.make_record(rs,num,seq,marker,security,time,key),b'FILE')
    struct.pack_into('<H',r,22,3);si,_=rt.attr_value(r,0x10);struct.pack_into('<I',r,si+32,0x10000020)
    at,_=next((a,l) for t,a,l in ic.attrs(r) if t==0x80)
    r[at:]=b'\0'*(rs-at)
    a=bytearray(80);struct.pack_into('<II',a,0,0x90,80);a[9]=4;struct.pack_into('<H',a,10,24);struct.pack_into('<H',a,14,2);struct.pack_into('<IH',a,16,48,32);a[24:32]='$I30'.encode('utf-16le')
    struct.pack_into('<III',a,32,0x30,1,B);a[44]=1;struct.pack_into('<III',a,48,16,32,32);struct.pack_into('<HHH',a,72,16,0,2)
    r[at:at+80]=a;struct.pack_into('<I',r,at+80,0xffffffff);struct.pack_into('<I',r,24,at+88)
    return rt.seal(r)
def oracle(seed,hdr,op):
    state,kind,num,seq,par,pseq,items,old,new=hdr
    assert kind=={'mkdir':22,'rmdir':23,'rename':24}[op] and state in (1,2)
    parent,loc,rs,vcn,disk,*_=ic.route(seed,NAME,require_room=(op=='mkdir'));assert parent==par
    target,_=rt.record_loc(seed,num);dirty,_=rt.record_loc(seed,3)
    if op=='mkdir':
        bitmap=ct.bitmap_loc(seed,num);plan=[dirty//B*B,target//B*B,bitmap//B*B,disk];ti,li,bi=1,3,2
    elif op=='rmdir':
        bitmap=ct.bitmap_loc(seed,num);plan=[dirty//B*B,disk,target//B*B,bitmap//B*B];ti,li,bi=2,1,3
    else:
        plan=[dirty//B*B,target//B*B,disk];ti,li=1,2
        assert ic.route(seed,NEW,require_room=False)[4]==disk
    assert [x[0] for x in items]==plan
    raw=seed.read_bytes()
    for d,b in zip(plan,old):assert raw[d:d+B]==b
    nrec=ic.decode(new[ti][target%B:target%B+rs],b'FILE')
    if op=='mkdir':
        oldrec=old[ti][target%B:target%B+rs]
        if not any(oldrec):expected_seq,marker=1,1
        else:
            r=ic.decode(oldrec,b'FILE');assert not struct.unpack_from('<H',r,22)[0]&1
            expected_seq=(struct.unpack_from('<H',r,16)[0]+1)&65535;expected_seq=1 if expected_seq in (0,65535) else expected_seq;marker=struct.unpack_from('<H',r,struct.unpack_from('<H',r,4)[0])[0]
        assert seq==expected_seq
        parent_rec=ic.decode(raw[loc:loc+rs],b'FILE');assert struct.unpack_from('<H',parent_rec,16)[0]==pseq
        si=next(ic.value(parent_rec,a) for t,a,l in ic.attrs(parent_rec) if t==0x10);security=struct.unpack_from('<I',si,52)[0]
        si=next(ic.value(nrec,a) for t,a,l in ic.attrs(nrec) if t==0x10);time=struct.unpack_from('<Q',si)[0]
        key=bytearray(66+2*len(NAME));struct.pack_into('<QQQQQ',key,0,par|(pseq<<48),time,time,time,time);struct.pack_into('<I',key,56,0x10000020);key[64]=len(NAME);key[65]=1;key[66:]=NAME.encode('utf-16le')
        expected=directory_record(rs,num,seq,marker,security,time,key)
        assert [t for t,a,l in ic.attrs(nrec)]==[0x10,0x30,0x90]
    else:
        r=ic.decode(old[ti][target%B:target%B+rs],b'FILE')
        assert struct.unpack_from('<HH',r,16)==(seq,1) and struct.unpack_from('<H',r,22)[0]==3
        assert [t for t,a,l in ic.attrs(r)]==[0x10,0x30,0x90]
        rv=next(ic.value(r,a) for t,a,l in ic.attrs(r) if t==0x90);assert len(ic.node_entries(rv,16)[4])==1
        fn,flen=rt.attr_value(r,0x30);oldkey=bytes(r[fn:fn+flen]);assert oldkey[66:].decode('utf-16le')==NAME and struct.unpack_from('<I',oldkey,56)[0]==0x10000020
        if op=='rename':
            si,_=rt.attr_value(r,0x10);nsi,_=rt.attr_value(nrec,0x10);time=struct.unpack_from('<Q',nrec,nsi+16)[0]
            key=bytearray(oldkey[:66])+NEW.encode('utf-16le');key[64]=len(NEW);struct.pack_into('<Q',key,24,time);struct.pack_into('<Q',r,si+16,time)
            a,al=next((a,l) for t,a,l in ic.attrs(r) if t==0x30);vo=struct.unpack_from('<H',r,a+20)[0]
            nl=(vo+len(key)+7)//8*8;used=struct.unpack_from('<I',r,24)[0];nu=used-al+nl;tail=bytes(r[a+al:used])
            attr=bytearray(nl);attr[:vo]=r[a:a+vo];struct.pack_into('<I',attr,4,nl);struct.pack_into('<I',attr,16,len(key));attr[vo:vo+len(key)]=key
            r[a:a+nl]=attr;r[a+nl:nu]=tail
            if nu<used:r[nu:used]=b'\0'*(used-nu)
            struct.pack_into('<I',r,24,nu)
        else:
            ns=(seq+1)&65535;ns=1 if ns in (0,65535) else ns
            struct.pack_into('<HH',r,16,ns,0);struct.pack_into('<H',r,22,0)
        expected=rt.seal(r)
    exp=bytearray(old[ti]);exp[target%B:target%B+rs]=expected;assert new[ti]==exp
    if op!='rename':
        exp=bytearray(old[bi]);mask=1<<(num%8)
        if op=='mkdir':assert not exp[bitmap%B]&mask;exp[bitmap%B]|=mask
        else:assert exp[bitmap%B]&mask;exp[bitmap%B]&=~mask
        assert new[bi]==exp
    leaf=ic.decode(old[li],b'INDX');assert struct.unpack_from('<Q',leaf,16)[0]==vcn
    _,used,allocated,internal,entries=ic.node_entries(leaf,24);assert not internal
    if op!='mkdir':
        hits=[e for e in entries if e[2]==num|(seq<<48) and e[4] is not None];assert len(hits)==1
        at,l,ref,k,n,c=hits[0];assert k==oldkey
        nu=used-l;leaf[24+at:24+nu]=leaf[24+at+l:24+used];leaf[24+nu:24+used]=b'\0'*l;struct.pack_into('<I',leaf,28,nu)
    if op!='rmdir':
        name=NAME if op=='mkdir' else NEW
        _,used,allocated,internal,entries=ic.node_entries(leaf,24);at=next(p for p,l,r,k,n,c in entries if n is None or n.upper()>name.upper())
        kl=len(key);entry_len=(16+kl+7)//8*8;assert used+entry_len<=allocated
        e=bytearray(entry_len);struct.pack_into('<QHHH',e,0,num|(seq<<48),entry_len,kl,0);e[16:16+kl]=key
        leaf[24+at+entry_len:24+used+entry_len]=leaf[24+at:24+used];leaf[24+at:24+at+entry_len]=e;struct.pack_into('<I',leaf,28,used+entry_len)
    assert new[li]==rt.seal(leaf)
    exp=bytearray(old[0]);rt.dirty(exp,dirty%B,rs);assert new[0]==exp
    print('Independent exact indexed directory '+op+' FILE/SI/FN/empty I30, routed INDX, MFT allocation and dirty USA.')
    return plan
def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='index-dir-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'native-prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-create-prep',d),[seed],log,writable=True);assert 'INDEX_PREP=PASS' in log.read_text()
        original=vm.sha(seed);runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1]
        d,empty=jt.new_guest_dir(root,'journal-base',seed);guest('base',empty)
        d,succ=jt.new_guest_dir(root,'success',empty);guest('success',succ)
        d,present=jt.new_guest_dir(root,'mkdir-only',empty);guest('mkdir-only',present)
        d,nonempty=jt.new_guest_dir(root,'nonempty-prep',present);guest('nonempty-prep',nonempty)
        d,refuse=jt.new_guest_dir(root,'nonempty-refuse',nonempty);before=vm.sha(refuse);guest('nonempty-refuse',refuse);assert vm.sha(refuse)==before
        print('Nonempty directory refusal entire image and journal unchanged.')
        for op,count,oldname,newname,clean in [('mkdir',4,'empty','present',empty),('rename',3,'present','renamed',present),('rmdir',4,'present','empty',present)]:
            baseline=jt.normalized(clean,jbase);assert jt.latest(clean,jbase)[1]==0
            end=3*count+4;prepared=2*count+1;commit=prepared+count+1
            for ordinal in range(1,end+1):
                d,failed=jt.new_guest_dir(root,op+'-write-'+str(ordinal),clean);guest(op+'-fail',failed,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
                status=jt.latest(failed,jbase)[1];pending=baseline.copy()
                if ordinal<=prepared:assert status==0
                else:
                    assert status==(1 if ordinal<=commit else 2)
                    hdr=ic.header(failed,jbase);plan=oracle(clean,hdr,op);old,new=hdr[-2:]
                    applied=min(ordinal-prepared-1,count)
                    for i in range(applied):pending[plan[i]:plan[i]+B]=new[i]
                    if ordinal==end:pending[plan[0]:plan[0]+B]=old[0]
                assert jt.normalized(failed,jbase)==pending
                if ordinal==commit:
                    i=count-2
                    d,interrupted=jt.new_guest_dir(root,op+'-rollback',failed);guest('recovery-fail',interrupted,rt.config(d/'fault.conf',plan[i]//512),cut=True)
                    ep=pending.copy()
                    for k in range(i+1,count):ep[plan[k]:plan[k]+B]=old[k]
                    assert jt.normalized(interrupted,jbase)==ep
                    d,rec=jt.new_guest_dir(root,op+'-rollback-resume',interrupted);guest(oldname,rec);assert jt.normalized(rec,jbase)==baseline
                    d,torn=jt.new_guest_dir(root,op+'-torn',failed)
                    for k in range(count):
                        mixed=b''.join((old[k] if sec%2 else new[k])[sec*512:(sec+1)*512] for sec in range(8));ic.patch_at(torn,plan[k],mixed)
                    guest(oldname,torn);assert jt.normalized(torn,jbase)==baseline
                    print('Exact '+op+' mixed-sector old-overlay rollback.')
                    if op=='mkdir':
                        d,forged=jt.new_guest_dir(root,'forged-file-kind',failed);_,_,slot=jt.latest(forged,jbase);off=jbase+slot*B
                        raw=bytearray(forged.read_bytes()[off:off+B]);struct.pack_into('<I',raw,104,10);struct.pack_into('<I',raw,B-4,jt.crc32c(raw[:-4]));ic.patch_at(forged,off,raw)
                        before=vm.sha(forged);guest('recovery-refuse',forged);assert vm.sha(forged)==before
                        print('CRC-valid file-kind forgery targeting directory payload refused unchanged.')
                d,recovered=jt.new_guest_dir(root,op+'-recover-'+str(ordinal),failed)
                guest(newname if ordinal>commit else oldname,recovered)
                assert jt.latest(recovered,jbase)[1]==0
                exp=baseline.copy()
                if ordinal>commit:
                    for i in range(1,count):exp[plan[i]:plan[i]+B]=new[i]
                assert jt.normalized(recovered,jbase)==exp
                print('Exact raw index-dir '+op+' rollback/finalization after write ordinal',ordinal)
        assert vm.sha(seed)==original
    print('INDEX_DIR_SUITE=PASS')
if __name__=='__main__':main()
