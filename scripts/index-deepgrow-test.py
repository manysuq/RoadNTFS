#!/usr/bin/env python3
"""Actual root promotion and depth-two leaf split with exact raw oracle."""
import pathlib,tempfile,struct,importlib.util
import run as vm
s=importlib.util.spec_from_file_location('ip',pathlib.Path(__file__).with_name('index-promote-test.py'))
ip=importlib.util.module_from_spec(s);s.loader.exec_module(ip)
ic,jt,rt,ct=ip.ic,ip.jt,ip.rt,ip.ct;B=4096
def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('index-deepgrow-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    assert ('JOURNAL_POWER_CUT_READY' if cut else 'INDEX_DEEPGROW_GUEST=PASS') in log.read_text(),log
    vm.persist(log,'index-deepgrow-'+variant)
def decode_tree(img):
    raw=img.read_bytes();par=rt.inode(img,'sandbox');loc,rs=rt.record_loc(img,par);r=ic.decode(raw[loc:loc+rs],b'FILE')
    a,al=next((a,l) for t,a,l in ic.attrs(r) if t==0x90);root=ic.value(r,a)
    ba,_=next((a,l) for t,a,l in ic.attrs(r) if t==0xb0);bitmap=ic.value(r,ba);runs=ic.mapped_runs(img)
    def disk(vcn):
        off=vcn*B
        assert bitmap[vcn//8]&(1<<(vcn%8))
        for v,l,n in runs:
            if v<=off and off+B<=v+n:return l+off-v
        raise AssertionError('unmapped node')
    return raw,par,loc,rs,r,a,al,root,bitmap,runs,disk
def route(img,name):
    raw,par,loc,rs,r,a,al,root,bm,runs,disk=decode_tree(img)
    nodes=[];node=root;header=16;id=None;phys=None
    while True:
        first,used,allocated,internal,entries=ic.node_entries(node,header)
        nodes.append((id,phys,node,header,entries))
        if not internal:return nodes
        child=next(e[5] for e in entries if e[4] is None or e[4].upper()>name.upper())
        assert child not in [n[0] for n in nodes]
        id=child;phys=disk(id);node=ic.decode(raw[phys:phys+B],b'INDX');assert struct.unpack_from('<Q',node,16)[0]==id;header=24
def all_tree(img):
    raw,par,loc,rs,r,a,al,root,bm,runs,disk=decode_tree(img)
    seen=set();depths=set();keys=[]
    def walk(node,header,depth):
        _,_,_,internal,entries=ic.node_entries(node,header)
        if not internal:depths.add(depth)
        for e in entries:
            if internal:
                v=e[5];assert v not in seen;seen.add(v);child=ic.decode(raw[disk(v):disk(v)+B],b'INDX');assert struct.unpack_from('<Q',child,16)[0]==v;walk(child,24,depth+1)
            if e[4] is not None:keys.append(e[4])
    walk(root,16,0)
    assert keys==sorted(keys,key=str.upper) and len(keys)==len(set(keys))
    assert seen=={n for n in range(len(bm)*8) if bm[n//8]&(1<<(n%8))}
    assert len(seen)==sum(n//B for _,_,n in runs)
    return keys,seen,depths
def replace_attr(r,a,al,attr):
    used=struct.unpack_from('<I',r,24)[0];nl=len(attr);nu=used-al+nl;tail=bytes(r[a+al:used]);r[a:a+nl]=attr;r[a+nl:nu]=tail
    if nu<used:r[nu:used]=b'\0'*(used-nu)
    struct.pack_into('<I',r,24,nu)
def replace_root(r,a,al,root):
    vo=struct.unpack_from('<H',r,a+20)[0];nl=(vo+len(root)+7)//8*8;attr=bytearray(nl)
    attr[:vo]=r[a:a+vo];struct.pack_into('<I',attr,4,nl);struct.pack_into('<I',attr,16,len(root));attr[vo:vo+len(root)]=root
    replace_attr(r,a,al,attr)
def append_alloc(r,lcn,blocks):
    aa,al=next((a,l) for t,a,l in ic.attrs(r) if t==0xa0);ro=struct.unpack_from('<H',r,aa+32)[0];pos=ro;prev=0
    assert struct.unpack_from('<Q',r,aa+48)[0]==blocks*B
    while r[aa+pos]:
        h=r[aa+pos];n=h&15;o=h>>4;prev+=int.from_bytes(r[aa+pos+1+n:aa+pos+1+n+o],'little',signed=True);pos+=1+n+o
    delta=lcn-prev;ob=1
    while not -(1<<(8*ob-1))<=delta<(1<<(8*ob-1)):ob+=1
    nl=(pos+3+ob+7)//8*8;alloc=bytearray(nl);alloc[:pos]=r[aa:aa+pos]
    alloc[pos:pos+2]=bytes([ob*16+1,1]);alloc[pos+2:pos+2+ob]=delta.to_bytes(ob,'little',signed=True)
    struct.pack_into('<I',alloc,4,nl);struct.pack_into('<Q',alloc,24,blocks);struct.pack_into('<QQQ',alloc,40,(blocks+1)*B,(blocks+1)*B,(blocks+1)*B)
    replace_attr(r,aa,al,alloc)
    ba,_=next((a,l) for t,a,l in ic.attrs(r) if t==0xb0);vo=struct.unpack_from('<H',r,ba+20)[0];at=ba+vo+blocks//8;assert not r[at]&(1<<(blocks%8));r[at]|=1<<(blocks%8)
def fresh_node(vcn,entries,internal):
    node=bytearray(B);node[:4]=b'INDX';struct.pack_into('<HH',node,4,40,9);struct.pack_into('<H',node,40,1)
    struct.pack_into('<QIII',node,16,vcn,40,40+len(entries),B-24);node[36]=int(internal);node[64:64+len(entries)]=entries
    return rt.seal(node)
def select_median(leaf):
    first,used,alloc,internal,entries=ic.node_entries(leaf,24);assert not internal and len(entries)==36 and used+112>alloc
    term=entries[-1][0];assert entries[-1][4] is None
    es=[e for e in entries[:-1] if e[0]>first and e[0]+e[1]<term]
    median=min(es,key=lambda e:abs((e[0]-first)-(term-(e[0]+e[1]))))
    return first,used,term,median
def expected(seed,op):
    raw,par,loc,rs,r,a,al,root,bm,runs,disk=decode_tree(seed)
    q,qloc,qrs,dloc,vb,lcn=ip.placement(seed);assert(q,qloc,qrs)==(par,loc,rs)
    seq=struct.unpack_from('<H',r,16)[0];bit=vb+lcn//8;blocks=sum(n//B for _,_,n in runs)
    route_path=route(seed,'item-089.txt' if op=='root' else 'item-107.txt')
    if op=='root':
        assert len(route_path)==2 and blocks==4
        plan=[dloc//B*B,lcn*B,bit//B*B,loc//B*B]
        old=[raw[p:p+B] for p in plan];new=[bytearray(b) for b in old]
        first,used,allocated,internal,entries=ic.node_entries(root,16);assert internal and len(entries)==4
        # The triggered leaf is full; even the median separator's
        # internal key expansion alone cannot fit the parent's FILE.
        _,_,_,median=select_median(route_path[-1][2]);assert struct.unpack_from('<I',r,24)[0]+median[1]+8>rs
        new[1]=fresh_node(blocks,root[16+first:16+used],True)
        ir=bytearray(56);struct.pack_into('<III',ir,0,0x30,1,B);ir[12]=1;struct.pack_into('<III',ir,16,16,40,40);ir[28]=1;struct.pack_into('<HHH',ir,40,24,0,3);struct.pack_into('<Q',ir,48,blocks)
        replace_root(r,a,al,ir);append_alloc(r,lcn,blocks)
        new[3][loc%B:loc%B+rs]=rt.seal(r)
    else:
        assert len(route_path)==3 and blocks>=6
        ivcn,idisk,internal,_,ientries=route_path[-2]
        ovcn,odisk,leaf,_,_=route_path[-1]
        plan=[dloc//B*B,lcn*B,bit//B*B,loc//B*B,odisk,idisk]
        old=[raw[p:p+B] for p in plan];new=[bytearray(b) for b in old]
        first,used,terminal,median=select_median(leaf)
        at,elen,ref,key,name,_=median;median_raw=bytes(leaf[24+at:24+at+elen])
        new[1]=fresh_node(blocks,leaf[24+at+elen:24+used],False)
        leaf[24+at:24+at+16]=leaf[24+terminal:24+used];leaf[24+at+16:24+used]=b'\0'*(used-at-16);struct.pack_into('<I',leaf,28,at+16);new[4]=rt.seal(leaf)
        iat,ilen,*_=next(e for e in ientries if e[5]==ovcn);absolute=24+iat;sep=bytearray(median_raw+b'\0'*8)
        struct.pack_into('<H',sep,8,len(sep));struct.pack_into('<H',sep,12,1);struct.pack_into('<Q',sep,len(sep)-8,ovcn)
        used=struct.unpack_from('<I',internal,28)[0];nu=used+len(sep)
        internal[absolute+len(sep):24+nu]=internal[absolute:24+used];internal[absolute:absolute+len(sep)]=sep
        struct.pack_into('<Q',internal,absolute+len(sep)+ilen-8,blocks);struct.pack_into('<I',internal,28,nu)
        new[5]=rt.seal(internal)
        append_alloc(r,lcn,blocks);new[3][loc%B:loc%B+rs]=rt.seal(r)
    rt.dirty(new[0],dloc%B,rs)
    assert not new[2][bit%B]&(1<<(lcn%8));new[2][bit%B]|=1<<(lcn%8)
    return par,seq,plan,old,new
def oracle(seed,hdr,op):
    state,kind,num,seq,par,pseq,items,old,new=hdr;p,s,plan,expold,expnew=expected(seed,op)
    assert kind==(31 if op=='root' else 32) and state in (1,2) and num==par==p and seq==pseq==s
    assert [x[0] for x in items]==plan and old==expold
    for i,(a,b) in enumerate(zip(new,expnew)):assert a==b,('block',i,next(j for j,(x,y) in enumerate(zip(a,b)) if x!=y))
    print('Independent exact '+op+' growth: new INDX, volume bitmap, parent FILE allocation and I30 bitmap, old/internal INDX changes and dirty USA.')
    return plan
def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='index-deepgrow-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'native-prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-split-prep',d),[seed],log,writable=True);assert 'SPLIT_PREP=PASS' in log.read_text()
        original=vm.sha(seed);runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1]
        for op,count,total in [('root',4,89),('deep',6,107)]:
            d,clean=jt.new_guest_dir(root,op+'-base',seed);guest(op+'-base',clean);baseline=jt.normalized(clean,jbase);assert jt.latest(clean,jbase)[1]==0
            keys,nodes,depth=all_tree(clean);assert len(keys)==total and depth==({1} if op=='root' else {2})
            p,s,plan,old,new=expected(clean,op)
            d,succ=jt.new_guest_dir(root,op+'-success',clean);guest(op+'-success',succ)
            keys,nodes,depth=all_tree(succ);assert len(keys)==170 and len(nodes)==9 and depth=={2}
            print('Actual '+op+' growth: 170 files, 9 allocated nodes, verified depth2/bitmap and native membership.')
            end=3*count+4;prepared=2*count+1;commit=prepared+count+1
            for ordinal in range(1,end+1):
                d,failed=jt.new_guest_dir(root,op+'-write-'+str(ordinal),clean);guest(op+'-fail',failed,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
                status=jt.latest(failed,jbase)[1];pending=baseline.copy()
                if ordinal<=prepared:assert status==0
                else:
                    assert status==(1 if ordinal<=commit else 2)
                    hdr=ic.header(failed,jbase);assert oracle(clean,hdr,op)==plan
                    applied=min(ordinal-prepared-1,count)
                    for i in range(applied):pending[plan[i]:plan[i]+B]=new[i]
                    if ordinal==end:pending[plan[0]:plan[0]+B]=old[0]
                assert jt.normalized(failed,jbase)==pending
                if ordinal==commit:
                    for i in reversed(range(1,count-1)):
                        d,interrupted=jt.new_guest_dir(root,op+'-rollback-'+str(i),failed);guest('recovery-fail',interrupted,rt.config(d/'fault.conf',plan[i]//512),cut=True)
                        ep=pending.copy()
                        for k in range(i+1,count):ep[plan[k]:plan[k]+B]=old[k]
                        assert jt.normalized(interrupted,jbase)==ep
                        d,rec=jt.new_guest_dir(root,op+'-rollback-resume-'+str(i),interrupted);guest(op+'-old',rec);assert jt.normalized(rec,jbase)==baseline
                    d,torn=jt.new_guest_dir(root,op+'-torn',failed)
                    for i in range(count):
                        mixed=b''.join((old[i] if sec%2 else new[i])[sec*512:(sec+1)*512] for sec in range(8));ic.patch_at(torn,plan[i],mixed)
                    guest(op+'-old',torn);assert jt.normalized(torn,jbase)==baseline;print('Exact '+op+' mixed-sector reverse rollback.')
                    d,forged=jt.new_guest_dir(root,op+'-forged-physical',failed);_,_,slot=jt.latest(forged,jbase);off=jbase+slot*B
                    hdr=bytearray(forged.read_bytes()[off:off+B])
                    if op=='root':
                        disk=route(clean,'item-089.txt')[-1][1];struct.pack_into('<Q',hdr,144,disk)
                    else:
                        struct.pack_into('<Q',hdr,128+4*16,plan[5]);struct.pack_into('<Q',hdr,128+5*16,plan[4])
                    struct.pack_into('<I',hdr,B-4,jt.crc32c(hdr[:-4]));ic.patch_at(forged,off,hdr);before=vm.sha(forged)
                    guest('recovery-refuse',forged);assert vm.sha(forged)==before;print('CRC-valid forged '+op+' target refused unchanged.')
                d,recovered=jt.new_guest_dir(root,op+'-recover-'+str(ordinal),failed);guest(op+('-new' if ordinal>commit else '-old'),recovered)
                assert jt.latest(recovered,jbase)[1]==0
                exp=baseline.copy()
                if ordinal>commit:
                    for i in range(1,count):exp[plan[i]:plan[i]+B]=new[i]
                    keys,nodes,depth=all_tree(recovered);assert len(keys)==total and depth=={2}
                assert jt.normalized(recovered,jbase)==exp
                print('Exact raw '+op+' growth rollback/finalization after write ordinal',ordinal)
            for tag,i in ([('candidate',1)] if op=='root' else [('candidate',1),('old-leaf',4),('internal-parent',5)]):
                d,bad=jt.new_guest_dir(root,op+'-'+tag+'-crosslink',clean);num=rt.inode(bad,'reserve/proof.bin');loc,rs=rt.record_loc(bad,num);r=ic.decode(bad.read_bytes()[loc:loc+rs],b'FILE')
                a,_=next((a,l) for t,a,l in ic.attrs(r) if t==0x80);at=a+struct.unpack_from('<H',r,a+32)[0];width=r[at]>>4;length=r[at]&15
                lcn=plan[i]//B;assert length and width and lcn<1<<(width*8-1)
                r[at+1+length:at+1+length+width]=lcn.to_bytes(width,'little');ic.patch_at(bad,loc,rt.seal(r));before=vm.sha(bad)
                guest(op+'-refuse',bad);assert vm.sha(bad)==before
                print(op,tag,'crosslink refused unchanged.')
        assert vm.sha(seed)==original
    print('INDEX_DEEPGROW_SUITE=PASS')
if __name__=='__main__':main()
