#!/usr/bin/env python3
"""Actual atomic resident rename-over-existing, independent raw journal oracle."""
import argparse,pathlib,tempfile,struct,os,importlib.util
import run as vm
def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
a=load('allocation-test');jt,rt,ct=a.jt,a.rt,a.ct;lh=load('hardlink-write-test');ms=load('metadata-fault-sweep');B=4096
SRC='sandbox/source.tmp';DST='sandbox/final.txt'
def guest(mode,img,cfg=None,cut=False,allow_complete=False):
    d=img.parent;kind='replace-'+mode;log=d/(mode+'.log')
    vm.qemu(vm.initramfs(kind,d),[img],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None,
            completed_marker='METADATA_FAULT_SWEEP_COMPLETE' if allow_complete else None)
    out=log.read_text();actual='JOURNAL_POWER_CUT_READY' in out
    if cut and not (allow_complete and 'METADATA_FAULT_SWEEP_COMPLETE' in out):assert actual
    else:assert 'REPLACE_GUEST=PASS' in out
    vm.persist(log,kind);return actual
def replace_attr(rec,pos,oldattr,value):
    vo=struct.unpack_from('<H',oldattr,20)[0]
    newattr=bytearray(lh.align(vo+len(value)));newattr[:vo]=oldattr[:vo];newattr[vo:vo+len(value)]=value
    struct.pack_into('<I',newattr,4,len(newattr));struct.pack_into('<I',newattr,16,len(value))
    used=struct.unpack_from('<I',rec,24)[0];tail=rec[pos+len(oldattr):used];nu=used-len(oldattr)+len(newattr)
    assert nu<=len(rec);rec[pos:nu]=newattr+tail
    if nu<used:rec[nu:used]=bytes(used-nu)
    struct.pack_into('<I',rec,24,nu)
def parent_exact(rec,sref,vref,key):
    pos,attr=a.get_attr(rec,0x90,'$I30');value_len,vo=struct.unpack_from('<IH',attr,16)
    root=bytearray(attr[vo:vo+value_len]);first,used,allocated=struct.unpack_from('<III',root,16)
    assert first==16 and used==allocated==len(root)-16
    at=16+first;entries=[];removed=set();terminal=None
    while at<len(root):
        r,l,kl,flags=struct.unpack_from('<QHHH',root,at);assert l>=16 and at+l<=len(root)
        e=root[at:at+l]
        if flags==2:terminal=e;assert at+l==len(root);break
        assert flags==0
        if r==sref or r==vref:assert r not in removed;removed.add(r)
        else:entries.append((e[16+66:16+kl].decode('utf-16le'),e))
        at+=l
    assert removed=={sref,vref} and terminal is not None
    l=lh.align(16+len(key));e=bytearray(l);struct.pack_into('<QHHH',e,0,sref,l,len(key),0);e[16:16+len(key)]=key
    entries.append((key[66:].decode('utf-16le'),e));entries.sort(key=lambda x:x[0].upper())
    value=bytearray(root[:32])+b''.join(e for _,e in entries)+terminal
    new_used=len(value)-16;struct.pack_into('<II',value,20,new_used,new_used)
    replace_attr(rec,pos,attr,value);return rt.seal(rec)
def oracle(seed,img,base,slot=None):
    state,kind,num,seq,par,pseq,entries,old,new=ct.header(img,base,slot)
    assert kind==54 and len(entries)==5 and num==rt.inode(seed,SRC)
    if slot is None:slot=jt.latest(img,base)[2]
    raw=img.read_bytes();victim,vseq,wlen=struct.unpack_from('<QQI',raw,base+slot*B+108);assert victim==rt.inode(seed,DST) and wlen==0
    at,rs=rt.record_loc(seed,num);va,_=rt.record_loc(seed,victim);pa,_=rt.record_loc(seed,par);dirty,_=rt.record_loc(seed,3);bitmap=ct.bitmap_loc(seed,victim)
    plan=[x//B*B for x in (dirty,at,pa,va,bitmap)];assert len(set(plan))==5 and [e[0] for e in entries]==plan
    raw=seed.read_bytes()
    for disk,b in zip(plan,old):assert raw[disk:disk+B]==b
    s0=rt.decoded(old[1],at%B,rs);s1=rt.decoded(new[1],at%B,rs)
    v0=rt.decoded(old[3],va%B,rs);v1=rt.decoded(new[3],va%B,rs)
    for r,val in ((s0,b'source-data'),(s1,b'source-data'),(v0,b'victim-old'),(v1,b'victim-old')):
        o,n=rt.attr_value(r,0x80);assert r[o:o+n]==val
    assert struct.unpack_from('<HH',s0,16)==struct.unpack_from('<HH',s1,16)==(seq,1)
    assert struct.unpack_from('<HH',v0,16)==(vseq,1);nextseq=(vseq+1)&65535;nextseq=1 if nextseq in (0,65535) else nextseq
    assert struct.unpack_from('<HH',v1,16)==(nextseq,0) and struct.unpack_from('<H',v1,22)==(0,)
    p0,fn0=a.get_attr(s0,0x30);_,fn1=a.get_attr(s1,0x30);_,vn=a.get_attr(v0,0x30)
    def val(attr):n,vo=struct.unpack_from('<IH',attr,16);return attr[vo:vo+n]
    k0,k1,vk=map(val,(fn0,fn1,vn))
    assert k0[66:].decode('utf-16le')=='source.tmp' and k1[66:].decode('utf-16le')==vk[66:].decode('utf-16le')=='final.txt'
    assert k0[:24]==k1[:24] and k0[32:64]==k1[32:64] and struct.unpack_from('<Q',k1)[0]==par|(pseq<<48)
    o,n=rt.attr_value(s0,0x10);nn,n2=rt.attr_value(s1,0x10);assert o==nn and n==n2==72
    oo=struct.unpack_from('<QQQQ',s0,o);newt=struct.unpack_from('<QQQQ',s1,nn)
    assert oo[:2]==newt[:2] and oo[3]==newt[3] and 0<newt[2]<2**63 and struct.unpack_from('<Q',k1,24)[0]==newt[2]
    struct.pack_into('<Q',s0,o+16,newt[2]);replace_attr(s0,p0,fn0,k1)
    want=bytearray(old[1]);want[at%B:at%B+rs]=rt.seal(s0);assert want==new[1]
    struct.pack_into('<HH',v0,16,nextseq,0);struct.pack_into('<H',v0,22,0)
    want=bytearray(old[3]);want[va%B:va%B+rs]=rt.seal(v0);assert want==new[3]
    want=bytearray(old[2]);want[pa%B:pa%B+rs]=parent_exact(rt.decoded(old[2],pa%B,rs),num|(seq<<48),victim|(vseq<<48),k1);assert want==new[2]
    want=bytearray(old[4]);mask=1<<(victim%8);assert want[bitmap%B]&mask;want[bitmap%B]&=~mask;assert want==new[4]
    want=bytearray(old[0]);rt.dirty(want,dirty%B,rs);assert want==new[0]
    print('Independent entire source FILE/parent I30/victim inactive FILE/MFT bitmap/dirty raw old/new reconstruction.',flush=True)
    return state,plan,old,new
def prepare(root):
    d=root/'native-prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2)
    log=d/'prep.log';vm.qemu(vm.initramfs('alloc-prep-cross',d),[seed],log,writable=True);assert 'ALLOC_PREP=PASS' in log.read_text()
    before=vm.sha(seed);runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;base=runs[0][1]
    _,clean=jt.new_guest_dir(root,'init',seed);guest('init',clean)
    vol=a.RawVolume(clean);nodes=[rt.inode(clean,x) for x in ('sandbox',SRC,DST)]
    assert len({vol.location(n)//B for n in nodes})==3
    assert vm.sha(seed)==before and jt.latest(clean,base)[1]==0;return clean,base
def corrupt(root,seed,base):
    for ordinal in range(1,16):
        d,img=jt.new_guest_dir(root,f'pending-{ordinal}',seed)
        guest('fail',img,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True,allow_complete=True)
        if jt.latest(img,base)[1]==1:break
        import shutil;shutil.rmtree(d)
    else:raise AssertionError('No actual PREPARED cut')
    assert oracle(seed,img,base)[0]==1
    _,bad=jt.new_guest_dir(root,'bad-victim-sequence',img)
    slot=jt.latest(bad,base)[2];hdr_at=base+slot*B;hdr=bytearray(bad.read_bytes()[hdr_at:hdr_at+B])
    seq=struct.unpack_from('<Q',hdr,116)[0];struct.pack_into('<Q',hdr,116,seq+1);struct.pack_into('<I',hdr,B-4,jt.crc32c(hdr[:-4]))
    with vm.regular(bad).open('r+b') as f:f.seek(hdr_at);f.write(hdr);f.flush();os.fsync(f.fileno())
    before=vm.sha(bad);guest('recovery-fail',bad,cut=True);assert vm.sha(bad)==before
    print('Checksum-consistent dishonest victim sequence refused SHA-identically.',flush=True)
    _,bad=jt.new_guest_dir(root,'bad-source-bit',seed);source=rt.inode(seed,SRC);off=ct.bitmap_loc(seed,source);raw=bad.read_bytes()
    a.write_patch(bad,off,bytes([raw[off]&~(1<<(source%8))]));before=vm.sha(bad);guest('refuse',bad);assert vm.sha(bad)==before
    print('Source allocation bit mismatch refused, SHA unchanged.',flush=True)
def main():
    p=argparse.ArgumentParser();p.add_argument('--smoke-only',action='store_true');args=p.parse_args()
    if os.geteuid()==0:raise RuntimeError('Never host root')
    os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='replace-',dir=vm.TMP) as path:
        root=pathlib.Path(path);seed,base=prepare(root);before=vm.sha(seed)
        _,smoke=jt.new_guest_dir(root,'smoke',seed);guest('smoke',smoke);assert vm.sha(seed)==before
        if not args.smoke_only:
            ms.sweep(root,seed,base,'replace',guest,'fail','old','new','recovery-fail',lambda img,slot=None:oracle(seed,img,base,slot),rollback_order=[4,3,2,1])
            corrupt(root,seed,base)
        assert vm.sha(seed)==before;print('REPLACE_SUITE=PASS: all original synthetic images unchanged.')
if __name__=='__main__':main()
