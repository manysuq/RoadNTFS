#!/usr/bin/env python3
"""Real QEMU gate for typed MFT ledger, guard, and canonical owner audit.
Only creates new regular images, instruments disposable source copies.
No user devices or production option. Compile/run using same RK_SWAP_*
and toolchain environment as ownership-swap/guest_swap_gate.py.
"""
from pathlib import Path
import tempfile,random,subprocess as sp,os,binascii,struct,shutil,hashlib,re,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-swap'))
import guest_swap_gate as base
import ownership_swap_fixture as nt
from guest_native_read import newc
N=base.N;DEFAULT_TARGET_BYTES=base.N;B=4096;V=base.V;DP=9;CTL=(4+2*DP)*B
INIT,GUARD,ACTIVE,CLEAN_OLD,CLEAN_NEW=range(5)
def crc(z):return binascii.crc32(z)&0xffffffff
def marker(cookie,state,seq,attempt,epoch,digest):
    b=(b'RNSW4K02'+cookie+struct.pack('<IIQQQI',2,state,seq,attempt,epoch,digest)).ljust(B-4,b'\0')
    return b+struct.pack('<I',crc(b))
def dirty_block(raw):
    rec=nt.rec_decode(raw[3*1024:4*1024],512)
    a=[(p,n) for t,p,n in nt.attrs(rec) if t==0x70];nt.ck(len(a)==1,'native volume info')
    p,n=a[0];nt.ck(rec[p+8]==0,'volume info resident')
    off=p+nt.get(rec,p+20,'H');nt.ck(rec[off+8:off+10]==b'\x03\x01' and nt.get(rec,off+10,'H')==0,'native clean version')
    nt.p16(rec,off+10,1)
    return raw[:3*1024]+nt.rec_encode(rec,512)
def generate(t,split,values,reserved,*,fragmented=False,fragment_profile=0,registered_pages=None,tail_bytes=None,comparison_arena=False,media_mib=128,wide_reserve=False,control_pages=22,bystanders=0):
    assert 0<=bystanders<=2048 and (not bystanders or (fragmented and registered_pages is not None))
    assert control_pages in (22,38) and (control_pages==22 or (fragmented and registered_pages is not None))
    CTL=control_pages*B
    assert media_mib in (128,192,320) and (media_mib==128 or (fragmented and registered_pages is not None))
    capacity=media_mib<<20
    # The size-qualified small-pool COW fixture shares this positive
    # native scanner, not the equal-sized swap generator. Legacy callers
    # still pass N and get the identical full-twin groups.
    size_bytes=DEFAULT_TARGET_BYTES;reserve_n=len(reserved)
    if registered_pages is None:assert len(values[0])==size_bytes and reserve_n in (size_bytes,64*B)
    else:
        n,k=registered_pages
        assert fragmented and 1<=k<=min(2048 if wide_reserve else 256,n) and 256<=n<=8192
        # Wide registered fixtures may have the same verified partial EOF on both owners.
        suffix=0 if tail_bytes is None else B-tail_bytes
        assert tail_bytes is None or (0<tail_bytes<B and k>=2)
        size_bytes=n*B-suffix;assert reserve_n==k*B-suffix and len(values[0])==size_bytes
    N=size_bytes
    d=t/'baseline.img'
    with d.open('xb') as f:f.truncate(capacity)
    nt.cli('mkntfs','-F','-q','-Q','-s','512','-c','4096','-L','ROADTYPED',str(d))
    names={}
    def add(name,data):
        p=t/name;p.write_bytes(data);nt.cli('ntfscp','-q',str(d),str(p),'/'+name)
        out=nt.cli('ntfsinfo','-F','/'+name,str(d)).decode();names[name]=int(re.search(r'Dumping Inode (\d+)',out)[1])
    if not fragmented:
        add('stream.bin',values[0])
        if split:
            for i in range(3):add(f'pad-a-{i}',bytes([i+1])*73)
        add('lab-reserved.bin',reserved)
    else:
        assert (reserve_n==64*B or registered_pages is not None) and fragment_profile in (0,1)
        a,b,c,g,h,k=(512,2048,16,1024,512,256) if not fragment_profile else (384,1536,24,703,929,177)
        if registered_pages is not None:
            n,kp=registered_pages
            a,b,c=(n//5,3*n//5,max(1,kp//3)) if not fragment_profile else (n//7,4*n//7,max(1,kp//2))
        # Get genuinely non-contiguous extents from the normal NTFS allocator.
        # Grow files through a sequence of fully initialized native writes.
        add('stream.bin',values[0][:a*B])
        if split:
            for i in range(3):add(f'pad-a-{i}',bytes([i+1])*73)
        add('lab-reserved.bin',reserved[:c*B])
        add('fragment-anchor-A',bytes([26])*g*B)
        add('stream.bin',values[0][:b*B])
        add('fragment-anchor-B',bytes([27])*h*B)
        add('lab-reserved.bin',reserved)
        add('fragment-anchor-C',bytes([28])*k*B)
        add('stream.bin',values[0])
    for i in range(3-names['lab-reserved.bin']%4):add(f'pad-b-{i}',bytes([i+5])*147)
    add('lab-control.bin',bytes(CTL))
    for i in range(3-names['lab-control.bin']%4):add(f'pad-c-{i}',bytes([i+10])*61)
    add('alias-probe.bin',random.Random(555).randbytes((64*B) if fragmented else N))
    # Dense ordinary native census fixture: only standard NTFS file
    # creation into this fresh regular image, never raw mutation of a
    # mounted disk. The protected owners/anchors are already allocated.
    if bystanders:
        small=t/'census-resident-seed'
        # Resident bystanders avoid interleaving many root-index extension
        # allocations with unrelated data runs. The fixture still includes
        # the ordinary nonresident fragment anchors and alias probe.
        for i in range(bystanders):
            small.write_bytes(bytes([(i+41)&255])*183)
            nt.cli('ntfscp','-q',str(d),str(small),f'/by-{i:04d}')
    # Optional dormant, real allocation shared by each comparative seed.
    if comparison_arena:
        assert fragmented and registered_pages is not None
        add('.rustntfs-standby',bytes(4120*B))
    ids=tuple(names[n] for n in ('stream.bin','lab-reserved.bin','lab-control.bin'))
    with d.open('r+b',buffering=0) as f:
        def rd(o,n):f.seek(o);z=f.read(n);nt.ck(len(z)==n,'short read');return z
        boot=rd(0,512);nt.ck((nt.get(boot,11,'H'),boot[13],nt.get(boot,64,'b'))==(512,8,-10),'fixture geometry')
        mft_base=nt.get(boot,48,'Q')*B;mirror=nt.get(boot,56,'Q')*B
        mft=nt.data(nt.rec_decode(rd(mft_base,1024),512))[3]
        pos=tuple(nt.mapstart(mft,i*1024,1024,B) for i in ids)
        plans=sorted(set(p//B*B for p in pos[:2]));cp=pos[2]//B*B
        nt.ck(len(plans)==(2 if split else 1) and cp not in plans,'MFT shape')
        raws=tuple(rd(p,1024) for p in pos)
        dec=tuple(nt.rec_decode(z,512) for z in raws)
        runs=[nt.data(z)[3] for z in dec]
        if fragmented:
            nt.ck(len(runs[0])>=3 and len(runs[1])>=2 and len(runs[2])==1,'native fragmentation required')
            nt.ck([sum(n for v,l,n in r)*B for r in runs]==[((N+B-1)//B)*B,((reserve_n+B-1)//B)*B,CTL],'fragmented prealloc sizes')
            for stream in runs:
                end=0
                for v,l,n in stream:nt.ck(v==end and l>0 and n>0,'complete nonsparse origin');end+=n
        else:
            nt.ck(all(len(rr)==1 and rr[0][0]==0 for rr in runs) and [rr[0][2]*B for rr in runs]==[N,reserve_n,CTL],'prealloc')
        nt.ck(all(nt.get(z,18,'H')==1 and nt.get(z,44,'I')==i for z,i in zip(dec,ids)),'fixture identity')
        ranges=[rr[0][1]*B for rr in runs];ctl=ranges[2]
        guard=nt.mapstart(mft,0,B,B);nt.ck(guard==mft_base,'primary dirty group')
        mm=nt.data(nt.rec_decode(rd(guard+1024,1024),512))[3]
        nt.ck(mm==[(0,mirror//B,1)],'independent mirror owner geometry')
        clean=[rd(guard,B),rd(mirror,B)];dirty=[dirty_block(x) for x in clean]
        control=rd(cp,B);groups=[tuple(rd(p,B) for p in plans)]
        for epoch in (range(1,4) if reserve_n==N else ()):
            prev=groups[-1];ps=[]
            for j in range(2):
                k=plans.index(pos[j]//B*B);start=pos[j]%B
                ps.append(nt.rename_run(prev[k][start:start+1024],512,ranges[j^((epoch-1)%2)]//B,ranges[j^(epoch%2)]//B,N,B))
            g=[bytearray(x) for x in prev]
            for p,z in zip(pos,ps):g[plans.index(p//B*B)][p%B:p%B+1024]=z
            groups.append(tuple(bytes(z) for z in g))
        alias_pos=nt.mapstart(mft,names['alias-probe.bin']*1024,1024,B)
        nt.ck(alias_pos//B*B not in plans+[cp,guard],'independent alias record')
        alias=rd(alias_pos,1024);ali=nt.data(nt.rec_decode(alias,512))[3]
        alias_len=64*B if fragmented else N
        nt.ck(len(ali)==1 and ali[0][2]*B==alias_len,'independent bystander preallocation')
        al_lcn=ali[0][1]
        vb_pos=nt.mapstart(mft,6*1024,1024,B)
        vb_runs=nt.data(nt.rec_decode(rd(vb_pos,1024),512))[3]
        mb_dec=nt.rec_decode(rd(guard,1024),512)
        mb=[(p,n) for kind,p,n in nt.attrs(mb_dec) if kind==0xb0]
        nt.ck(len(mb)==1,'MFT bitmap attr')
        p,n=mb[0];nt.ck(mb_dec[p+8]==1,'MFT bitmap nonresident')
        ro=nt.get(mb_dec,p+32,'H');j=p+ro
        typ=mb_dec[j];nt.ck((typ&15)>0 and (typ>>4)>0,'MFT bitmap mapping pair')
        mblen=int.from_bytes(mb_dec[j+1:j+1+(typ&15)],'little')
        mblcn=int.from_bytes(mb_dec[j+1+(typ&15):j+1+(typ&15)+(typ>>4)],'little',signed=True)
        nt.ck(mblen>=1 and mblcn>0,'MFT bitmap locator')
        intervals=sorted([(l*B,n*B) for rs in runs for _,l,n in rs]+[(p,B) for p in plans+[cp,guard,mirror]]+[(al_lcn*B,alias_len)])
        nt.ck(all(x>=16*1024 and x+l<=y for (x,l),(y,_) in zip(intervals,intervals[1:])) and intervals[-1][0]+intervals[-1][1]<capacity,'anchor aliases or bounds')
        seq=tuple(nt.get(z,16,'H') for z in dec)
        cookie=hashlib.sha256(boot+struct.pack('<'+str(len(plans)+11)+'Q',*plans,*ranges,*ids,*seq,guard,mirror)+control+b''.join(groups[0])+b''.join(clean)).digest()
        f.seek(ctl);f.write(marker(cookie,INIT,0,0,0,0)*2);os.fsync(f.fileno())
    header='\n'.join(f'#define {k} {v}ULL' for k,v in {'SWAP_VOLUME':capacity,'SWAP_BYTES':N,'SWAP_CTL':ctl,'SWAP_CONTROL_GROUP':cp,'SWAP_DIRTY_GROUP':guard,'SWAP_MIRROR_GROUP':mirror,'SWAP_TARGET':ids[0],'SWAP_RESERVED':ids[1],'SWAP_CONTROL':ids[2],'SWAP_TARGET_SEQ':seq[0],'SWAP_RESERVED_SEQ':seq[1],'SWAP_CONTROL_SEQ':seq[2]}.items())+'\n'
    header+=f'#define SWAP_GROUPS {len(plans)}U\n'
    header+='static const u64 swap_ranges[2] = {'+','.join(map(str,ranges[:2]))+'};\n'
    header+='static const u64 swap_group_at[2] = {'+','.join(map(str,plans+([0] if len(plans)==1 else [])))+'};\n'
    header+=base.array('swap_cookie','[32]',cookie)+base.array('swap_boot','[512]',boot)+base.array('swap_control_group','[4096]',control)
    header+=base.array('swap_initial_groups','[8192]',b''.join(groups[0]).ljust(2*B,b'\0'))
    header+=base.array('swap_guard_clean','[8192]',b''.join(clean))
    return dict(image=d,header=header,origins=runs[:2],groups=groups,plans=plans,ranges=ranges,cookie=cookie,
                ids=ids,seq=seq,cp=cp,guard=guard,mirror=mirror,clean=clean,dirty=dirty,
                alias_pos=alias_pos,alias=alias,al_lcn=al_lcn,vb=vb_runs,mb=mblcn*B)
def desc(f,guard_seq,attempt,epoch,payload):
    x=bytearray(B);x[:8]=b'RNSWDS02';x[8:40]=f['cookie']
    struct.pack_into('<IIQQQII',x,40,2,1,guard_seq,attempt,epoch,crc(payload),len(f['plans']))
    struct.pack_into('<12Q',x,80,*f['ids'],N,CTL,f['ranges'][epoch%2],f['ranges'][1-epoch%2],
                     f['plans'][0],f['plans'][1] if len(f['plans'])==2 else 0,f['guard'],f['mirror'],f['cp'])
    struct.pack_into('<3H',x,176,*f['seq'])
    return bytes(x)+b''.join(f['groups'][epoch]).ljust(2*B,b'\0')+b''.join(f['groups'][epoch+1]).ljust(2*B,b'\0')+f['clean'][0]+f['dirty'][0]+f['clean'][1]+f['dirty'][1]
def instrument(dst,f):
    base.instrument(dst,f['header'])
    (dst/'guest_swap_kernel.h').write_text((HERE/'typed_kernel.h').read_text())
    rust=dst/'guest_swap_rust.rs';rust.write_text(rust.read_text()+'\n'+(HERE/'typed_rust.rs').read_text())
    p=dst/'vfs.c';s=p.read_text()
    old='''\tif (((struct rntfs_context *)fc->fs_private)->experimental_journal)
\t\trc = rntfs_open_recovery(sb, state, bdev_nr_bytes(sb->s_bdev), scratch, RNTFS_SCRATCH);
\telse
\t\trc = rntfs_open(sb, state, bdev_nr_bytes(sb->s_bdev), scratch, RNTFS_SCRATCH);'''
    nt.ck(s.count(old)==1,'mount source drift')
    # Only the fixture-bound module defers native dirty validation;
    # swap_mount below verifies the exact guard before exposing root.
    s=s.replace(old,'\trc = rntfs_open_recovery(sb, state, bdev_nr_bytes(sb->s_bdev), scratch, RNTFS_SCRATCH);')
    p.write_text(s)
def exact(img,seed,f,epoch,values,bitmap):
    raw=img.read_bytes()
    nt.ck(all(raw[p:p+B]==z for p,z in zip(f['plans'],f['groups'][epoch])),'exact current native groups')
    nt.ck(raw[f['guard']:f['guard']+B]==f['clean'][0] and raw[f['mirror']:f['mirror']+B]==f['clean'][1],'native dirty flags and mirror restored')
    target=f['ranges'][epoch%2];nt.ck(raw[target:target+N]==values[epoch],'target raw data')
    if epoch:
        old=f['ranges'][1-epoch%2];nt.ck(raw[old:old+N]==values[epoch-1],'old reserved raw data')
    changed=sorted([(p,p+B) for p in f['plans']]+[(p,p+N) for p in f['ranges'][:2]]+[(f['ranges'][2],f['ranges'][2]+CTL)])
    off=0
    for p,q in changed:
        nt.ck(raw[off:p]==seed[off:p],'unrelated bytes changed');off=q
    nt.ck(raw[off:]==seed[off:],'unrelated disk tail changed')
    nt.ck(nt.cli('ntfscat',str(img),'/$Bitmap')==bitmap,'volume allocation bitmap changed')
    nt.ck(nt.cli('ntfscat',str(img),'/stream.bin')==values[epoch],'native target mismatch')
    if epoch:nt.ck(nt.cli('ntfscat',str(img),'/lab-reserved.bin')==values[epoch-1],'native old-home mismatch')
def exact_cut(img,f,values,cut):
    raw=img.read_bytes();c=f['ranges'][2];d=desc(f,1,1,0,values[1]);h=crc(d)
    m0=marker(f['cookie'],INIT,0,0,0,0);m1=marker(f['cookie'],GUARD,1,1,0,h)
    m2=marker(f['cookie'],ACTIVE,2,1,0,h);m3=marker(f['cookie'],CLEAN_NEW,3,1,0,h)
    activated=cut in (4,5,8,9,10,6)
    retired=cut in (9,10,6)
    nt.ck(raw[c:c+2*B]==(m2 if activated else m0)*2,'cut selector bank0')
    nt.ck(raw[c+2*B:c+4*B]==(bytes(2*B) if cut==13 else (m3 if retired else m1)*2),'cut selector bank1')
    nt.ck(raw[c+(4+DP)*B:c+(4+2*DP)*B]==(d[:B]+bytes((DP-1)*B) if cut==13 else d),'typed descriptor bytes')
    nt.ck(raw[c+4*B:c+(4+DP)*B]==bytes(DP*B),'predecessor descriptor bank')
    flags=[int(cut not in (13,1,10,6)),int(cut not in (13,1,11,6))]
    for i,p in enumerate((f['guard'],f['mirror'])):
        nt.ck(raw[p:p+B]==(f['dirty'][i] if flags[i] else f['clean'][i]),'exact dirty/mirror phase')
    for i,p in enumerate(f['plans']):
        e=int(cut in (8,9,10,6) or cut==5 and i==0)
        nt.ck(raw[p:p+B]==f['groups'][e][i],'exact HOME ordering')
    if cut in (3,4,5,8,9,10,6):
        nt.ck(raw[f['ranges'][1]:f['ranges'][1]+N]==values[1],'DATA fence exact new reserved bytes')
    else:
        nt.ck(raw[f['ranges'][1]:f['ranges'][1]+N]==seed_reserved,'GUARD before DATA remains old reservation')
def write_byte(p,off):
    with p.open('r+b',buffering=0) as f:
        f.seek(off);z=f.read(1);nt.ck(len(z)==1,'fixture byte');f.seek(off);f.write(bytes([z[0]^0xff]));os.fsync(f.fileno())
def write_at(p,off,z):
    with p.open('r+b',buffering=0) as f:f.seek(off);f.write(z);os.fsync(f.fileno())
def clear_bit(p,off,bit):
    with p.open('r+b',buffering=0) as f:
        f.seek(off);z=f.read(1);nt.ck(z[0]&(1<<bit),'expected allocated native bit')
        f.seek(off);f.write(bytes([z[0]&~(1<<bit)]));os.fsync(f.fileno())
def native_init(t,kernel,exe,values=None):
    def module(rel):return sp.run(['zstd','-dc',kernel/'kernel'/rel],check=True,stdout=sp.PIPE).stdout
    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('init',0o100755,exe,0,0),
        ('ntfs3.ko',0o100400,module('fs/ntfs3/ntfs3.ko.zst'),0,0),('nls_utf8.ko',0o100400,module('fs/nls/nls_utf8.ko.zst'),0,0)]
    if values:entries += [('target-expected',0o100400,values[0],0,0),('scratch-expected',0o100400,values[1],0,0)]
    p=t/('native-clean.cpio.gz' if values else 'native-dirty.cpio.gz');p.write_bytes(newc(entries));return p
def main():
    global seed_reserved
    kernel=Path(os.environ['RK_SWAP_MODULES']).resolve()
    values=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)]
    seed_reserved=random.Random(91).randbytes(N)
    with tempfile.TemporaryDirectory(prefix='roadntfs-typed-guest-') as name:
        tmp=Path(name)
        init=tmp/'pid1';sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror',HERE.parent/'ownership-swap'/'guest_swap_init.c','-o',init],check=True)
        native=tmp/'native';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',HERE.parent/'ownership-swap'/'guest_native_init.c','-o',native],check=True)
        ng=tmp/'dirty';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',HERE/'typed_native_dirty.c','-o',ng],check=True)
        layout=sys.argv[1:]
        nt.ck(layout in ([],["shared"],["split"]),'only optional layout name')
        for split in ((False,True) if not layout else (layout[0]=="split",)):
            t=tmp/('split' if split else 'shared');t.mkdir()
            f=generate(t,split,values,seed_reserved);image=f['image']
            seed=image.read_bytes();bitmap=nt.cli('ntfscat',str(image),'/$Bitmap')
            src=t/'src';instrument(src,f);ko=base.build(src,kernel)
            clean=base.mkinit(t,values,ko,init.read_bytes(),0,0,0)
            rec={i:base.mkinit(t,values,ko,init.read_bytes(),1,0,i) for i in (0,1)}
            refuse=base.mkinit(t,values,ko,init.read_bytes(),2,0,0)
            img=t/'clean.img';shutil.copyfile(image,img)
            log=base.runvm(kernel,img,clean);nt.ck(log.count('TYPED_KERNEL_COMMIT')==2,'two typed transactions')
            exact(img,seed,f,2,values,bitmap)
            n=native_init(t,kernel,native.read_bytes(),[values[2],values[1]])
            before=hashlib.sha256(img.read_bytes()).digest();base.runvm(kernel,img,n,readonly=True);nt.ck(hashlib.sha256(img.read_bytes()).digest()==before,'native RO mutation')
            img.unlink();n.unlink()
            for cut in (13,1,11,2,3,4,5,8,9,10,6):
                img=t/f'cut-{cut}.img';shutil.copyfile(image,img)
                rd=base.mkinit(t,values,ko,init.read_bytes(),0,cut,0)
                base.runvm(kernel,img,rd,cut);rd.unlink()
                exact_cut(img,f,values,cut)
                if cut==4:
                    # Normal stock ntfs3 must actually refuse RW on a
                    # separate dirty ACTIVE copy, not infer from raw flags.
                    native_cut=t/'native-dirty.img';shutil.copyfile(img,native_cut)
                    n=native_init(t,kernel,ng.read_bytes());before=hashlib.sha256(native_cut.read_bytes()).digest()
                    log=base.runvm(kernel,native_cut,n);nt.ck('TYPED_NATIVE_RW_REFUSED errno=' in log and 'volume is dirty' in log,'native dirty admission guard')
                    nt.ck(hashlib.sha256(native_cut.read_bytes()).digest()==before,'native failed mount wrote bytes')
                    native_cut.unlink();n.unlink()
                    # Coherent descriptor modifications: recompute both
                    # ACTIVE replica CRCs and descriptor CRC. Anchor/plan
                    # checks must still reject before any media write.
                    d=desc(f,1,1,0,values[1]);c=f['ranges'][2]
                    cases=('payload','locator','postimage','by-owner','volume-bitmap','mft-bitmap')
                    for tag in cases:
                        bad=t/f'{tag}.img';shutil.copyfile(img,bad)
                        if tag=='payload':write_byte(bad,f['ranges'][1]);reason='TYPED_REFUSE_DATA'
                        elif tag in ('locator','postimage'):
                            forged=bytearray(d)
                            if tag=='locator':struct.pack_into('<Q',forged,136,f['guard'])
                            else:forged[3*B+3*1024+100]^=0xff
                            write_at(bad,c+(4+DP)*B,forged);write_at(bad,c,marker(f['cookie'],ACTIVE,2,1,0,crc(forged))*2)
                            reason='TYPED_REFUSE_DESC'
                        elif tag=='by-owner':
                            badrec=nt.rename_run(f['alias'],512,f['al_lcn'],f['ranges'][1]//B,N,B)
                            write_at(bad,f['alias_pos'],badrec);reason='TYPED_REFUSE_OWNER'
                        elif tag=='volume-bitmap':
                            cluster=f['ranges'][1]//B;bitoff=nt.mapstart(f['vb'],cluster//8,1,B)
                            clear_bit(bad,bitoff,cluster%8);reason='TYPED_REFUSE_OWNER'
                        else:
                            owner=f['ids'][1];clear_bit(bad,f['mb']+owner//8,owner%8);reason='TYPED_REFUSE_OWNER'
                        before=hashlib.sha256(bad.read_bytes()).digest()
                        log=base.runvm(kernel,bad,refuse);nt.ck(reason+'=' in log,'unexpected refusal reason '+tag)
                        nt.ck(hashlib.sha256(bad.read_bytes()).digest()==before,'refusal mutated media '+tag);bad.unlink()
                    mixed=t/'mixed.img';shutil.copyfile(img,mixed)
                    for p,old,new in zip(f['plans'],f['groups'][0],f['groups'][1]):
                        changed=[i for i in range(0,B,512) if old[i:i+512]!=new[i:i+512]]
                        for i in changed[::2]:write_at(mixed,p+i,new[i:i+512])
                    base.runvm(kernel,mixed,rec[1]);exact(mixed,seed,f,1,values,bitmap);mixed.unlink()
                    recut=t/'recut.img';shutil.copyfile(img,recut)
                    pause=base.mkinit(t,values,ko,init.read_bytes(),1,7,1)
                    base.runvm(kernel,recut,pause,7);pause.unlink()
                    rr=recut.read_bytes();nt.ck(rr[c:c+2*B]==marker(f['cookie'],ACTIVE,2,1,0,crc(d))*2,'replay recut lost active')
                    for i,p in enumerate(f['plans']):nt.ck(rr[p:p+B]==f['groups'][int(i==0)][i],'replay recut order')
                    del rr;base.runvm(kernel,recut,rec[1]);exact(recut,seed,f,1,values,bitmap);recut.unlink()
                    # Destroy one ACTIVE replica. Selected data/descriptor
                    # still valid. Recut during the repair write, BEFORE
                    # any HOME. The surviving twin must remain exact.
                    repair=t/'repair-recut.img';shutil.copyfile(img,repair);write_byte(repair,c)
                    repairrd=base.mkinit(t,values,ko,init.read_bytes(),1,12,1)
                    base.runvm(kernel,repair,repairrd,12);repairrd.unlink()
                    rr=repair.read_bytes()
                    nt.ck(rr[c+B:c+2*B]==marker(f['cookie'],ACTIVE,2,1,0,crc(d)),'surviving ACTIVE replica changed during repair')
                    nt.ck(all(rr[p:p+B]==z for p,z in zip(f['plans'],f['groups'][0])),'repair recut wrote HOME early')
                    del rr;base.runvm(kernel,repair,rec[1]);exact(repair,seed,f,1,values,bitmap);repair.unlink()
                if cut==6:
                    # Actual post-ACK single selected CLEAN CRC erasure.
                    # Cold attach must restore protection without touching
                    # the surviving replica or replaying clean HOME.
                    lost=t/'clean-erasure.img';shutil.copyfile(img,lost);c=f['ranges'][2]
                    write_byte(lost,c+3*B)
                    base.runvm(kernel,lost,rec[1]);exact(lost,seed,f,1,values,bitmap)
                    raw=lost.read_bytes();d=desc(f,1,1,0,values[1]);m=marker(f['cookie'],CLEAN_NEW,3,1,0,crc(d))
                    nt.ck(raw[c+2*B:c+4*B]==m*2,'successful mount did not restore both selected replicas')
                    lost.unlink()
                e=int(cut in (4,5,8,9,10,6));base.runvm(kernel,img,rec[e]);exact(img,seed,f,e,values,bitmap)
                if cut==3:
                    # A durable GUARD aborted with new scratch bytes. The
                    # next real write must use attempt 2, epoch still 0.
                    log=base.runvm(kernel,img,clean);nt.ck('TYPED_KERNEL_COMMIT attempt=2 epoch=1' in log,'cancelled attempt generation reused')
                    exact(img,seed,f,2,values,bitmap)
                img.unlink()
            print('TYPED_GATE_PASS', 'split' if split else 'shared','11 primary real cuts, recovery and repair recuts, post-ACK replica restoration, actual native dirty RW refusal, coherent forged descriptor and independent owner/bitmap failures, cancelled GUARD retry',flush=True)
            shutil.rmtree(t)
if __name__=='__main__':main()
