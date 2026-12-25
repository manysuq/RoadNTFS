#!/usr/bin/env python3
"""Independent actual allocated I30 insert, full raw journal/fault oracle.
Only private synthetic files in purpose-built QEMU guests."""
import pathlib, tempfile, struct, importlib.util, re
import run as vm

def load(name):
    s=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
jt=load('journal-test');rt=load('resident-test');ct=load('create-test')
B=4096;NAME='entry-015-new';DIR='wideindex'

def guest(variant,disk,cfg=None,cut=False,allow_complete=False):
    d=disk.parent;arc=vm.initramfs('index-create-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None,completed_marker='METADATA_FAULT_SWEEP_COMPLETE' if allow_complete else None)
    out=log.read_text();actual_cut='JOURNAL_POWER_CUT_READY' in out
    assert (actual_cut or allow_complete and 'METADATA_FAULT_SWEEP_COMPLETE' in out) if cut else 'INDEX_CREATE_GUEST=PASS' in out
    vm.persist(log,'index-create-'+variant);return actual_cut

def decode(raw,magic):
    r=bytearray(raw);assert r[:4]==magic
    usa,count=struct.unpack_from('<HH',r,4);assert count==len(r)//512+1
    marker=r[usa:usa+2]
    for i in range(1,count):
        at=i*512-2;assert r[at:at+2]==marker;r[at:at+2]=r[usa+2*i:usa+2*i+2]
    return r

def attrs(r):
    at=struct.unpack_from('<H',r,20)[0]
    while True:
        typ,len_=struct.unpack_from('<II',r,at)
        if typ==0xffffffff:return
        assert 24<=len_ and at+len_<=len(r)
        yield typ,at,len_
        at+=len_

def value(r,at):
    assert r[at+8]==0;n,p=struct.unpack_from('<IH',r,at+16);return r[at+p:at+p+n]

def node_entries(node,header):
    h=node[header:];first,used,allocated=struct.unpack_from('<III',h);internal=h[12]
    assert allocated==len(h) and first%8==0 and used<=allocated
    out=[];at=first
    while True:
        ref,l,kl,flags=struct.unpack_from('<QHHH',h,at);assert l>=16 and at+l<=used
        key=bytes(h[at+16:at+16+kl]);child=struct.unpack_from('<Q',h,at+l-8)[0] if flags&1 else None
        term=bool(flags&2);assert bool(child is not None)==bool(internal)
        name=None if term else key[66:].decode('utf-16le')
        out.append((at,l,ref,key,name,child))
        at+=l
        if term:assert at==used;break
    names=[e[4] for e in out if e[4] is not None];assert names==sorted(names,key=str.upper)
    return first,used,allocated,internal,out

def mapped_runs(img):
    text=vm.run('ntfscluster','-F','/'+DIR,img,capture_output=True,text=True).stdout
    alloc=text.split('0xa0 - non-resident')[1].split('0xb0')[0]
    return [(int(v)*B,int(l)*B,int(k)*B) for v,l,k in re.findall(r'^\s*(\d+)\s+(\d+)\s+(\d+)\s*$',alloc,re.M)]

def route(img,name=NAME,require_room=True,min_depth=1):
    num=rt.inode(img,DIR);loc,rs=rt.record_loc(img,num);raw=img.read_bytes();rec=decode(raw[loc:loc+rs],b'FILE')
    root_at=next(at for typ,at,l in attrs(rec) if typ==0x90);root=value(rec,root_at)
    bitmap_at=next(at for typ,at,l in attrs(rec) if typ==0xb0);bitmap=value(rec,bitmap_at)
    runs=mapped_runs(img);assert runs
    def phys(vcn):
        off=vcn*B
        for v,l,n in runs:
            if v<=off and off+B<=v+n:return l+off-v
        raise AssertionError('unmapped child')
    node=root;header=16;visited=[]
    while True:
        first,used,allocated,internal,entries=node_entries(node,header)
        if not internal:
            assert len(visited)>=min_depth, f"index depth {len(visited)} below required {min_depth}"
            if require_room:assert used+((16+66+2*len(name)+7)//8)*8<=allocated
            return num,loc,rs,visited[-1],phys(visited[-1]),bitmap_at,bitmap,runs
        chosen=None
        for at,l,ref,key,n,child in entries:
            assert n is None or n.upper()!=name.upper()
            if n is None or n.upper()>name.upper():chosen=child;break
        assert chosen is not None and chosen not in visited and bitmap[chosen//8]&(1<<(chosen%8))
        visited.append(chosen);disk=phys(chosen);node=decode(raw[disk:disk+B],b'INDX');assert struct.unpack_from('<Q',node,16)[0]==chosen;header=24

def header(img,base,previous=False):
    generation,state,slot=jt.latest(img,base)
    if previous:slot=1-slot
    raw=img.read_bytes();h=raw[base+slot*B:base+(slot+1)*B]
    assert h[:8]==b'RNTFSU01' and jt.crc32c(h[:-4])==struct.unpack_from('<I',h,B-4)[0]
    state=struct.unpack_from('<I',h,12)[0];count=struct.unpack_from('<I',h,68)[0];num=struct.unpack_from('<Q',h,72)[0];seq=struct.unpack_from('<H',h,80)[0]
    par,pseq=struct.unpack_from('<QQ',h,88);kind=struct.unpack_from('<I',h,104)[0]
    entries=[struct.unpack_from('<QII',h,128+i*16) for i in range(count)]
    old=[raw[base+(2+i)*B:base+(3+i)*B] for i in range(count)]
    new=[raw[base+(2+count+i)*B:base+(3+count+i)*B] for i in range(count)]
    for (disk,c,nc),a,b in zip(entries,old,new):assert jt.crc32c(a)==c and jt.crc32c(b)==nc
    return state,kind,num,seq,par,pseq,entries,old,new

def make_record(rs,num,seq,marker,security,time,key):
    # Independently construct NTFS FILE header, resident SI/FN/DATA, END and
    # USA. No byte of the Rust output is used other than semantic timestamp.
    rec=bytearray(rs);rec[:4]=b'FILE';count=rs//512+1;first=(48+count*2+7)//8*8
    struct.pack_into('<HH',rec,4,48,count);struct.pack_into('<HHHH',rec,16,seq,1,first,1)
    struct.pack_into('<I',rec,28,rs);struct.pack_into('<H',rec,40,3);struct.pack_into('<I',rec,44,num);struct.pack_into('<H',rec,48,marker)
    si=bytearray(72);struct.pack_into('<QQQQI',si,0,time,time,time,time,0x20);struct.pack_into('<I',si,52,security)
    at=first
    for typ,inst,indexed,val in [(0x10,0,0,si),(0x30,1,1,key),(0x80,2,0,b'')]:
        al=(24+len(val)+7)//8*8
        struct.pack_into('<II',rec,at,typ,al);struct.pack_into('<H',rec,at+14,inst);struct.pack_into('<IH',rec,at+16,len(val),24);rec[at+22]=indexed;rec[at+24:at+24+len(val)]=val;at+=al
    struct.pack_into('<I',rec,at,0xffffffff);struct.pack_into('<I',rec,24,at+8)
    return rt.seal(rec)

def oracle(seed,hdr):
    state,kind,num,seq,par,pseq,entries,old,new=hdr
    assert kind==10 and len(entries)==4 and state in (1,2)
    parent,ploc,rs,vcn,disk,_,_,_=route(seed);assert parent==par
    target,_=rt.record_loc(seed,num);dirty,_=rt.record_loc(seed,3);bitmap=ct.bitmap_loc(seed,num)
    plan=[dirty//B*B,target//B*B,bitmap//B*B,disk]
    assert [x[0] for x in entries]==plan
    raw=seed.read_bytes()
    for d,b in zip(plan,old):assert raw[d:d+B]==b
    parent_rec=decode(raw[ploc:ploc+rs],b'FILE');assert struct.unpack_from('<H',parent_rec,16)[0]==pseq
    si=next(value(parent_rec,a) for typ,a,l in attrs(parent_rec) if typ==0x10);security=struct.unpack_from('<I',si,52)[0]
    oldrec=old[1][target%B:target%B+rs]
    if not any(oldrec):expected_seq,marker=1,1
    else:
        r=decode(oldrec,b'FILE');assert not struct.unpack_from('<H',r,22)[0]&1
        expected_seq=(struct.unpack_from('<H',r,16)[0]+1)&65535;expected_seq=1 if expected_seq in (0,65535) else expected_seq;marker=struct.unpack_from('<H',r,struct.unpack_from('<H',r,4)[0])[0]
    assert seq==expected_seq
    newrec=decode(new[1][target%B:target%B+rs],b'FILE');si=next(value(newrec,a) for typ,a,l in attrs(newrec) if typ==0x10);time=struct.unpack_from('<Q',si)[0]
    encoded=NAME.encode('utf-16le');key=bytearray(66+len(encoded));struct.pack_into('<QQQQQ',key,0,par|(pseq<<48),time,time,time,time);struct.pack_into('<I',key,56,0x20);key[64]=len(NAME);key[65]=1;key[66:]=encoded
    expected_target=bytearray(old[1]);expected_target[target%B:target%B+rs]=make_record(rs,num,seq,marker,security,time,key);assert new[1]==expected_target
    exp_bitmap=bytearray(old[2]);mask=1<<(num%8);assert not exp_bitmap[bitmap%B]&mask;exp_bitmap[bitmap%B]|=mask;assert new[2]==exp_bitmap
    leaf=decode(old[3],b'INDX');assert struct.unpack_from('<Q',leaf,16)[0]==vcn
    _,used,allocated,internal,entries_=node_entries(leaf,24);assert not internal
    at=next(p for p,l,r,k,n,c in entries_ if n is None or n.upper()>NAME.upper())
    kl=len(key);entry_len=(16+kl+7)//8*8;assert used+entry_len<=allocated
    new_entry=bytearray(entry_len);struct.pack_into('<QHHH',new_entry,0,num|(seq<<48),entry_len,kl,0);new_entry[16:16+kl]=key
    leaf[24+at+entry_len:24+used+entry_len]=leaf[24+at:24+used];leaf[24+at:24+at+entry_len]=new_entry;struct.pack_into('<I',leaf,28,used+entry_len)
    assert new[3]==rt.seal(leaf), 'exact independent INDX insert + USA mismatch'
    expected_dirty=bytearray(old[0]);rt.dirty(expected_dirty,dirty%B,rs);assert new[0]==expected_dirty
    print('Independent whole-block MFT construction, exact INDX sorted insert/USA, routed VCN, single bitmap bit and dirty record verified.')
    return plan

def patch_at(img,off,data):
    vm.regular(img)
    with img.open('r+b') as f:f.seek(off);f.write(data);f.flush();vm.os.fsync(f.fileno())

def corruption_tests(root,clean):
    _,loc,rs,vcn,leaf,bitmap_at,_,_=route(clean)
    for label in ('usa','bitmap','crosslink'):
        d,img=jt.new_guest_dir(root,'refuse-'+label,clean);raw=img.read_bytes()
        if label=='usa':patch_at(img,leaf+510,bytes([raw[leaf+510]^1]))
        elif label=='bitmap':
            rec=decode(raw[loc:loc+rs],b'FILE');_,vo=struct.unpack_from('<IH',rec,bitmap_at+16);byte=bitmap_at+vo+vcn//8
            rec[byte]&=~(1<<(vcn%8));patch_at(img,loc,rt.seal(rec))
        else:
            num=rt.inode(clean,'reserve/crosslink-src');src,sz=rt.record_loc(clean,num);rec=decode(raw[src:src+sz],b'FILE')
            a=next(a for typ,a,l in attrs(rec) if typ==0x80);assert rec[a+8]==1
            at=a+struct.unpack_from('<H',rec,a+32)[0];nb=rec[at]&15;ob=rec[at]>>4;assert ob>0 and int.from_bytes(rec[at+1:at+1+nb],'little')==1
            rec[at+1+nb:at+1+nb+ob]=(leaf//B).to_bytes(ob,'little',signed=True);patch_at(img,src,rt.seal(rec))
        before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
        print('Malformed '+label+' refusal: complete image including journal unchanged.')

def main():
    if vm.os.geteuid()==0:raise RuntimeError('No host root')
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='index-create-',dir=vm.TMP) as path:
        root=pathlib.Path(path);d=root/'native-prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2)
        log=d/'prep.log';vm.qemu(vm.initramfs('index-create-prep',d),[seed],log,writable=True);assert 'INDEX_PREP=PASS' in log.read_text();vm.persist(log,'index-create-prep')
        source_hash=vm.sha(seed)
        runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1]
        d,clean=jt.new_guest_dir(root,'clean',seed);guest('base',clean);assert jt.latest(clean,jbase)[1]==0;baseline=jt.normalized(clean,jbase)
        d,success=jt.new_guest_dir(root,'success',clean);guest('success',success)
        hdr=header(success,jbase,previous=True);plan=oracle(clean,hdr);old,new=hdr[-2:]
        expected=baseline.copy()
        for i in range(1,4):expected[plan[i]:plan[i]+B]=new[i]
        assert jt.normalized(success,jbase)==expected
        print('Actual success: every nonjournal byte exact, native reopen PASS.')
        # Actual request ordinal cannot assume one request per log block:
        # old/new contiguous payload runs may be merged/reordered by QEMU.
        # No target writes are permitted until all payloads and PREPARED
        # are durable; once published, live target order is still serial.
        original_gen=jt.latest(clean,jbase)[0]
        clean_raw=clean.read_bytes();observed=set();reverse_done=False;forged_done=False;finished=False
        for ordinal in range(1,64):
            d,failed=jt.new_guest_dir(root,'write-'+str(ordinal),clean)
            cut=guest('fail',failed,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True,allow_complete=True)
            generation,st,slot=jt.latest(failed,jbase);pending=jt.normalized(failed,jbase);raw=failed.read_bytes()
            src=failed
            # Only the four old+four new payload blocks and two headers are
            # used for kind10; the unused journal tail remains exact.
            assert raw[jbase+10*B:jbase+jt.JLEN]==clean_raw[jbase+10*B:jbase+jt.JLEN]
            if generation==original_gen:
                observed.add('unpublished');assert cut and st==0 and pending==baseline
                # Either payload run may have partially reached the disk.
                # Arbitrary old-image subset is permitted, never an unrelated block.
                for i in range(4):
                    off=jbase+(2+i)*B;got=raw[off:off+B]
                    assert all(x==a or x==b for x,a,b in zip(got,clean_raw[off:off+B],old[i]))
                exp=baseline;recover='old'
            elif st==1:
                observed.add('prepared');assert cut and generation==original_gen+1
                hdr=header(failed,jbase);plan=oracle(clean,hdr);old,new=hdr[-2:]
                # Every live target is old/new in exact prefix order. The
                # sole final target flush/commit ordering is unchanged.
                prefixes=[];candidate=baseline.copy()
                for i in range(5):
                    if pending==candidate:prefixes.append(i)
                    if i<4:candidate[plan[i]:plan[i]+B]=new[i]
                assert prefixes,'Published targets violated serial prefix order'
                applied=max(prefixes);exp=baseline;recover='old'
                if applied==4 and not reverse_done:
                    reverse_done=True
                    d,interrupted=jt.new_guest_dir(root,'interrupted-rollback',failed)
                    guest('recovery-fail',interrupted,rt.config(d/'fault.conf',plan[3]//512),cut=True)
                    want=pending.copy();want[plan[1]:plan[1]+B]=old[1];want[plan[2]:plan[2]+B]=old[2]
                    assert jt.normalized(interrupted,jbase)==want;src=interrupted
                    d,torn=jt.new_guest_dir(root,'torn-sector-overlay',failed)
                    for i in (0,1,3):
                        mixed=b''.join((old[i] if sec%2 else new[i])[sec*512:(sec+1)*512] for sec in range(8));patch_at(torn,plan[i],mixed)
                    guest('old',torn);assert jt.normalized(torn,jbase)==baseline
                    print('Independent mixed-sector torn FILE/INDX old-overlay recovery exact.')
                    d,bad=jt.new_guest_dir(root,'bad-byte-overlay',failed)
                    off=next(k for k in range(B) if old[3][k]==new[3][k]);patch_at(bad,plan[3]+off,bytes([old[3][off]^0xff]));before=vm.sha(bad)
                    guest('recovery-refuse',bad);assert vm.sha(bad)==before
                    print('Recovery refuses current bytes neither old nor new, no writes.')
                if not forged_done:
                    forged_done=True
                    d,bad=jt.new_guest_dir(root,'forged-leaf-route',failed)
                    _,_,_,_,_,_,_,runs=route(clean);other=next(l+off for v,l,n in runs for off in range(0,n,B) if l+off!=plan[3])
                    rawbad=bad.read_bytes();block=rawbad[other:other+B];assert block[:4]==b'INDX'
                    _,_,header_slot=jt.latest(bad,jbase);head=bytearray(rawbad[jbase+header_slot*B:jbase+(header_slot+1)*B]);c=jt.crc32c(block)
                    struct.pack_into('<QII',head,128+3*16,other,c,c);struct.pack_into('<I',head,B-4,jt.crc32c(head[:-4]))
                    patch_at(bad,jbase+(2+3)*B,block);patch_at(bad,jbase+(2+4+3)*B,block);patch_at(bad,jbase+header_slot*B,head)
                    before=vm.sha(bad);guest('recovery-refuse',bad);assert vm.sha(bad)==before
                    print('Forged CRC-valid wrong-leaf plan rejected by independent route; exact image untouched.')
            elif st==2 or (st==0 and generation==original_gen+3):
                observed.add('committed' if st==2 else 'clean')
                assert generation==original_gen+(2 if st==2 else 3)
                hdr=header(failed,jbase,previous=(st==0));assert hdr[0]==2
                plan=oracle(clean,hdr);old,new=hdr[-2:]
                exp=baseline.copy()
                for i in range(1,4):exp[plan[i]:plan[i]+B]=new[i]
                dirty=exp.copy();dirty[plan[0]:plan[0]+B]=new[0]
                assert pending==exp or (st==2 and pending==dirty)
                if not cut:
                    assert st==0 and pending==exp
                    finished=True;print('All actual write ordinals 1..%d exercised, next ordinal completed.'%(ordinal-1))
                recover='new'
            else:raise AssertionError((generation,st,ordinal))
            d,recovered=jt.new_guest_dir(root,'recover-'+str(ordinal),src)
            guest(recover,recovered)
            assert jt.latest(recovered,jbase)[1]==0 and jt.normalized(recovered,jbase)==exp
            print('Exact raw rollback/finalization after write ordinal',ordinal)
            if finished:break
        assert finished and observed=={'unpublished','prepared','committed','clean'} and reverse_done and forged_done
        corruption_tests(root,clean)
        assert vm.sha(seed)==source_hash
    print('INDEX_CREATE_SUITE=PASS: all original synthetic images unchanged.')
if __name__=='__main__':main()
