#!/usr/bin/env python3
"""Resident I30 promotion, raw allocation/USA oracle and actual power cuts."""
import pathlib,tempfile,struct,importlib.util,re
import run as vm
s=importlib.util.spec_from_file_location('ic',pathlib.Path(__file__).with_name('index-create-test.py'))
ic=importlib.util.module_from_spec(s);s.loader.exec_module(ic)
jt,rt,ct=ic.jt,ic.rt,ic.ct;B=4096
ic.DIR='sandbox'
def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('index-promote-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    assert ('JOURNAL_POWER_CUT_READY' if cut else 'INDEX_PROMOTE_GUEST=PASS') in log.read_text(),log
    vm.persist(log,'index-promote-'+variant)
def vol_bitmap(img):
    text=vm.run('ntfscluster','-I','6',img,capture_output=True,text=True).stdout
    runs=[(int(v)*B,int(l)*B,int(n)*B) for v,l,n in re.findall(r'^\s*(\d+)\s+(\d+)\s+(\d+)\s*$',text,re.M)]
    assert len(runs)==1 and runs[0][0]==0
    return runs[0][1]
def placement(img):
    raw=img.read_bytes();par=rt.inode(img,'sandbox');loc,rs=rt.record_loc(img,par);dloc,_=rt.record_loc(img,3)
    vb=vol_bitmap(img);total=struct.unpack_from('<Q',raw,40)[0]//8
    lcn=next(i for i in range(16,total-1) if not raw[vb+i//8]&(1<<(i%8)))
    return par,loc,rs,dloc,vb,lcn
def expected(seed):
    par,loc,rs,dloc,vb,lcn=placement(seed);raw=seed.read_bytes()
    bit=vb+lcn//8;plan=[dloc//B*B,lcn*B,bit//B*B,loc//B*B]
    old=[raw[p:p+B] for p in plan];new=[bytearray(b) for b in old]
    r=ic.decode(raw[loc:loc+rs],b'FILE');seq=struct.unpack_from('<H',r,16)[0]
    a,al=next((a,l) for t,a,l in ic.attrs(r) if t==0x90)
    root=ic.value(r,a);first,used,_,internal,entries=ic.node_entries(root,16);assert not internal and len(entries)==6
    mbytes=root[16+first:16+used]
    leaf=bytearray(B);leaf[:4]=b'INDX';struct.pack_into('<HH',leaf,4,40,9);struct.pack_into('<III',leaf,24,40,40+len(mbytes),B-24);struct.pack_into('<H',leaf,40,1);leaf[64:64+len(mbytes)]=mbytes
    new[1]=rt.seal(leaf)
    ir=bytearray(56);struct.pack_into('<III',ir,0,0x30,1,B);ir[12]=1;struct.pack_into('<III',ir,16,16,40,40);ir[28]=1;struct.pack_into('<HHH',ir,40,24,0,3)
    ru=struct.unpack_from('<I',r,24)[0];vo=struct.unpack_from('<H',r,a+20)[0]
    nl=(vo+len(ir)+7)//8*8;end=a+nl;tail=bytes(r[a+al:ru]);nu=ru-al+nl
    r[end:nu]=tail;r[nu:ru]=b'\0'*(ru-nu);struct.pack_into('<I',r,a+4,nl);struct.pack_into('<I',r,a+16,len(ir));r[a+vo:end]=ir+b'\0'*(nl-vo-len(ir))
    nextid=struct.unpack_from('<H',r,40)[0]
    ob=1
    while lcn>=1<<(8*ob-1):ob+=1
    ial=(72+3+ob+7)//8*8;ia=bytearray(ial)
    struct.pack_into('<II',ia,0,0xa0,ial);ia[8:10]=b'\1\4';struct.pack_into('<H',ia,10,64);struct.pack_into('<H',ia,14,nextid);struct.pack_into('<H',ia,32,72);struct.pack_into('<QQQ',ia,40,B,B,B);ia[64:72]='$I30'.encode('utf-16le');ia[72:74]=bytes([ob*16+1,1]);ia[74:74+ob]=lcn.to_bytes(ob,'little')
    bm=bytearray(40);struct.pack_into('<II',bm,0,0xb0,40);bm[9]=4;struct.pack_into('<H',bm,10,24);struct.pack_into('<H',bm,14,nextid+1);struct.pack_into('<IH',bm,16,8,32);bm[24:32]='$I30'.encode('utf-16le');bm[32]=1
    r[end+ial+40:nu+ial+40]=bytes(r[end:nu]);r[end:end+ial+40]=ia+bm
    struct.pack_into('<I',r,24,nu+ial+40);struct.pack_into('<H',r,40,nextid+2)
    new[3][loc%B:loc%B+rs]=rt.seal(r)
    mask=1<<(lcn%8);assert not new[2][bit%B]&mask;new[2][bit%B]|=mask
    rt.dirty(new[0],dloc%B,rs)
    return par,seq,plan,old,new
def oracle(seed,hdr):
    state,kind,num,seq,par,pseq,entries,old,new=hdr
    p,s,plan,expold,expnew=expected(seed)
    assert kind==17 and len(entries)==4 and state in (1,2) and num==par==p and seq==pseq==s
    assert [x[0] for x in entries]==plan and old==expold
    for i,(a,b) in enumerate(zip(new,expnew)):assert a==b,('block',i,next(j for j,(x,y) in enumerate(zip(a,b)) if x!=y))
    print('Independent whole-block promotion: identical leaf keys+USA, exact new root/runlist/bitmap attributes, one volume allocation bit, dirty USA.')
    return plan
def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='index-promote-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'native-prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-promote-prep',d),[seed],log,writable=True);assert 'PROMOTE_PREP=PASS' in log.read_text();vm.persist(log,'index-promote-prep')
        original=vm.sha(seed);runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1]
        d,clean=jt.new_guest_dir(root,'journal-base',seed);guest('base',clean);baseline=jt.normalized(clean,jbase);assert jt.latest(clean,jbase)[1]==0
        par,seq,plan,old,new=expected(clean)
        d,succ=jt.new_guest_dir(root,'success',clean);guest('success',succ)
        assert succ.read_bytes()[plan[2]:plan[2]+B]==new[2],'exact one allocated cluster across all 25 files'
        p,_,_,_,disk,*_=ic.route(succ,'item-00.txt');assert p==par and disk==plan[1]
        print('Actual native remount of promoted directory, all 25 entries, one new volume cluster.')
        for ordinal in range(1,17):
            d,failed=jt.new_guest_dir(root,'write-'+str(ordinal),clean);guest('fail',failed,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
            status=jt.latest(failed,jbase)[1];pending=baseline.copy()
            if ordinal<=9:assert status==0
            else:
                assert status==(1 if ordinal<=14 else 2)
                hdr=ic.header(failed,jbase);assert oracle(clean,hdr)==plan
                applied=min(ordinal-10,4)
                for i in range(applied):pending[plan[i]:plan[i]+B]=new[i]
                if ordinal==16:pending[plan[0]:plan[0]+B]=old[0]
            assert jt.normalized(failed,jbase)==pending;src=failed
            if ordinal==14:
                for i in (2,1):
                    d,interrupted=jt.new_guest_dir(root,'rollback-interrupt-'+str(i),failed);guest('recovery-fail',interrupted,rt.config(d/'fault.conf',plan[i]//512),cut=True)
                    expected_pending=pending.copy()
                    for k in range(i+1,4):expected_pending[plan[k]:plan[k]+B]=old[k]
                    assert jt.normalized(interrupted,jbase)==expected_pending,'reverse publication order'
                    d,rec=jt.new_guest_dir(root,'resume-rollback-'+str(i),interrupted);guest('old',rec);assert jt.normalized(rec,jbase)==baseline
                d,torn=jt.new_guest_dir(root,'torn-sector-overlay',failed)
                for i in range(4):
                    mixed=b''.join((old[i] if sec%2 else new[i])[sec*512:(sec+1)*512] for sec in range(8));ic.patch_at(torn,plan[i],mixed)
                guest('old',torn);assert jt.normalized(torn,jbase)==baseline;print('Exact reverse rollback of mixed-sector FILE, INDX and bitmap.')
            d,recovered=jt.new_guest_dir(root,'recover-'+str(ordinal),src);guest('new' if ordinal>=15 else 'old',recovered)
            assert jt.latest(recovered,jbase)[1]==0
            exp=baseline.copy()
            if ordinal>=15:
                for i in range(1,4):exp[plan[i]:plan[i]+B]=new[i]
            assert jt.normalized(recovered,jbase)==exp
            print('Exact raw promotion rollback/finalization after write ordinal',ordinal)
        d,bad=jt.new_guest_dir(root,'free-cluster-alias',clean)
        num=rt.inode(bad,'reserve/proof.bin');loc,rs=rt.record_loc(bad,num);r=ic.decode(bad.read_bytes()[loc:loc+rs],b'FILE')
        a,alen=next((a,l) for t,a,l in ic.attrs(r) if t==0x80)
        assert r[a+8]==1
        at=a+struct.unpack_from('<H',r,a+32)[0];width=r[at]>>4;length=r[at]&15
        lcn=plan[1]//B;assert length and width and lcn<1<<(width*8-1)
        r[at+1+length:at+1+length+width]=lcn.to_bytes(width,'little');ic.patch_at(bad,loc,rt.seal(r));before=vm.sha(bad)
        guest('refuse',bad);assert vm.sha(bad)==before
        print('Free bitmap candidate with active physical owner refused; whole image and journal unchanged.')
        assert vm.sha(seed)==original
    print('INDEX_PROMOTE_SUITE=PASS')
if __name__=='__main__':main()
