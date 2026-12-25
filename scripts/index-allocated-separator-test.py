#!/usr/bin/env python3
"""Allocated internal I30 separator file size/time and bounded rename oracle."""
import pathlib,tempfile,struct,importlib.util
import run as vm
s=importlib.util.spec_from_file_location('ic',pathlib.Path(__file__).with_name('index-create-test.py'))
ic=importlib.util.module_from_spec(s);s.loader.exec_module(ic)
jt,rt,ct=ic.jt,ic.rt,ic.ct;B=4096
NAME='item-017.txt';NEW='item-017-extra.txt'
ic.DIR='sandbox'
dspec=importlib.util.spec_from_file_location('dg',pathlib.Path(__file__).with_name('index-deepgrow-test.py'))
dg=importlib.util.module_from_spec(dspec);dspec.loader.exec_module(dg)
def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('index-allocated-separator-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    assert ('JOURNAL_POWER_CUT_READY' if cut else 'INDEX_ALLOCATED_SEPARATOR_GUEST=PASS') in log.read_text(),log
    vm.persist(log,'index-allocated-separator-'+variant)
def replace_attr(r,a,al,value):
    ru=struct.unpack_from('<I',r,24)[0];vo=struct.unpack_from('<H',r,a+20)[0]
    nl=(vo+len(value)+7)//8*8;nu=ru-al+nl;tail=bytes(r[a+al:ru]);attr=bytearray(nl)
    attr[:vo]=r[a:a+vo];struct.pack_into('<I',attr,4,nl);struct.pack_into('<I',attr,16,len(value));attr[vo:vo+len(value)]=value
    r[a:a+nl]=attr;r[a+nl:nu]=tail
    if nu<ru:r[nu:ru]=b'\0'*(ru-nu)
    struct.pack_into('<I',r,24,nu)
def get_internal(img):
    raw,parent,loc,rs,r,a,al,root,bm,runs,disk=dg.decode_tree(img)
    _,_,_,internal,entries=ic.node_entries(root,16);assert internal and len(entries)==1
    vcn=entries[0][5];phys=disk(vcn);node=ic.decode(raw[phys:phys+B],b'INDX')
    assert struct.unpack_from('<Q',node,16)[0]==vcn
    _,_,_,internal,entries=ic.node_entries(node,24);assert internal and len(entries)>1
    hit=next(e for e in entries if e[4]==NAME)
    return parent,loc,rs,phys,node,hit
def oracle(seed,hdr,op):
    state,kind,num,seq,par,pseq,items,old,new=hdr;rename=op=='rename'
    assert kind==(38 if rename else 37) and state in (1,2)
    parent,loc,rs,phys,node,hit=get_internal(seed);assert parent==par
    target,_=rt.record_loc(seed,num);dirty,_=rt.record_loc(seed,3)
    plan=[dirty//B*B,target//B*B,phys];assert [x[0] for x in items]==plan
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
    at,l,ref,k,n,c=hit;assert ref==num|(seq<<48) and k==oldkey and c is not None
    absolute=24+at
    if rename:
        nl=(16+len(key)+7)//8*8+8;used=struct.unpack_from('<I',node,28)[0];nu=used-l+nl
        entry=bytearray(nl);entry[:16]=node[absolute:absolute+16];struct.pack_into('<HHH',entry,8,nl,len(key),1);entry[16:16+len(key)]=key;struct.pack_into('<Q',entry,nl-8,c)
        node[absolute+nl:24+nu]=node[absolute+l:24+used];node[absolute:absolute+nl]=entry
        if nu<used:node[24+nu:24+used]=b'\0'*(used-nu)
        struct.pack_into('<I',node,28,nu)
    else:
        node[absolute+16:absolute+16+len(key)]=key
    assert new[2]==rt.seal(node)
    exp=bytearray(old[0]);rt.dirty(exp,dirty%B,rs);assert new[0]==exp
    print('Independent exact allocated internal separator '+op+' target FILE+SI/FN+DATA, duplicate internal key and unchanged child VCN, dirty USA.')
    return plan
def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='index-allocated-separator-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'native-prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-split-prep',d),[seed],log,writable=True);assert 'SPLIT_PREP=PASS' in log.read_text()
        original=vm.sha(seed);runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1]
        d,clean=jt.new_guest_dir(root,'journal-base',seed);guest('base',clean);baseline=jt.normalized(clean,jbase);assert jt.latest(clean,jbase)[1]==0
        get_internal(clean)
        d,succ=jt.new_guest_dir(root,'success',clean);guest('success',succ)
        d,refuse=jt.new_guest_dir(root,'boundary-refuse',clean);before=vm.sha(refuse);guest('boundary-refuse',refuse);assert vm.sha(refuse)==before
        print('Below predecessor, above successor, and open separator deletion all refused unchanged.')
        d,bad=jt.new_guest_dir(root,'key-refuse',clean);p,loc,rs,phys,node,hit=get_internal(bad)
        pos=24+hit[0]+16+48;node[pos]^=1
        ic.patch_at(bad,phys,rt.seal(node));before=vm.sha(bad);guest('key-refuse',bad);assert vm.sha(bad)==before
        print('Mismatched duplicate allocated separator FILE_NAME refuses resize/rename, entire image unchanged.')
        d,bad=jt.new_guest_dir(root,'physical-crosslink',clean);p,loc,rs,phys,node,hit=get_internal(bad)
        num=rt.inode(bad,'reserve/proof.bin');tloc,rs=rt.record_loc(bad,num);r=ic.decode(bad.read_bytes()[tloc:tloc+rs],b'FILE')
        a,_=next((a,l) for t,a,l in ic.attrs(r) if t==0x80);at=a+struct.unpack_from('<H',r,a+32)[0];width=r[at]>>4;length=r[at]&15
        lcn=phys//B;assert length and width and lcn<1<<(width*8-1)
        r[at+1+length:at+1+length+width]=lcn.to_bytes(width,'little');ic.patch_at(bad,tloc,rt.seal(r));before=vm.sha(bad)
        guest('key-refuse',bad);assert vm.sha(bad)==before
        print('Physical crosslink to allocated internal separator node refused unchanged.')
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
                    raw=bytearray(forged.read_bytes()[off:off+B]);disk=dg.route(clean,'item-000.txt')[-1][1]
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
    print('INDEX_ALLOCATED_SEPARATOR_SUITE=PASS')
if __name__=='__main__':main()
