#!/usr/bin/env python3
"""Actual allocated I30 leaf splits, independent exact raw oracle."""
import pathlib,tempfile,struct,importlib.util
import run as vm
s=importlib.util.spec_from_file_location('ip',pathlib.Path(__file__).with_name('index-promote-test.py'))
ip=importlib.util.module_from_spec(s);s.loader.exec_module(ip)
ic,jt,rt,ct=ip.ic,ip.jt,ip.rt,ip.ct;B=4096
def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('index-split-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    assert ('JOURNAL_POWER_CUT_READY' if cut else 'INDEX_SPLIT_GUEST=PASS') in log.read_text(),log
    vm.persist(log,'index-split-'+variant)
def expected(seed):
    par,loc,rs,dloc,vb,lcn=ip.placement(seed);raw=seed.read_bytes()
    p,_,_,vcn,olddisk,*_=ic.route(seed,'item-38.txt',require_room=False);assert p==par
    bit=vb+lcn//8;plan=[dloc//B*B,lcn*B,bit//B*B,olddisk,loc//B*B]
    old=[raw[p:p+B] for p in plan];new=[bytearray(b) for b in old]
    leaf=ic.decode(old[3],b'INDX');first,used,allocated,internal,entries=ic.node_entries(leaf,24)
    assert not internal and len(entries)==39 and used+104>allocated
    terminal=entries[-1][0];assert entries[-1][4] is None
    # Deliberately use byte-balanced median, with both halves nonempty.
    # This fixture has equal 104-byte entries; ties choose the earliest.
    candidates=[e for e in entries[:-1] if e[0]>first and e[0]+e[1]<terminal]
    e=min(candidates,key=lambda e:abs((e[0]-first)-(terminal-(e[0]+e[1]))))
    at,elen,ref,key,name,_=e;assert name=='item-18.txt'
    suffix=leaf[24+at+elen:24+used]
    newleaf=bytearray(B);newleaf[:4]=b'INDX';struct.pack_into('<HH',newleaf,4,40,9);struct.pack_into('<H',newleaf,40,1)
    r=ic.decode(raw[loc:loc+rs],b'FILE');seq=struct.unpack_from('<H',r,16)[0]
    aa,al=next((a,l) for t,a,l in ic.attrs(r) if t==0xa0)
    blocks=struct.unpack_from('<Q',r,aa+48)[0]//B;assert blocks==1
    struct.pack_into('<QIII',newleaf,16,blocks,40,40+len(suffix),B-24);newleaf[64:64+len(suffix)]=suffix;new[1]=rt.seal(newleaf)
    mraw=bytes(leaf[24+at:24+at+elen])
    leaf[24+at:24+at+16]=leaf[24+terminal:24+used];leaf[24+at+16:24+used]=b'\0'*(used-at-16);struct.pack_into('<I',leaf,28,at+16);new[3]=rt.seal(leaf)
    # Construct exact parent separator, after copying original root bytes.
    a,al=next((a,l) for t,a,l in ic.attrs(r) if t==0x90)
    ir=bytearray(ic.value(r,a));f,u,_,internal,entries=ic.node_entries(ir,16);assert internal
    hit=next(e for e in entries if e[5]==vcn);iat=16+hit[0];separator=bytearray(mraw+b'\0'*8)
    struct.pack_into('<H',separator,8,len(separator));struct.pack_into('<H',separator,12,1);struct.pack_into('<Q',separator,len(separator)-8,vcn)
    ir[iat:iat]=separator;struct.pack_into('<Q',ir,iat+len(separator)+hit[1]-8,blocks)
    struct.pack_into('<II',ir,20,u+len(separator),u+len(separator))
    def replace_attr(a,al,attr):
        ru=struct.unpack_from('<I',r,24)[0];nl=len(attr);end=a+nl;tail=bytes(r[a+al:ru]);nu=ru-al+nl
        r[a:end]=attr;r[end:nu]=tail
        if nu<ru:r[nu:ru]=b'\0'*(ru-nu)
        struct.pack_into('<I',r,24,nu)
    vo=struct.unpack_from('<H',r,a+20)[0];nl=(vo+len(ir)+7)//8*8;attr=bytearray(nl)
    attr[:vo]=r[a:a+vo];struct.pack_into('<I',attr,4,nl);struct.pack_into('<I',attr,16,len(ir));attr[vo:vo+len(ir)]=ir
    replace_attr(a,al,attr)
    # Append nonresident index allocation run using independently decoded
    # native run starts. Negative signed deltas are also exercised below.
    aa,al=next((a,l) for t,a,l in ic.attrs(r) if t==0xa0);ro=struct.unpack_from('<H',r,aa+32)[0];pos=ro;prev=0
    while r[aa+pos]:
        h=r[aa+pos];n=h&15;o=h>>4;prev+=int.from_bytes(r[aa+pos+1+n:aa+pos+1+n+o],'little',signed=True);pos+=1+n+o
    delta=lcn-prev;ob=1
    while not -(1<<(8*ob-1))<=delta<(1<<(8*ob-1)):ob+=1
    nl=(pos+3+ob+7)//8*8;alloc=bytearray(nl);alloc[:pos]=r[aa:aa+pos]
    alloc[pos:pos+2]=bytes([ob*16+1,1]);alloc[pos+2:pos+2+ob]=delta.to_bytes(ob,'little',signed=True)
    struct.pack_into('<I',alloc,4,nl);struct.pack_into('<Q',alloc,24,blocks);struct.pack_into('<QQQ',alloc,40,(blocks+1)*B,(blocks+1)*B,(blocks+1)*B)
    replace_attr(aa,al,alloc)
    ba,_=next((a,l) for t,a,l in ic.attrs(r) if t==0xb0);vo=struct.unpack_from('<H',r,ba+20)[0];assert r[ba+vo]==1;r[ba+vo]|=2
    new[4][loc%B:loc%B+rs]=rt.seal(r)
    rt.dirty(new[0],dloc%B,rs)
    assert not new[2][bit%B]&(1<<(lcn%8));new[2][bit%B]|=1<<(lcn%8)
    return par,seq,plan,old,new
def oracle(seed,hdr):
    state,kind,num,seq,par,pseq,entries,old,new=hdr
    p,s,plan,expold,expnew=expected(seed)
    assert kind==18 and len(entries)==5 and state in (1,2) and num==par==p and seq==pseq==s
    assert [x[0] for x in entries]==plan and old==expold
    for i,(a,b) in enumerate(zip(new,expnew)):assert a==b,('block',i,next(j for j,(x,y) in enumerate(zip(a,b)) if x!=y))
    print('Independent exact old/new leaf USA, median move, internal separator+child, append run, I30/volume bitmap bit and dirty record.')
    return plan
def relocate(source):
    # PRIVATE fixture: move the original allocated single leaf to a higher
    # free cluster, preserve its VCN, mapping and the exact allocation bits.
    # The next first-free candidate will yield a negative mapping delta.
    raw=bytearray(source.read_bytes());p,loc,rs,vcn,disk,*_=ic.route(source,'item-38.txt',require_room=False)
    vb=ip.vol_bitmap(source);lcn=disk//B
    high=next(c for c in range(lcn+128,lcn+2048) if not raw[vb+c//8]&(1<<(c%8)))
    r=ic.decode(raw[loc:loc+rs],b'FILE');aa,al=next((a,l) for t,a,l in ic.attrs(r) if t==0xa0)
    ro=struct.unpack_from('<H',r,aa+32)[0];h=r[aa+ro];n=h&15;o=h>>4;assert r[aa+ro+1]==1 and n==1 and int.from_bytes(r[aa+ro+1+n:aa+ro+1+n+o],'little',signed=True)==lcn
    r[aa+ro+1+n:aa+ro+1+n+o]=high.to_bytes(o,'little',signed=True)
    ic.patch_at(source,loc,rt.seal(r));ic.patch_at(source,high*B,raw[disk:disk+B])
    raw[vb+lcn//8]&=~(1<<(lcn%8));raw[vb+high//8]|=1<<(high%8)
    ic.patch_at(source,vb,raw[vb:vb+B])
    assert expected(source)[2][1]<high*B
    print('Independent relocated INDX fixture forces negative LCN delta:',high,'->',expected(source)[2][1]//B)
def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='index-split-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'native-prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-split-prep',d),[seed],log,writable=True);assert 'SPLIT_PREP=PASS' in log.read_text();vm.persist(log,'index-split-prep')
        original=vm.sha(seed);runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1]
        d,clean=jt.new_guest_dir(root,'journal-base',seed);guest('base',clean);baseline=jt.normalized(clean,jbase);assert jt.latest(clean,jbase)[1]==0
        par,seq,plan,old,new=expected(clean)
        d,succ=jt.new_guest_dir(root,'success',clean);guest('success',succ)
        assert len(ic.mapped_runs(succ))==4
        print('Actual native remount of directory, 100 entries, 4 allocated leaves including nonterminal split.')
        d,neg=jt.new_guest_dir(root,'negative',clean);relocate(neg);neg_hash=vm.sha(neg)
        d,negok=jt.new_guest_dir(root,'negative-success',neg);guest('success',negok)
        nr=ic.mapped_runs(negok);assert len(nr)==4 and nr[1][1]<nr[0][1]
        print('Negative signed runlist delta actual split + native remount verified.')
        for ordinal in range(1,20):
            d,failed=jt.new_guest_dir(root,'write-'+str(ordinal),clean);guest('fail',failed,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
            status=jt.latest(failed,jbase)[1];pending=baseline.copy()
            if ordinal<=11:assert status==0
            else:
                assert status==(1 if ordinal<=17 else 2)
                hdr=ic.header(failed,jbase);assert oracle(clean,hdr)==plan
                applied=min(ordinal-12,5)
                for i in range(applied):pending[plan[i]:plan[i]+B]=new[i]
                if ordinal==19:pending[plan[0]:plan[0]+B]=old[0]
            assert jt.normalized(failed,jbase)==pending
            if ordinal==17:
                for i in (3,2,1):
                    d,interrupted=jt.new_guest_dir(root,'rollback-interrupt-'+str(i),failed);guest('recovery-fail',interrupted,rt.config(d/'fault.conf',plan[i]//512),cut=True)
                    expected_pending=pending.copy()
                    for k in range(i+1,5):expected_pending[plan[k]:plan[k]+B]=old[k]
                    assert jt.normalized(interrupted,jbase)==expected_pending,'reverse publication order'
                    d,rec=jt.new_guest_dir(root,'resume-rollback-'+str(i),interrupted);guest('old',rec);assert jt.normalized(rec,jbase)==baseline
                d,torn=jt.new_guest_dir(root,'torn-sector-overlay',failed)
                for i in range(5):
                    mixed=b''.join((old[i] if sec%2 else new[i])[sec*512:(sec+1)*512] for sec in range(8));ic.patch_at(torn,plan[i],mixed)
                guest('old',torn);assert jt.normalized(torn,jbase)==baseline;print('Exact reverse rollback of mixed-sector FILE, old/new INDX and bitmap.')
            d,recovered=jt.new_guest_dir(root,'recover-'+str(ordinal),failed);guest('new' if ordinal>=18 else 'old',recovered)
            assert jt.latest(recovered,jbase)[1]==0
            exp=baseline.copy()
            if ordinal>=18:
                for i in range(1,5):exp[plan[i]:plan[i]+B]=new[i]
            assert jt.normalized(recovered,jbase)==exp
            print('Exact raw split rollback/finalization after write ordinal',ordinal)
        d,failed=jt.new_guest_dir(root,'negative-cut',neg);guest('fail',failed,ct.ordinal_conf(d/'fault.conf',17),cut=True)
        nplan=oracle(neg,ic.header(failed,jbase));assert nplan[1]<nplan[3]
        d,rec=jt.new_guest_dir(root,'negative-recover',failed);guest('old',rec);assert jt.normalized(rec,jbase)==jt.normalized(neg,jbase) and vm.sha(neg)==neg_hash
        for tag,i in [('free-candidate-alias',1),('existing-leaf-alias',3)]:
            d,bad=jt.new_guest_dir(root,tag,clean);num=rt.inode(bad,'reserve/proof.bin');loc,rs=rt.record_loc(bad,num);r=ic.decode(bad.read_bytes()[loc:loc+rs],b'FILE')
            a,_=next((a,l) for t,a,l in ic.attrs(r) if t==0x80)
            at=a+struct.unpack_from('<H',r,a+32)[0];width=r[at]>>4;length=r[at]&15
            lcn=plan[i]//B;assert length and width and lcn<1<<(width*8-1)
            r[at+1+length:at+1+length+width]=lcn.to_bytes(width,'little');ic.patch_at(bad,loc,rt.seal(r));before=vm.sha(bad)
            guest('refuse',bad);assert vm.sha(bad)==before
            print(tag,'refused; whole image and journal unchanged.')
        assert vm.sha(seed)==original
    print('INDEX_SPLIT_SUITE=PASS')
if __name__=='__main__':main()
