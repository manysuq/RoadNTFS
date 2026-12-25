#!/usr/bin/env python3
"""Resident internal I30 separator file size/time and bounded rename oracle."""
import pathlib,tempfile,struct,importlib.util
import run as vm
s=importlib.util.spec_from_file_location('ic',pathlib.Path(__file__).with_name('index-create-test.py'))
ic=importlib.util.module_from_spec(s);s.loader.exec_module(ic)
jt,rt,ct=ic.jt,ic.rt,ic.ct;B=4096
NAME='item-18.txt';NEW='item-18-extra.txt'
ic.DIR='sandbox'
def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('index-separator-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    assert ('JOURNAL_POWER_CUT_READY' if cut else 'INDEX_SEPARATOR_GUEST=PASS') in log.read_text(),log
    vm.persist(log,'index-separator-'+variant)
def replace_attr(r,a,al,value):
    ru=struct.unpack_from('<I',r,24)[0];vo=struct.unpack_from('<H',r,a+20)[0]
    nl=(vo+len(value)+7)//8*8;nu=ru-al+nl;tail=bytes(r[a+al:ru]);attr=bytearray(nl)
    attr[:vo]=r[a:a+vo];struct.pack_into('<I',attr,4,nl);struct.pack_into('<I',attr,16,len(value));attr[vo:vo+len(value)]=value
    r[a:a+nl]=attr;r[a+nl:nu]=tail
    if nu<ru:r[nu:ru]=b'\0'*(ru-nu)
    struct.pack_into('<I',r,24,nu)
def get_root(img):
    parent=rt.inode(img,'sandbox');loc,rs=rt.record_loc(img,parent);r=ic.decode(img.read_bytes()[loc:loc+rs],b'FILE')
    a,al=next((a,l) for t,a,l in ic.attrs(r) if t==0x90);root=ic.value(r,a)
    f,u,alloc,internal,entries=ic.node_entries(root,16);assert internal and len(entries)==2 and entries[0][4]==NAME
    return parent,loc,rs,r,a,al,root,entries
def oracle(seed,hdr,op):
    state,kind,num,seq,par,pseq,items,old,new=hdr;rename=op=='rename'
    assert kind==(28 if rename else 27) and state in (1,2)
    parent,loc,rs,pr,a,al,root,entries=get_root(seed);assert parent==par
    target,_=rt.record_loc(seed,num);dirty,_=rt.record_loc(seed,3)
    plan=[dirty//B*B,target//B*B,loc//B*B];assert [x[0] for x in items]==plan
    raw=seed.read_bytes()
    for d,b in zip(plan,old):assert raw[d:d+B]==b
    r=ic.decode(old[1][target%B:target%B+rs],b'FILE');nrec=ic.decode(new[1][target%B:target%B+rs],b'FILE')
    assert struct.unpack_from('<HH',r,16)==(seq,1)
    si,_=rt.attr_value(r,0x10);nsi,_=rt.attr_value(nrec,0x10)
    fn,flen=rt.attr_value(r,0x30);oldkey=bytes(r[fn:fn+flen]);assert oldkey[66:].decode('utf-16le')==NAME
    data,n=rt.attr_value(r,0x80);assert r[data:data+n]==b'base'
    if rename:
        time=struct.unpack_from('<Q',nrec,nsi+16)[0]
        key=bytearray(oldkey[:66])+NEW.encode('utf-16le');key[64]=len(NEW);struct.pack_into('<Q',key,24,time);struct.pack_into('<Q',r,si+16,time)
        at,l=next((a,l) for t,a,l in ic.attrs(r) if t==0x30);replace_attr(r,at,l,key)
    else:
        time=struct.unpack_from('<Q',nrec,nsi+8)[0];key=bytearray(oldkey)
        struct.pack_into('<QQ',key,16,time,time);struct.pack_into('<QQ',key,40,20,20)
        r[fn:fn+flen]=key;struct.pack_into('<QQ',r,si+8,time,time)
        at,l=next((a,l) for t,a,l in ic.attrs(r) if t==0x80);replace_attr(r,at,l,b'base'+b'\0'*8+b'NEWDATA!')
    exp=bytearray(old[1]);exp[target%B:target%B+rs]=rt.seal(r);assert new[1]==exp
    at,l,ref,k,n,c=entries[0];assert ref==num|(seq<<48) and k==oldkey and c is not None
    if rename:
        # Independent exact root record key resize preserving its child pointer.
        node=bytearray(root);absolute=16+at;nl=(16+len(key)+7)//8*8+8
        entry=bytearray(nl);entry[:16]=node[absolute:absolute+16];struct.pack_into('<HHH',entry,8,nl,len(key),1);entry[16:16+len(key)]=key;struct.pack_into('<Q',entry,nl-8,c)
        node[absolute:absolute+l]=entry;used=struct.unpack_from('<I',node,20)[0];struct.pack_into('<II',node,20,used-l+nl,used-l+nl)
        replace_attr(pr,a,al,node)
    else:
        vo=struct.unpack_from('<H',pr,a+20)[0];pr[a+vo+16+at+16:a+vo+16+at+16+len(key)]=key
    exp=bytearray(old[2]);exp[loc%B:loc%B+rs]=rt.seal(pr);assert new[2]==exp
    exp=bytearray(old[0]);rt.dirty(exp,dirty%B,rs);assert new[0]==exp
    print('Independent exact internal root separator '+op+' target FILE+SI/FN+DATA, duplicate root key and unchanged child VCN, dirty USA.')
    return plan
def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='index-separator-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'native-prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-split-prep',d),[seed],log,writable=True);assert 'SPLIT_PREP=PASS' in log.read_text()
        original=vm.sha(seed);runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1]
        d,clean=jt.new_guest_dir(root,'journal-base',seed);guest('base',clean);baseline=jt.normalized(clean,jbase);assert jt.latest(clean,jbase)[1]==0
        get_root(clean)
        d,succ=jt.new_guest_dir(root,'success',clean);guest('success',succ)
        d,refuse=jt.new_guest_dir(root,'boundary-refuse',clean);before=vm.sha(refuse);guest('boundary-refuse',refuse);assert vm.sha(refuse)==before
        print('Below predecessor, above successor, and open separator deletion all refused unchanged.')
        d,bad=jt.new_guest_dir(root,'key-refuse',clean);p,loc,rs,r,a,al,node,entries=get_root(bad)
        vo=struct.unpack_from('<H',r,a+20)[0];pos=a+vo+16+entries[0][0]+16+48;r[pos]^=1
        ic.patch_at(bad,loc,rt.seal(r));before=vm.sha(bad);guest('key-refuse',bad);assert vm.sha(bad)==before
        print('Mismatched duplicate separator FILE_NAME refuses resize/rename, entire image unchanged.')
        for op,newname in [('resize','grown'),('rename','renamed')]:
            for ordinal in range(1,14):
                d,failed=jt.new_guest_dir(root,op+'-write-'+str(ordinal),clean);guest(op+'-fail',failed,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
                status=jt.latest(failed,jbase)[1];pending=baseline.copy()
                if ordinal<=7:assert status==0
                else:
                    assert status==(1 if ordinal<=11 else 2)
                    hdr=ic.header(failed,jbase);plan=oracle(clean,hdr,op);old,new=hdr[-2:]
                    applied=min(ordinal-8,3)
                    for i in range(applied):pending[plan[i]:plan[i]+B]=new[i]
                    if ordinal==13:pending[plan[0]:plan[0]+B]=old[0]
                assert jt.normalized(failed,jbase)==pending
                if ordinal==11:
                    d,interrupted=jt.new_guest_dir(root,op+'-rollback',failed);guest('recovery-fail',interrupted,rt.config(d/'fault.conf',plan[1]//512),cut=True)
                    ep=pending.copy();ep[plan[2]:plan[2]+B]=old[2];assert jt.normalized(interrupted,jbase)==ep
                    d,rec=jt.new_guest_dir(root,op+'-rollback-resume',interrupted);guest('old',rec);assert jt.normalized(rec,jbase)==baseline
                    d,torn=jt.new_guest_dir(root,op+'-torn',failed)
                    for k in range(3):
                        mixed=b''.join((old[k] if sec%2 else new[k])[sec*512:(sec+1)*512] for sec in range(8));ic.patch_at(torn,plan[k],mixed)
                    guest('old',torn);assert jt.normalized(torn,jbase)==baseline;print('Exact separator '+op+' mixed-sector old-overlay rollback.')
                    d,forged=jt.new_guest_dir(root,op+'-forged-leaf-target',failed);_,_,slot=jt.latest(forged,jbase);off=jbase+slot*B
                    raw=bytearray(forged.read_bytes()[off:off+B]);disk=ic.route(clean,'item-00.txt',require_room=False)[4]
                    struct.pack_into('<Q',raw,160,disk);struct.pack_into('<I',raw,B-4,jt.crc32c(raw[:-4]));ic.patch_at(forged,off,raw)
                    before=vm.sha(forged);guest('recovery-refuse',forged);assert vm.sha(forged)==before
                    print('CRC-valid forged separator physical leaf target refused unchanged.')
                d,recovered=jt.new_guest_dir(root,op+'-recover-'+str(ordinal),failed);guest(newname if ordinal>=12 else 'old',recovered)
                assert jt.latest(recovered,jbase)[1]==0
                exp=baseline.copy()
                if ordinal>=12:
                    for i in range(1,3):exp[plan[i]:plan[i]+B]=new[i]
                assert jt.normalized(recovered,jbase)==exp
                print('Exact raw separator '+op+' rollback/finalization after write ordinal',ordinal)
        assert vm.sha(seed)==original
    print('INDEX_SEPARATOR_SUITE=PASS')
if __name__=='__main__':main()
