#!/usr/bin/env python3
"""One-cluster kernel allocation, actual private QEMU + independent raw NTFS oracle.
No host mounts/modules/devices. Run with RNTFS_CPUSET=8-9.
"""
import argparse, importlib.util, pathlib, os, re, shutil, struct, tempfile
import run as vm

def load(name):
    sp=importlib.util.spec_from_file_location(name,pathlib.Path(__file__).with_name(name+'.py'))
    mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod);return mod
jt=load('journal-test');rt=load('resident-test');ct=load('create-test')
B=4096;OFFSET=700;SIZE=708;PAYLOAD=b'NEWDATA!';TARGET='sandbox/alloc.txt';TRUNC='sandbox/truncate.txt'

def guest(variant,disk,cfg=None,cut=False):
    d=disk.parent;arc=vm.initramfs('allocate-'+variant,d);log=d/(variant+'.log')
    vm.qemu(arc,[disk],log,writable=True,fault_config=cfg,cut_marker='JOURNAL_POWER_CUT_READY' if cut else None)
    if cut:assert 'JOURNAL_POWER_CUT_READY' in log.read_text()
    else:assert 'ALLOC_GUEST=PASS' in log.read_text()
    vm.persist(log,'allocate-'+variant)

def attrs(rec):
    off=struct.unpack_from('<H',rec,20)[0];used=struct.unpack_from('<I',rec,24)[0]
    while off<used:
        k,l=struct.unpack_from('<II',rec,off)
        if k==0xffffffff:break
        assert l>=24 and l%8==0 and off+l<=used
        a=rec[off:off+l];n=a[9];no=struct.unpack_from('<H',a,10)[0]
        yield off,k,a,a[no:no+2*n].decode('utf-16le') if n else ''
        off+=l

def get_attr(rec,typ,name=''):
    found=[(off,a) for off,k,a,n in attrs(rec) if k==typ and n==name];assert len(found)==1,found
    return found[0]

def runlist(a):
    assert a[8]==1
    at=struct.unpack_from('<H',a,32)[0];physical=0;logical=struct.unpack_from('<Q',a,16)[0];out=[]
    while a[at]:
        h=a[at];at+=1;nb=h&15;ob=h>>4;assert 1<=nb<=8 and ob<=8
        count=int.from_bytes(a[at:at+nb],'little');at+=nb;assert count>0
        lcn=None
        if ob:
            physical+=int.from_bytes(a[at:at+ob],'little',signed=True);assert physical>=0;lcn=physical
        at+=ob;assert at<len(a)
        out.append((logical,lcn,count));logical+=count
    assert logical==struct.unpack_from('<Q',a,24)[0]+1 or not out
    return out

def stream_location(runs,off):
    for v,l,n in runs:
        if v*B<=off<(v+n)*B:
            assert l is not None
            return l*B+off-v*B
    raise AssertionError('unmapped byte')

def loc(pairs,rs,n):
    logical=n*rs
    for v,l,k in pairs:
        if v<=logical and logical+rs<=v+k:return l+logical-v
    raise AssertionError('MFT slot outside map')

class RawVolume:
    """Independent Python runlist, MFT bitmap, in-use and owner oracle."""
    def __init__(self,img):
        self.img=img;self.raw=img.read_bytes();self.rs,self.mft=rt.mftmap(img);assert self.rs==1024
        self.total=struct.unpack_from('<Q',self.raw,40)[0]*512//B
        mft=self.record(0);_,a=get_attr(mft,0x80);self.n=struct.unpack_from('<Q',a,56)[0]//self.rs
        _,b=get_attr(mft,0xb0);self.mftbits=runlist(b)
        _,a=get_attr(self.record(6),0x80);self.bits=runlist(a)
    def location(self,n):return loc(self.mft,self.rs,n)
    def record(self,n):return rt.decoded(self.raw,self.location(n),self.rs)
    def bit_location(self,n):return stream_location(self.bits,n//8)
    def bit(self,n):return bool(self.raw[self.bit_location(n)]&(1<<(n%8)))
    def first_free(self):return next(n for n in range(16,self.total-1) if not self.bit(n))
    def owners(self):
        for n in range(self.n):
            at=self.location(n);raw=self.raw[at:at+self.rs];used=bool(self.raw[stream_location(self.mftbits,n//8)]&(1<<(n%8)))
            if raw[:4]==b'\0'*4:assert not used;continue
            rec=self.record(n);active=bool(struct.unpack_from('<H',rec,22)[0]&1);assert active==used,(n,active,used)
            if not active:continue
            for _,k,a,name in attrs(rec):
                assert k!=0x20
                if a[8]:
                    for v,l,num in runlist(a):
                        if l is not None:yield (n,k,name,l,num)
    def assert_free(self,lcn):
        assert not self.bit(lcn)
        assert not [r for r in self.owners() if r[3]<=lcn<r[3]+r[4]],lcn

def actual_bytes(post=False):
    b=bytearray(SIZE);b[:4]=b'base';b[OFFSET:OFFSET+len(PAYLOAD)]=PAYLOAD
    if post:b[4:8]=b'POST'
    return bytes(b)

def key_in_parent(rec,number,seq,key):
    _,a=get_attr(rec,0x90,'$I30');n,vo=struct.unpack_from('<IH',a,16);h=a[vo+16:vo+n]
    pos,used,allocated=struct.unpack_from('<III',h);found=[]
    while pos<used:
        ref,l,kl,flags=struct.unpack_from('<QHHH',h,pos)
        assert l>=16 and pos+l<=used
        if flags==2:break
        if ref==number|(seq<<48):found.append(h[pos+16:pos+16+kl])
        pos+=l
    assert found==[key]

def oracle(seed,failed,base,hdr,slot=None):
    state,kind,num,seq,par,pseq,entries,old,new=hdr
    assert kind==7 and len(entries)==5 and state in (1,2)
    raw=failed.read_bytes()
    if slot is None:slot=jt.latest(failed,base)[2]
    assert struct.unpack_from('<QQI',raw,base+slot*B+108)==(SIZE,OFFSET,len(PAYLOAD))
    vol=RawVolume(seed);target=vol.location(num);parent=vol.location(par);dirty=vol.location(3);rs=vol.rs
    nr=rt.decoded(new[3],target%B,rs)
    assert struct.unpack_from('<HH',nr,16)==(seq,1)
    _,a=get_attr(nr,0x80);assert a[8]==1 and a[9]==0 and struct.unpack_from('<H',a,12)[0]==0
    assert struct.unpack_from('<QQ',a,16)==(0,0)
    assert struct.unpack_from('<QQQ',a,40)==(B,SIZE,SIZE)
    runs=runlist(a);assert len(runs)==1 and runs[0][0]==0 and runs[0][2]==1
    lcn=runs[0][1];assert lcn==vol.first_free();vol.assert_free(lcn)
    bit=vol.bit_location(lcn);plan=[dirty//B*B,lcn*B,bit//B*B,target//B*B,parent//B*B]
    assert [x[0] for x in entries]==plan and len(set(plan))==5
    for disk,a0 in zip(plan,old):assert vol.raw[disk:disk+B]==a0
    assert old[1]==bytes((i%251)+1 for i in range(B)) # stale free cluster seeded below
    assert new[1]==actual_bytes()+bytes(B-SIZE)
    expected_bitmap=bytearray(old[2]);assert expected_bitmap[bit%B]&(1<<(lcn%8))==0
    expected_bitmap[bit%B]|=1<<(lcn%8);assert new[2]==expected_bitmap
    at,n=rt.attr_value(nr,0x30);key=nr[at:at+n];assert struct.unpack_from('<QQ',key,40)==(B,SIZE)
    assert struct.unpack_from('<Q',key,0)[0]==(par|(pseq<<48))
    si_at,_=rt.attr_value(nr,0x10);assert nr[si_at+8:si_at+24]==key[16:32]
    key_in_parent(rt.decoded(new[4],parent%B,rs),num,seq,key)
    oldrec=rt.decoded(old[3],target%B,rs);at,n=rt.attr_value(oldrec,0x80);assert oldrec[at:at+n]==b'base'
    for i,where in [(3,target),(4,parent)]:
        off=where%B;assert new[i][:off]==old[i][:off] and new[i][off+rs:]==old[i][off+rs:]
    expected_dirty=bytearray(old[0]);rt.dirty(expected_dirty,dirty%B,rs);assert expected_dirty==new[0]
    print('Independent old/new oracle: one free cluster, all active run owners absent, zero gap/slack, exact bit, DATA alloc/init/size, SI/FN, duplicated I30, dirty and other record bytes correct.')
    return plan

def native_bytes(img,baseline):
    first=actual_bytes(True)
    assert vm.run('ntfscat',img,'/'+TARGET,capture_output=True).stdout==first
    second=bytearray(B);second[:4]=b'KEEP';second[4090:4094]=b'LAST'
    assert vm.run('ntfscat',img,'/'+TRUNC,capture_output=True).stdout==second
    vol=RawVolume(img);old=RawVolume(baseline);allocated=[]
    for name,size,expected in [(TARGET,SIZE,first),(TRUNC,B,bytes(second))]:
        num=rt.inode(img,name);_,a=get_attr(vol.record(num),0x80)
        assert struct.unpack_from('<QQQ',a,40)==(B,size,size)
        runs=runlist(a);assert len(runs)==1 and runs[0][2]==1
        lcn=runs[0][1];assert vol.bit(lcn);old.assert_free(lcn)
        assert lcn==next(n for n in range(16,old.total-1) if not old.bit(n) and n not in allocated)
        allocated.append(lcn)
        owners=[r for r in vol.owners() if r[3]<=lcn<r[3]+r[4]]
        assert owners==[(num,0x80,'',lcn,1)],owners
        assert vol.raw[lcn*B:(lcn+1)*B]==expected+bytes(B-size)
    assert [n for n in range(old.total) if old.bit(n)!=vol.bit(n)]==sorted(allocated)
    vm.run('ntfsfix','-n',img)
    print('Independent success proof: exactly two chosen free bitmap bits set; each new 1-cluster mapping has one owner and complete initialized/zero slack bytes.')

def write_patch(path,offset,data):
    with path.open('r+b') as f:f.seek(offset);f.write(data);f.flush();os.fsync(f.fileno())

def corrupt_used_candidate(root,clean):
    _,img=jt.new_guest_dir(root,'corrupt-occupied-bit',clean)
    vol=RawVolume(img);lcn=jt.mapping(img,'occupied.bin')[0][1]//B
    assert 16<=lcn<vol.total-1 and vol.bit(lcn)
    assert any(r[3]<=lcn<r[3]+r[4] for r in vol.owners())
    # Deliberately corrupt the disposable volume bitmap: allocator must
    # reach occupied.bin as its first apparently-clear bit, not choose a
    # different real free cluster and silently bypass the ownership proof.
    raw=bytearray(vol.raw)
    for n in range(16,lcn):raw[vol.bit_location(n)]|=1<<(n%8)
    raw[vol.bit_location(lcn)]&=~(1<<(lcn%8))
    write_patch(img,0,raw)
    bad=RawVolume(img);assert bad.first_free()==lcn and not bad.bit(lcn)
    assert any(r[3]<=lcn<r[3]+r[4] for r in bad.owners())
    before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
    print('Occupied ordinary data with CLEAR volume bitmap bit refused; whole image unchanged.')

def encode_runs(runs):
    out=bytearray();prev=0
    for v,l,count in runs:
        assert count>0
        length=count.to_bytes((count.bit_length()+7)//8,'little')
        if l is None:delta=b''
        else:
            diff=l-prev;prev=l
            width=next(n for n in range(1,9) if -(1<<(8*n-1))<=diff<(1<<(8*n-1)))
            delta=diff.to_bytes(width,'little',signed=True)
        out.append((len(delta)<<4)|len(length));out.extend(length);out.extend(delta)
    out.append(0);return bytes(out)

def replace_raw_runlist(img,disk,rec,off,a,encoded):
    ro=struct.unpack_from('<H',a,32)[0];new_len=(ro+len(encoded)+7)&~7
    new=bytearray(new_len);new[:ro]=a[:ro];new[ro:ro+len(encoded)]=encoded
    struct.pack_into('<I',new,4,new_len)
    used,allocated=struct.unpack_from('<II',rec,24);end=off+len(a);tail=rec[end:used]
    new_used=used-len(a)+new_len;assert new_used<=allocated
    rec[off:off+new_len]=new;rec[off+new_len:new_used]=tail
    if new_used<used:rec[new_used:used]=bytes(used-new_used)
    struct.pack_into('<I',rec,24,new_used);write_patch(img,disk,rt.seal(rec))

def corrupt_mft_extent(root,clean):
    _,img=jt.new_guest_dir(root,'corrupt-mft-extent-clear-bit',clean);vol=RawVolume(img)
    candidates=[max(16,l//B) for _,l,n in vol.mft if max(16,l//B)<(l+n)//B]
    assert candidates;lcn=min(candidates);assert vol.bit(lcn)
    raw=bytearray(vol.raw)
    for n in range(16,lcn):raw[vol.bit_location(n)]|=1<<(n%8)
    raw[vol.bit_location(lcn)]&=~(1<<(lcn%8));write_patch(img,0,raw)
    bad=RawVolume(img);assert bad.first_free()==lcn and any(r[0]==0 and r[3]<=lcn<r[3]+r[4] for r in bad.owners())
    before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
    print('CLEAR volume bitmap bit inside allocated $MFT data extent refused byte-identically.')

def corrupt_bitmap_owner(root,clean):
    _,img=jt.new_guest_dir(root,'corrupt-volume-bitmap-owner',clean);vol=RawVolume(img)
    candidate=vol.first_free();bitmap_lcn=vol.bit_location(candidate)//B
    # Claim the allocation bitmap physical block in an otherwise ordinary
    # occupied file. Its bit stays set, so checking only candidate freedom
    # is insufficient: modifying this bitmap block would clobber file data.
    num=rt.inode(img,'occupied.bin');rec=vol.record(num);off,a=get_attr(rec,0x80)
    runs=runlist(a);assert len(runs)==1 and runs[0][2]==1 and bitmap_lcn!=runs[0][1]
    replace_raw_runlist(img,vol.location(num),rec,off,a,encode_runs([(0,bitmap_lcn,1)]))
    bad=RawVolume(img);owners=[r for r in bad.owners() if r[3]<=bitmap_lcn<r[3]+r[4]]
    assert {r[0] for r in owners}=={6,num},owners
    before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
    print('Cross-linked volume bitmap block (ordinary DATA plus $Bitmap) refused byte-identically.')

def corrupt_badclus(root,clean):
    _,img=jt.new_guest_dir(root,'corrupt-badclus-clear-bit',clean)
    vol=RawVolume(img);lcn=vol.first_free();vol.assert_free(lcn)
    rec=vol.record(8);off,a=get_attr(rec,0x80,'$Bad');runs=runlist(a)
    assert len(runs)==1 and runs[0][0]==0 and runs[0][1] is None
    count=runs[0][2];assert 0<lcn<count-1
    # Inject a real physical bad-cluster mapping, while its volume bitmap
    # bit remains falsely clear. Preserve VCN length and named stream.
    encoded=encode_runs([(0,None,lcn),(lcn,lcn,1),(lcn+1,None,count-lcn-1)])
    replace_raw_runlist(img,vol.location(8),rec,off,a,encoded)
    bad=RawVolume(img);assert bad.first_free()==lcn and not bad.bit(lcn)
    assert any(r[0]==8 and r[2]=='$Bad' and r[3]==lcn and r[4]==1 for r in bad.owners())
    before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
    print('CLEAR volume bitmap bit physically owned by named $BadClus:$Bad refused; whole image unchanged.')

def corrupt_mft_bitmap(root,clean):
    _,img=jt.new_guest_dir(root,'corrupt-mft-in-use-bit',clean);vol=RawVolume(img)
    n=rt.inode(img,'occupied.bin');assert struct.unpack_from('<H',vol.record(n),22)[0]&1
    at=stream_location(vol.mftbits,n//8);assert vol.raw[at]&(1<<(n%8))
    write_patch(img,at,bytes([vol.raw[at]&~(1<<(n%8))]))
    before=vm.sha(img);guest('refuse',img);assert vm.sha(img)==before
    print('Active FILE record with false MFT bitmap bit refused; whole image unchanged.')

def corrupt_new_log(root,dirty_failure,jbase):
    _,img=jt.new_guest_dir(root,'corrupt-new-payload-valid-crc',dirty_failure)
    generation,state,slot=jt.latest(img,jbase);assert state==1
    raw=img.read_bytes();hdr=bytearray(raw[jbase+slot*B:jbase+(slot+1)*B]);count=struct.unpack_from('<I',hdr,68)[0];assert count==5
    # Modify only free-cluster slack in the logged NEW data picture and
    # repair both CRCs. Existing live data is still OLD (dirty write failed).
    # The independent reconstruction must reject nonzero slack despite CRC.
    at=jbase+(2+count+1)*B;data=bytearray(raw[at:at+B]);assert data[-1]==0;data[-1]=0xAA
    struct.pack_into('<I',hdr,128+1*16+12,jt.crc32c(data));struct.pack_into('<I',hdr,B-4,jt.crc32c(hdr[:-4]))
    write_patch(img,at,data);write_patch(img,jbase+slot*B,hdr)
    before=vm.sha(img);guest('recovery-refuse',img);assert vm.sha(img)==before
    print('Checksum-consistent dishonest NEW data/slack refused before any recovery write.')

def fault_suite(root,clean,jbase):
    baseline=jt.normalized(clean,jbase)
    # write_aio ordinals: 10 old/new payloads, prepared(11), dirty(12),
    # data(13), bitmap(14), target(15), parent(16), committed(17),
    # old dirty(18), clean(19). Durability barriers order allocation.
    scenarios=[('dirty',12,1,0,False),('data',13,1,1,False),('bitmap',14,1,2,False),
               ('target',15,1,3,False),('parent',16,1,4,False),('commit',17,1,5,False),
               ('dirty-clear',18,2,5,True),('clean-header',19,2,5,True)]
    # Prepared-publication error: no modification outside journal possible.
    d,failed=jt.new_guest_dir(root,'prepared-failure',clean)
    guest('fail',failed,ct.ordinal_conf(d/'fault.conf',11),cut=True)
    assert jt.latest(failed,jbase)[1]==0 and jt.normalized(failed,jbase)==baseline
    _,recovered=jt.new_guest_dir(root,'prepared-recover',failed);guest('recover-old',recovered)
    assert jt.latest(recovered,jbase)[1]==0 and jt.normalized(recovered,jbase)==baseline
    print('Prepared publication failure leaves original image intact.')
    dirty_failure=None
    for label,ordinal,expected_state,applied,committed in scenarios:
        d,failed=jt.new_guest_dir(root,label+'-failure',clean)
        guest('fail',failed,ct.ordinal_conf(d/'fault.conf',ordinal),cut=True)
        hdr=ct.header(failed,jbase);assert hdr[0]==expected_state,(label,hdr[0])
        plan=oracle(clean,failed,jbase,hdr);old,new=hdr[-2:]
        pending=baseline.copy()
        for i in range(applied):pending[plan[i]:plan[i]+B]=new[i]
        if label=='clean-header':pending[plan[0]:plan[0]+B]=old[0]
        assert jt.normalized(failed,jbase)==pending,(label,'actual write prefix')
        expected_new=baseline.copy()
        for i in range(1,5):expected_new[plan[i]:plan[i]+B]=new[i]
        src=failed
        if label=='dirty':dirty_failure=failed
        if label=='commit':
            d,interrupted=jt.new_guest_dir(root,'rollback-parent-failure',failed)
            guest('recovery-fail',interrupted,rt.config(d/'fault.conf',plan[4]//512),cut=True)
            assert jt.latest(interrupted,jbase)[1]==1
            # Reverse undo writes target before parent, and bitmap/data
            # MUST remain reserved/new until both mappings restored.
            pending[plan[3]:plan[3]+B]=old[3]
            assert jt.normalized(interrupted,jbase)==pending
            src=interrupted
        _,recovered=jt.new_guest_dir(root,label+'-recover',src)
        guest('recover-new' if committed else 'recover-old',recovered)
        assert jt.latest(recovered,jbase)[1]==0
        assert jt.normalized(recovered,jbase)==(expected_new if committed else baseline),(label,'whole-volume recovery')
        print('Exact whole-volume allocation '+('finalization' if committed else 'rollback')+' after '+label+' interruption.')
    assert dirty_failure is not None
    corrupt_new_log(root,dirty_failure,jbase)
    corrupt_used_candidate(root,clean);corrupt_badclus(root,clean);corrupt_mft_bitmap(root,clean)
    corrupt_mft_extent(root,clean);corrupt_bitmap_owner(root,clean)
    print('ALLOCATION_FAULT_SUITE=PASS including allocation-bit/active-file/BadClus/MFT-bit and dishonest-checksum log refusal.')

def prepare(root):
    d=root/'native-prep';d.mkdir();seed=d/'volume.img';vm.format_image(seed,64*1024**2)
    log=d/'prep.log';vm.qemu(vm.initramfs('alloc-prep',d),[seed],log,writable=True);assert 'ALLOC_PREP=PASS' in log.read_text()
    before=vm.sha(seed);runs=jt.mapping(seed,jt.JNAME);assert len(runs)==1 and runs[0][2]==jt.JLEN;jbase=runs[0][1]
    _,clean=jt.new_guest_dir(root,'init',seed);guest('init',clean)
    assert vm.sha(seed)==before and jt.latest(clean,jbase)[1]==0
    vol=RawVolume(clean);candidate=vol.first_free();vol.assert_free(candidate)
    with clean.open('r+b') as f:f.seek(candidate*B);f.write(bytes((i%251)+1 for i in range(B)));f.flush();os.fsync(f.fileno())
    print('Seeded previous bytes of independently proven free test cluster',candidate)
    return clean,jbase

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--smoke-only',action='store_true');parser.add_argument('--keep',action='store_true');a=parser.parse_args()
    if os.geteuid()==0:raise RuntimeError('Never run host script as root')
    os.chdir(vm.ROOT);os.environ.setdefault('RNTFS_CPUSET','8-9')
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError('No symlink directories')
        p.mkdir(exist_ok=True)
    vm.run('taskset','-c',os.environ['RNTFS_CPUSET'],'make','-j2')
    root=pathlib.Path(tempfile.mkdtemp(prefix='allocation-suite-',dir=vm.TMP));print('Private allocation suite',root,flush=True)
    passed=False
    try:
        clean,jbase=prepare(root);before=vm.sha(clean)
        _,success=jt.new_guest_dir(root,'success',clean);guest('success',success);native_bytes(success,clean)
        assert vm.sha(clean)==before
        print('ALLOCATION_SMOKE=PASS, original baseline untouched; Rust reopen/native remount and independent bytes.')
        if not a.smoke_only:
            fault_suite(root,clean,jbase)
            assert vm.sha(clean)==before
        passed=True
    finally:
        if passed and not a.keep:shutil.rmtree(root)
        else:print('Preserved disposable fixture',root,flush=True)
if __name__=='__main__':main()
