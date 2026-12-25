#!/usr/bin/env python3
"""Allocated I30 resident extent/truncate; actual fault cuts, independent raw oracle."""
import pathlib,tempfile,struct,importlib.util
import run as vm
s=importlib.util.spec_from_file_location('ic',pathlib.Path(__file__).with_name('index-create-test.py'))
ic=importlib.util.module_from_spec(s);s.loader.exec_module(ic)
jt,rt,ct=ic.jt,ic.rt,ic.ct;B=4096

def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('index-resize-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    assert ('JOURNAL_POWER_CUT_READY' if cut else 'INDEX_RESIZE_GUEST=PASS') in log.read_text()
    vm.persist(log,'index-resize-'+variant)

def oracle(seed,hdr):
    state,kind,num,seq,par,pseq,entries,old,new=hdr
    assert kind==14 and len(entries)==3 and state in (1,2)
    parent,loc,rs,vcn,disk,*_=ic.route(seed);assert parent==par
    target,_=rt.record_loc(seed,num);dirty,_=rt.record_loc(seed,3)
    plan=[dirty//B*B,target//B*B,disk];assert [e[0] for e in entries]==plan
    raw=seed.read_bytes()
    for d,b in zip(plan,old):assert raw[d:d+B]==b
    r=ic.decode(old[1][target%B:target%B+rs],b'FILE');nrec=ic.decode(new[1][target%B:target%B+rs],b'FILE')
    assert struct.unpack_from('<H',r,16)[0]==seq
    si,size=rt.attr_value(r,0x10);nsi,_=rt.attr_value(nrec,0x10);time=struct.unpack_from('<Q',nrec,nsi+8)[0]
    fn,flen=rt.attr_value(r,0x30);oldkey=bytes(r[fn:fn+flen]);assert oldkey[66:].decode('utf-16le')==ic.NAME
    key=bytearray(oldkey);struct.pack_into('<QQ',key,16,time,time);struct.pack_into('<QQ',key,40,20,20)
    r[fn:fn+flen]=key;struct.pack_into('<QQ',r,si+8,time,time)
    da,al=next((a,l) for typ,a,l in ic.attrs(r) if typ==0x80);assert r[da+8]==0
    oldn,vo=struct.unpack_from('<IH',r,da+16);assert oldn==4 and r[da+vo:da+vo+4]==b'base'
    data=b'base'+b'\0'*8+b'NEWDATA!';newlen=(vo+len(data)+7)//8*8;used=struct.unpack_from('<I',r,24)[0]
    tail=bytes(r[da+al:used]);newused=used-al+newlen
    attr=bytearray(newlen);attr[:vo]=r[da:da+vo];struct.pack_into('<I',attr,4,newlen);struct.pack_into('<I',attr,16,len(data));attr[vo:vo+len(data)]=data
    r[da:da+newlen]=attr;r[da+newlen:newused]=tail;struct.pack_into('<I',r,24,newused)
    exp=bytearray(old[1]);exp[target%B:target%B+rs]=rt.seal(r);assert new[1]==exp
    leaf=ic.decode(old[2],b'INDX');assert struct.unpack_from('<Q',leaf,16)[0]==vcn
    _,_,_,internal,entries_=ic.node_entries(leaf,24);assert not internal
    hits=[e for e in entries_ if e[2]==num|(seq<<48) and e[4] is not None];assert len(hits)==1
    at,l,ref,k,n,c=hits[0];assert k==oldkey
    leaf[24+at+16:24+at+16+len(key)]=key;assert new[2]==rt.seal(leaf)
    exp=bytearray(old[0]);rt.dirty(exp,dirty%B,rs);assert new[0]==exp
    print('Independent exact growing resident DATA/zero gap, FN sizes+times, matching routed INDX duplicate key and dirty USA verified.')
    return plan

def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='index-resize-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'native-prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-create-prep',d),[seed],log,writable=True);assert 'INDEX_PREP=PASS' in log.read_text()
        original=vm.sha(seed);runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1]
        d,empty=jt.new_guest_dir(root,'journal-base',seed);ic.guest('base',empty)
        d,created=jt.new_guest_dir(root,'created',empty);ic.guest('success',created)
        d,clean=jt.new_guest_dir(root,'resize-baseline',created);guest('init',clean)
        baseline=jt.normalized(clean,jbase);assert jt.latest(clean,jbase)[1]==0
        for ordinal in range(1,14):
            d,failed=jt.new_guest_dir(root,'write-'+str(ordinal),clean);guest('fail',failed,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
            status=jt.latest(failed,jbase)[1];pending=baseline.copy()
            if ordinal<=7:assert status==0
            else:
                assert status==(1 if ordinal<=11 else 2)
                hdr=ic.header(failed,jbase);plan=oracle(clean,hdr);old,new=hdr[-2:]
                applied=min(ordinal-8,3)
                for i in range(applied):pending[plan[i]:plan[i]+B]=new[i]
                if ordinal==13:pending[plan[0]:plan[0]+B]=old[0]
            assert jt.normalized(failed,jbase)==pending;src=failed
            if ordinal==11:
                d,interrupted=jt.new_guest_dir(root,'interrupted-rollback',failed);guest('recovery-fail',interrupted,rt.config(d/'fault.conf',plan[2]//512),cut=True)
                pending[plan[1]:plan[1]+B]=old[1];assert jt.normalized(interrupted,jbase)==pending;src=interrupted
                d,torn=jt.new_guest_dir(root,'torn-sector-overlay',failed)
                for i in (0,1,2):
                    mixed=b''.join((old[i] if sec%2 else new[i])[sec*512:(sec+1)*512] for sec in range(8));ic.patch_at(torn,plan[i],mixed)
                guest('old',torn);assert jt.normalized(torn,jbase)==baseline;print('Exact resize rollback of synthetic mixed-sector torn FILE/INDX.')
            d,recovered=jt.new_guest_dir(root,'recover-'+str(ordinal),src);guest('new' if ordinal>=12 else 'old',recovered)
            assert jt.latest(recovered,jbase)[1]==0
            exp=baseline.copy()
            if ordinal>=12:
                for i in range(1,3):exp[plan[i]:plan[i]+B]=new[i]
            assert jt.normalized(recovered,jbase)==exp
            print('Exact raw index-resize rollback/finalization after write ordinal',ordinal)
        d,malformed=jt.new_guest_dir(root,'duplicate-key-mismatch',clean);raw=malformed.read_bytes();*_,disk,_,_,_=ic.route(clean)
        leaf=ic.decode(raw[disk:disk+B],b'INDX');_,_,_,_,entries=ic.node_entries(leaf,24)
        at,l,ref,key,n,c=next(e for e in entries if e[4]==ic.NAME)
        # Alter only duplicate FILE_NAME logical size, preserving valid USA,
        # indexed name and sequence, to test exact key rather than lookup.
        leaf[24+at+16+48]^=1;ic.patch_at(malformed,disk,rt.seal(leaf));before=vm.sha(malformed)
        guest('refuse',malformed);assert vm.sha(malformed)==before
        print('Mismatched duplicate key refusal: entire image/journal unchanged.')
        assert vm.sha(seed)==original
    print('INDEX_RESIZE_SUITE=PASS: original synthetic image unchanged.')
if __name__=='__main__':main()
