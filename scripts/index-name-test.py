#!/usr/bin/env python3
"""Allocated I30 same-leaf rename/closed unlink; actual serial write faults and raw oracle."""
import pathlib,tempfile,struct,importlib.util
import run as vm
s=importlib.util.spec_from_file_location('ir',pathlib.Path(__file__).with_name('index-resize-test.py'))
ir=importlib.util.module_from_spec(s);s.loader.exec_module(ir)
ic,jt,rt,ct=ir.ic,ir.jt,ir.rt,ir.ct;B=4096
NEW='entry-015-renamed'

def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('index-name-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    assert ('JOURNAL_POWER_CUT_READY' if cut else 'INDEX_NAME_GUEST=PASS') in log.read_text()
    vm.persist(log,'index-name-'+variant)

def oracle(seed,hdr,op):
    state,kind,num,seq,par,pseq,items,old,new=hdr;rename=op=='rename'
    assert kind==(15 if rename else 16) and state in (1,2)
    parent,loc,rs,vcn,disk,*_=ic.route(seed);assert parent==par
    target,_=rt.record_loc(seed,num);dirty,_=rt.record_loc(seed,3)
    if rename:
        plan=[dirty//B*B,target//B*B,disk];ti,li=1,2
        assert ic.route(seed,NEW)[4]==disk
    else:
        bitmap=ct.bitmap_loc(seed,num);plan=[dirty//B*B,disk,target//B*B,bitmap//B*B];ti,li=2,1
    assert [x[0] for x in items]==plan
    raw=seed.read_bytes()
    for d,b in zip(plan,old):assert raw[d:d+B]==b
    r=ic.decode(old[ti][target%B:target%B+rs],b'FILE');nrec=ic.decode(new[ti][target%B:target%B+rs],b'FILE')
    assert struct.unpack_from('<HH',r,16)==(seq,1)
    data,n=rt.attr_value(r,0x80);assert r[data:data+n]==b'base'
    fn,flen=rt.attr_value(r,0x30);oldkey=bytes(r[fn:fn+flen]);assert oldkey[66:].decode('utf-16le')==ic.NAME
    if rename:
        si,_=rt.attr_value(r,0x10);nsi,_=rt.attr_value(nrec,0x10);time=struct.unpack_from('<Q',nrec,nsi+16)[0]
        key=bytearray(oldkey[:66])+NEW.encode('utf-16le');key[64]=len(NEW);struct.pack_into('<Q',key,24,time);struct.pack_into('<Q',r,si+16,time)
        a,al=next((a,l) for typ,a,l in ic.attrs(r) if typ==0x30);vo=struct.unpack_from('<H',r,a+20)[0]
        newlen=(vo+len(key)+7)//8*8;used=struct.unpack_from('<I',r,24)[0];newused=used-al+newlen;tail=bytes(r[a+al:used])
        attr=bytearray(newlen);attr[:vo]=r[a:a+vo];struct.pack_into('<I',attr,4,newlen);struct.pack_into('<I',attr,16,len(key));attr[vo:vo+len(key)]=key
        r[a:a+newlen]=attr;r[a+newlen:newused]=tail
        if newused<used:r[newused:used]=b'\0'*(used-newused)
        struct.pack_into('<I',r,24,newused)
    else:
        ns=(seq+1)&65535;ns=1 if ns in (0,65535) else ns
        struct.pack_into('<HH',r,16,ns,0);struct.pack_into('<H',r,22,0)
        exp=bytearray(old[3]);mask=1<<(num%8);assert exp[bitmap%B]&mask;exp[bitmap%B]&=~mask;assert new[3]==exp
    exp=bytearray(old[ti]);exp[target%B:target%B+rs]=rt.seal(r);assert new[ti]==exp
    leaf=ic.decode(old[li],b'INDX');assert struct.unpack_from('<Q',leaf,16)[0]==vcn
    _,used,allocated,internal,entries=ic.node_entries(leaf,24);assert not internal
    hits=[e for e in entries if e[2]==num|(seq<<48) and e[4] is not None];assert len(hits)==1
    at,l,ref,k,n,c=hits[0];assert k==oldkey
    newused=used-l;leaf[24+at:24+newused]=leaf[24+at+l:24+used];leaf[24+newused:24+used]=b'\0'*l;struct.pack_into('<I',leaf,28,newused)
    if rename:
        _,used,allocated,internal,entries=ic.node_entries(leaf,24);at=next(p for p,l,r,k,n,c in entries if n is None or n.upper()>NEW.upper())
        kl=len(key);entry_len=(16+kl+7)//8*8;assert used+entry_len<=allocated
        e=bytearray(entry_len);struct.pack_into('<QHHH',e,0,num|(seq<<48),entry_len,kl,0);e[16:16+kl]=key
        leaf[24+at+entry_len:24+used+entry_len]=leaf[24+at:24+used];leaf[24+at:24+at+entry_len]=e;struct.pack_into('<I',leaf,28,used+entry_len)
    assert new[li]==rt.seal(leaf)
    exp=bytearray(old[0]);rt.dirty(exp,dirty%B,rs);assert new[0]==exp
    print('Independent full '+op+' target MFT/FN, same-routed INDX remove'+('/insert' if rename else '/MFT bitmap')+', USA and dirty blocks verified.')
    return plan

def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='index-name-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'native-prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-create-prep',d),[seed],log,writable=True);assert 'INDEX_PREP=PASS' in log.read_text()
        original=vm.sha(seed);runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1]
        d,empty=jt.new_guest_dir(root,'journal-base',seed);ic.guest('base',empty)
        d,created=jt.new_guest_dir(root,'created',empty);ic.guest('success',created)
        d,resized=jt.new_guest_dir(root,'resize-baseline',created);ir.guest('init',resized)
        assert ic.route(resized)[4]==ic.route(resized,NEW)[4]
        assert ic.route(resized)[4]!=ic.route(resized,'entry-079-new',require_room=False)[4]
        d,clean=jt.new_guest_dir(root,'name-baseline',resized);guest('init',clean)
        baseline=jt.normalized(clean,jbase);assert jt.latest(clean,jbase)[1]==0
        for op,count in [('rename',3),('unlink',4)]:
            end={3:13,4:16}[count];prepared=2*count+1;commit=prepared+count+1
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
                assert jt.normalized(failed,jbase)==pending;src=failed
                if ordinal==commit:
                    d,interrupted=jt.new_guest_dir(root,op+'-rollback',failed)
                    guest('recovery-fail',interrupted,rt.config(d/'fault.conf',plan[2]//512),cut=True)
                    pending[plan[1]:plan[1]+B]=old[1];assert jt.normalized(interrupted,jbase)==pending;src=interrupted
                    d,torn=jt.new_guest_dir(root,op+'-torn',failed)
                    for i in range(count):
                        mixed=b''.join((old[i] if sec%2 else new[i])[sec*512:(sec+1)*512] for sec in range(8));ic.patch_at(torn,plan[i],mixed)
                    guest('old',torn);assert jt.normalized(torn,jbase)==baseline
                    print('Independent exact '+op+' torn-sector old-overlay rollback.')
                d,recovered=jt.new_guest_dir(root,op+'-recover-'+str(ordinal),src)
                guest(op+'-new' if ordinal>commit else 'old',recovered)
                assert jt.latest(recovered,jbase)[1]==0
                exp=baseline.copy()
                if ordinal>commit:
                    for i in range(1,count):exp[plan[i]:plan[i]+B]=new[i]
                assert jt.normalized(recovered,jbase)==exp
                print('Exact raw index-'+op+' rollback/finalization after write ordinal',ordinal)
        assert vm.sha(seed)==original
    print('INDEX_NAME_SUITE=PASS: all original synthetic images unchanged.')
if __name__=='__main__':main()
