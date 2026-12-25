#!/usr/bin/env python3
"""Actual cross-leaf rename with independent raw FILE and both leaves."""
import pathlib,tempfile,struct,importlib.util
import run as vm
s=importlib.util.spec_from_file_location('ir',pathlib.Path(__file__).with_name('index-resize-test.py'))
ir=importlib.util.module_from_spec(s);s.loader.exec_module(ir)
ic,jt,rt,ct=ir.ic,ir.jt,ir.rt,ir.ct;B=4096
NAME='entry-015-new';NEW='entry-079-new'
def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('index-crossleaf-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    assert ('JOURNAL_POWER_CUT_READY' if cut else 'INDEX_CROSSLEAF_GUEST=PASS') in log.read_text(),log
    vm.persist(log,'index-crossleaf-'+variant)
def oracle(seed,hdr):
    state,kind,num,seq,par,pseq,items,old,new=hdr;assert kind==25 and state in (1,2)
    parent,loc,rs,svcn,src,*_=ic.route(seed,NAME,require_room=False);dp,_,_,dvcn,dest,*_=ic.route(seed,NEW);assert parent==dp==par and src!=dest and svcn!=dvcn
    target,_=rt.record_loc(seed,num);dirty,_=rt.record_loc(seed,3)
    plan=[dirty//B*B,src,target//B*B,dest];assert [x[0] for x in items]==plan
    raw=seed.read_bytes()
    for d,b in zip(plan,old):assert raw[d:d+B]==b
    r=ic.decode(old[2][target%B:target%B+rs],b'FILE');nrec=ic.decode(new[2][target%B:target%B+rs],b'FILE')
    assert struct.unpack_from('<HH',r,16)==(seq,1)
    data,n=rt.attr_value(r,0x80);assert r[data:data+n]==b'base'
    fn,flen=rt.attr_value(r,0x30);oldkey=bytes(r[fn:fn+flen]);assert oldkey[66:].decode('utf-16le')==NAME
    si,_=rt.attr_value(r,0x10);nsi,_=rt.attr_value(nrec,0x10);time=struct.unpack_from('<Q',nrec,nsi+16)[0]
    key=bytearray(oldkey[:66])+NEW.encode('utf-16le');key[64]=len(NEW);struct.pack_into('<Q',key,24,time);struct.pack_into('<Q',r,si+16,time)
    a,al=next((a,l) for t,a,l in ic.attrs(r) if t==0x30);vo=struct.unpack_from('<H',r,a+20)[0]
    nl=(vo+len(key)+7)//8*8;used=struct.unpack_from('<I',r,24)[0];nu=used-al+nl;tail=bytes(r[a+al:used])
    attr=bytearray(nl);attr[:vo]=r[a:a+vo];struct.pack_into('<I',attr,4,nl);struct.pack_into('<I',attr,16,len(key));attr[vo:vo+len(key)]=key
    r[a:a+nl]=attr;r[a+nl:nu]=tail
    if nu<used:r[nu:used]=b'\0'*(used-nu)
    struct.pack_into('<I',r,24,nu)
    exp=bytearray(old[2]);exp[target%B:target%B+rs]=rt.seal(r);assert new[2]==exp
    leaf=ic.decode(old[1],b'INDX');assert struct.unpack_from('<Q',leaf,16)[0]==svcn
    _,used,allocated,internal,entries=ic.node_entries(leaf,24);assert not internal and len(entries)>2
    hits=[e for e in entries if e[2]==num|(seq<<48) and e[4] is not None];assert len(hits)==1
    at,l,ref,k,n,c=hits[0];assert k==oldkey
    nu=used-l;leaf[24+at:24+nu]=leaf[24+at+l:24+used];leaf[24+nu:24+used]=b'\0'*l;struct.pack_into('<I',leaf,28,nu)
    assert new[1]==rt.seal(leaf)
    leaf=ic.decode(old[3],b'INDX');assert struct.unpack_from('<Q',leaf,16)[0]==dvcn
    _,used,allocated,internal,entries=ic.node_entries(leaf,24);assert not internal
    at=next(p for p,l,r,k,n,c in entries if n is None or n.upper()>NEW.upper())
    kl=len(key);entry_len=(16+kl+7)//8*8;assert used+entry_len<=allocated
    e=bytearray(entry_len);struct.pack_into('<QHHH',e,0,num|(seq<<48),entry_len,kl,0);e[16:16+kl]=key
    leaf[24+at+entry_len:24+used+entry_len]=leaf[24+at:24+used];leaf[24+at:24+at+entry_len]=e;struct.pack_into('<I',leaf,28,used+entry_len)
    assert new[3]==rt.seal(leaf)
    exp=bytearray(old[0]);rt.dirty(exp,dirty%B,rs);assert new[0]==exp
    print('Independent exact source INDX remove, target FILE rename and destination INDX insert with two independently routed VCNs.')
    return plan
def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='index-crossleaf-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'native-prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-create-prep',d),[seed],log,writable=True);assert 'INDEX_PREP=PASS' in log.read_text()
        original=vm.sha(seed);runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1]
        d,empty=jt.new_guest_dir(root,'journal-base',seed);ic.guest('base',empty)
        d,created=jt.new_guest_dir(root,'created',empty);ic.guest('success',created)
        d,clean=jt.new_guest_dir(root,'resize-baseline',created);ir.guest('init',clean)
        baseline=jt.normalized(clean,jbase);assert jt.latest(clean,jbase)[1]==0
        assert ic.route(clean,NAME,require_room=False)[4]!=ic.route(clean,NEW)[4]
        d,succ=jt.new_guest_dir(root,'success',clean);guest('success',succ)
        for ordinal in range(1,17):
            d,failed=jt.new_guest_dir(root,'write-'+str(ordinal),clean);guest('fail',failed,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
            status=jt.latest(failed,jbase)[1];pending=baseline.copy()
            if ordinal<=9:assert status==0
            else:
                assert status==(1 if ordinal<=14 else 2)
                hdr=ic.header(failed,jbase);plan=oracle(clean,hdr);old,new=hdr[-2:]
                applied=min(ordinal-10,4)
                for i in range(applied):pending[plan[i]:plan[i]+B]=new[i]
                if ordinal==16:pending[plan[0]:plan[0]+B]=old[0]
            assert jt.normalized(failed,jbase)==pending
            if ordinal==14:
                for i in (2,1):
                    d,interrupted=jt.new_guest_dir(root,'rollback-interrupt-'+str(i),failed);guest('recovery-fail',interrupted,rt.config(d/'fault.conf',plan[i]//512),cut=True)
                    ep=pending.copy()
                    for k in range(i+1,4):ep[plan[k]:plan[k]+B]=old[k]
                    assert jt.normalized(interrupted,jbase)==ep
                    d,rec=jt.new_guest_dir(root,'rollback-resume-'+str(i),interrupted);guest('old',rec);assert jt.normalized(rec,jbase)==baseline
                d,torn=jt.new_guest_dir(root,'torn',failed)
                for k in range(4):
                    mixed=b''.join((old[k] if sec%2 else new[k])[sec*512:(sec+1)*512] for sec in range(8));ic.patch_at(torn,plan[k],mixed)
                guest('old',torn);assert jt.normalized(torn,jbase)==baseline
                print('Exact cross-leaf mixed-sector old-overlay rollback.')
                d,forged=jt.new_guest_dir(root,'forged-swapped-leaf',failed);_,_,slot=jt.latest(forged,jbase);off=jbase+slot*B
                raw=bytearray(forged.read_bytes()[off:off+B]);# swap two target addresses while retaining payload checksums
                asrc,adst=struct.unpack_from('<Q',raw,144)[0],struct.unpack_from('<Q',raw,176)[0]
                struct.pack_into('<Q',raw,144,adst);struct.pack_into('<Q',raw,176,asrc);struct.pack_into('<I',raw,B-4,jt.crc32c(raw[:-4]));ic.patch_at(forged,off,raw)
                before=vm.sha(forged);guest('recovery-refuse',forged);assert vm.sha(forged)==before
                print('CRC-valid swapped-leaf target forgery refused unchanged.')
            d,recovered=jt.new_guest_dir(root,'recover-'+str(ordinal),failed)
            guest('new' if ordinal>=15 else 'old',recovered);assert jt.latest(recovered,jbase)[1]==0
            exp=baseline.copy()
            if ordinal>=15:
                for i in range(1,4):exp[plan[i]:plan[i]+B]=new[i]
            assert jt.normalized(recovered,jbase)==exp
            print('Exact raw cross-leaf rename rollback/finalization after write ordinal',ordinal)
        for tag,i in [('source-crosslink',1),('destination-crosslink',3)]:
            d,bad=jt.new_guest_dir(root,tag,clean);num=rt.inode(bad,'reserve/crosslink-src');loc,rs=rt.record_loc(bad,num);r=ic.decode(bad.read_bytes()[loc:loc+rs],b'FILE')
            a,_=next((a,l) for t,a,l in ic.attrs(r) if t==0x80);at=a+struct.unpack_from('<H',r,a+32)[0];width=r[at]>>4;length=r[at]&15
            lcn=plan[i]//B;assert length and width and lcn<1<<(width*8-1)
            r[at+1+length:at+1+length+width]=lcn.to_bytes(width,'little');ic.patch_at(bad,loc,rt.seal(r));before=vm.sha(bad)
            guest('refuse',bad);assert vm.sha(bad)==before
            print(tag,'refused; whole image and journal unchanged.')
        assert vm.sha(seed)==original
    print('INDEX_CROSSLEAF_SUITE=PASS')
if __name__=='__main__':main()
