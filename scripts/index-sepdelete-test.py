#!/usr/bin/env python3
"""Actual root/allocated separator deletion through exact predecessor replacement."""
import pathlib,tempfile,struct,importlib.util
import run as vm
s=importlib.util.spec_from_file_location('dg',pathlib.Path(__file__).with_name('index-deepgrow-test.py'))
dg=importlib.util.module_from_spec(s);s.loader.exec_module(dg)
ic,jt,rt,ct=dg.ic,dg.jt,dg.rt,dg.ct;B=4096
def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('index-sepdelete-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    assert ('JOURNAL_POWER_CUT_READY' if cut else 'INDEX_SEPDELETE_GUEST=PASS') in log.read_text(),log
    vm.persist(log,'index-sepdelete-'+variant)
def geometry(img,op):
    raw,parent,loc,rs,r,a,al,root,bm,runs,disk=dg.decode_tree(img)
    allocated=op=='alloc';name='item-017.txt' if allocated else 'item-18.txt';predname='item-016.txt' if allocated else 'item-17.txt'
    _,_,_,internal,entries=ic.node_entries(root,16);assert internal
    if allocated:
        assert len(entries)==1
        vcn=entries[0][5];ndisk=disk(vcn);node=ic.decode(raw[ndisk:ndisk+B],b'INDX');header=24
    else:
        ndisk=loc//B*B;node=bytearray(root);header=16
    _,_,_,internal,entries=ic.node_entries(node,header);assert internal
    hit=next(e for e in entries if e[4]==name)
    child=hit[5];seen=set()
    while True:
        assert child not in seen;seen.add(child);ldisk=disk(child);leaf=ic.decode(raw[ldisk:ldisk+B],b'INDX');assert struct.unpack_from('<Q',leaf,16)[0]==child
        _,used,allocated_,internal,entries=ic.node_entries(leaf,24)
        if not internal:break
        child=entries[-1][5]
    assert entries[-2][4]==predname
    return raw,parent,loc,rs,r,a,al,node,header,ndisk,hit,leaf,ldisk,entries
def oracle(seed,hdr,op):
    state,kind,num,seq,par,pseq,items,old,new=hdr;allocated=op=='alloc'
    assert kind==(42 if allocated else 41) and state in (1,2)
    raw,parent,loc,rs,r,a,al,node,header,ndisk,hit,leaf,ldisk,entries=geometry(seed,op);assert parent==par and len(entries)>2
    target,_=rt.record_loc(seed,num);dirty,_=rt.record_loc(seed,3);bitmap=ct.bitmap_loc(seed,num)
    plan=[dirty//B*B,ldisk,ndisk,target//B*B,bitmap//B*B];assert [x[0] for x in items]==plan
    assert all(raw[d:d+B]==b for d,b in zip(plan,old))
    target_r=ic.decode(old[3][target%B:target%B+rs],b'FILE');assert struct.unpack_from('<HH',target_r,16)==(seq,1)
    data,n=rt.attr_value(target_r,0x80);assert target_r[data:data+n]==b'base'
    fn,flen=rt.attr_value(target_r,0x30);oldkey=bytes(target_r[fn:fn+flen]);assert hit[2]==num|(seq<<48) and hit[3]==oldkey and hit[5] is not None
    # The leaf's exact final nonterminal key is the predecessor.
    at,elen,pref,pkey,pname,c=entries[-2];assert c is None
    pnum=pref&((1<<48)-1);ploc,prs=rt.record_loc(seed,pnum);pr=ic.decode(raw[ploc:ploc+prs],b'FILE')
    assert struct.unpack_from('<H',pr,16)[0]==pref>>48
    fn,flen=rt.attr_value(pr,0x30);assert bytes(pr[fn:fn+flen])==pkey
    pd,pn=rt.attr_value(pr,0x80);assert pr[pd:pd+pn]==b'pred'
    used=struct.unpack_from('<I',leaf,28)[0];nu=used-elen
    leaf[24+at:24+nu]=leaf[24+at+elen:24+used];leaf[24+nu:24+used]=b'\0'*elen;struct.pack_into('<I',leaf,28,nu)
    assert new[1]==rt.seal(leaf)
    at,elen,ref,k,n,c=hit;absolute=header+at;nl=(16+len(pkey)+7)//8*8+8
    entry=bytearray(nl);entry[:16]=node[absolute:absolute+16];struct.pack_into('<QHHH',entry,0,pref,nl,len(pkey),1);entry[16:16+len(pkey)]=pkey;struct.pack_into('<Q',entry,nl-8,c)
    used=struct.unpack_from('<I',node,header+4)[0];nu=used-elen+nl
    if allocated:
        node[absolute+nl:header+nu]=node[absolute+elen:header+used];node[absolute:absolute+nl]=entry
        if nu<used:node[header+nu:header+used]=b'\0'*(used-nu)
        struct.pack_into('<I',node,header+4,nu);assert new[2]==rt.seal(node)
    else:
        node[absolute:absolute+elen]=entry;struct.pack_into('<II',node,20,nu,nu);dg.replace_root(r,a,al,node)
        exp=bytearray(old[2]);exp[loc%B:loc%B+rs]=rt.seal(r);assert new[2]==exp
    nseq=(seq+1)&65535;nseq=1 if nseq in (0,65535) else nseq
    struct.pack_into('<HH',target_r,16,nseq,0);struct.pack_into('<H',target_r,22,0)
    exp=bytearray(old[3]);exp[target%B:target%B+rs]=rt.seal(target_r);assert new[3]==exp
    exp=bytearray(old[4]);mask=1<<(num%8);assert exp[bitmap%B]&mask;exp[bitmap%B]&=~mask;assert new[4]==exp
    exp=bytearray(old[0]);rt.dirty(exp,dirty%B,rs);assert new[0]==exp
    print('Independent exact '+op+' separator deletion: predecessor rightmost leaf remove, internal key+ref replace preserving child VCN, target retirement and one MFT bitmap bit.')
    return plan
def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='index-sepdelete-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'native-prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-split-prep',d),[seed],log,writable=True);assert 'SPLIT_PREP=PASS' in log.read_text()
        original=vm.sha(seed);runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1]
        for op in ('root','alloc'):
            d,clean=jt.new_guest_dir(root,op+'-base',seed);guest(op+'-base',clean);baseline=jt.normalized(clean,jbase);assert jt.latest(clean,jbase)[1]==0
            geometry(clean,op)
            d,succ=jt.new_guest_dir(root,op+'-success',clean);guest(op+'-success',succ)
            d,single=jt.new_guest_dir(root,op+'-single-prep',clean);guest(op+'-single-prep',single)
            assert len(geometry(single,op)[-1])==2
            d,refuse=jt.new_guest_dir(root,op+'-single-refuse',single);before=vm.sha(refuse);guest(op+'-single-refuse',refuse);assert vm.sha(refuse)==before
            print(op,'singleton predecessor leaf refused unchanged; native remount exact.')
            d,bad=jt.new_guest_dir(root,op+'-stale-predecessor',clean)
            raw,parent,loc,rs,r,a,al,node,header,ndisk,hit,leaf,ldisk,entries=geometry(bad,op)
            at=entries[-2][0];leaf[24+at+16+48]^=1
            ic.patch_at(bad,ldisk,rt.seal(leaf));before=vm.sha(bad);guest(op+'-refuse',bad);assert vm.sha(bad)==before
            print(op,'stale predecessor duplicate key refused unchanged.')

            for ordinal in range(1,20):
                d,failed=jt.new_guest_dir(root,op+'-write-'+str(ordinal),clean);guest(op+'-fail',failed,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
                status=jt.latest(failed,jbase)[1];pending=baseline.copy()
                if ordinal<=11:assert status==0
                else:
                    assert status==(1 if ordinal<=17 else 2)
                    hdr=ic.header(failed,jbase);plan=oracle(clean,hdr,op);old,new=hdr[-2:]
                    applied=min(ordinal-12,5)
                    for i in range(applied):pending[plan[i]:plan[i]+B]=new[i]
                    if ordinal==19:pending[plan[0]:plan[0]+B]=old[0]
                assert jt.normalized(failed,jbase)==pending
                if ordinal==17:
                    for i in (3,2,1):
                        d,interrupted=jt.new_guest_dir(root,op+'-rollback-'+str(i),failed);guest('recovery-fail',interrupted,rt.config(d/'fault.conf',plan[i]//512),cut=True)
                        ep=pending.copy()
                        for k in range(i+1,5):ep[plan[k]:plan[k]+B]=old[k]
                        assert jt.normalized(interrupted,jbase)==ep
                        d,rec=jt.new_guest_dir(root,op+'-rollback-resume-'+str(i),interrupted);guest(op+'-old',rec);assert jt.normalized(rec,jbase)==baseline
                    d,torn=jt.new_guest_dir(root,op+'-torn',failed)
                    for k in range(5):
                        mixed=b''.join((old[k] if sec%2 else new[k])[sec*512:(sec+1)*512] for sec in range(8));ic.patch_at(torn,plan[k],mixed)
                    guest(op+'-old',torn);assert jt.normalized(torn,jbase)==baseline;print('Exact '+op+' separator deletion mixed-sector reverse rollback.')
                    d,forged=jt.new_guest_dir(root,op+'-forged-physical',failed);_,_,slot=jt.latest(forged,jbase);off=jbase+slot*B
                    hdr=bytearray(forged.read_bytes()[off:off+B]);struct.pack_into('<Q',hdr,128+1*16,plan[2]);struct.pack_into('<Q',hdr,128+2*16,plan[1]);struct.pack_into('<I',hdr,B-4,jt.crc32c(hdr[:-4]));ic.patch_at(forged,off,hdr);before=vm.sha(forged)
                    guest('recovery-refuse',forged);assert vm.sha(forged)==before;print('CRC-valid forged '+op+' predecessor/separator plan refused unchanged.')
                d,recovered=jt.new_guest_dir(root,op+'-recover-'+str(ordinal),failed);guest(op+('-new' if ordinal>17 else '-old'),recovered);assert jt.latest(recovered,jbase)[1]==0
                exp=baseline.copy()
                if ordinal>17:
                    for i in range(1,5):exp[plan[i]:plan[i]+B]=new[i]
                assert jt.normalized(recovered,jbase)==exp
                print('Exact raw '+op+' separator deletion rollback/finalization after write ordinal',ordinal)
            for tag,i in [('predecessor',1),('separator',2)]:
                d,bad=jt.new_guest_dir(root,op+'-'+tag+'-crosslink',clean);num=rt.inode(bad,'reserve/proof.bin');loc,rs=rt.record_loc(bad,num);r=ic.decode(bad.read_bytes()[loc:loc+rs],b'FILE')
                a,_=next((a,l) for t,a,l in ic.attrs(r) if t==0x80);at=a+struct.unpack_from('<H',r,a+32)[0];width=r[at]>>4;length=r[at]&15
                lcn=plan[i]//B;assert length and width and lcn<1<<(width*8-1)
                r[at+1+length:at+1+length+width]=lcn.to_bytes(width,'little');ic.patch_at(bad,loc,rt.seal(r));before=vm.sha(bad)
                guest(op+'-refuse',bad);assert vm.sha(bad)==before
                print(op,tag,'crosslink refused unchanged.')
        assert vm.sha(seed)==original
    print('INDEX_SEPDELETE_SUITE=PASS')
if __name__=='__main__':main()
