#!/usr/bin/env python3
"""Disposable real RoadNTFS kernel VFS gate, not a shipping feature or benchmark.
The laboratory kernel has no runtime device/extent parameters: its source
copy binds a newly generated image's literal geometry, ownership and MFT
groups before mounting. Only a fixed whole-file stream is writable.
Required RK_SWAP_MODULES, RK_SWAP_RUSTC, RK_SWAP_PAHOLE; QEMU on PATH.
See guest_native_read for BIOS / firmware environment switches.
Never accepts a block device or existing image.
"""
from pathlib import Path
import tempfile,random,gzip,subprocess as sp,os,binascii,struct,time,shutil,hashlib,selectors,re
import ownership_swap_fixture as nt
from guest_native_read import newc
N=16<<20;B=4096;V=128<<20
HERE=Path(__file__).resolve().parent
SRC=HERE.parents[1]
def emit_array(name,data):
    if isinstance(data,bytes):
        return ','.join(str(v) for v in data)
    return ','.join('{'+emit_array(name,z)+'}' for z in data)
def array(name,dims,data):
    return 'static const u8 '+name+dims+' = {'+emit_array(name,data)+'};\n'
def cert(cookie,g,crc=0):
    b=(b'RNSW4K01'+cookie+struct.pack('<QI',g,crc)).ljust(B-4,b'\0')
    return b+struct.pack('<I',binascii.crc32(b)&0xffffffff)
def generate(tmp,split,values,reserved):
    d=tmp/'baseline.img'
    with d.open('xb') as f:f.truncate(V)
    nt.cli('mkntfs','-F','-q','-Q','-s','512','-c','4096','-L','ROADSWAP',str(d))
    names={}
    def add(name,data):
        p=tmp/name;p.write_bytes(data);nt.cli('ntfscp','-q',str(d),str(p),'/'+name)
        out=nt.cli('ntfsinfo','-F','/'+name,str(d)).decode();names[name]=int(re.search(r'Dumping Inode (\d+)',out)[1])
    add('stream.bin',values[0])
    if split:
        for i in range(3):add(f'pad-a-{i}',bytes([i+1])*73)
    add('lab-reserved.bin',reserved)
    # Force control record into its own 4 KiB MFT group, not adjacent to
    # either mutable FILE record. Occupy intervening slots with bystanders.
    npad=3-(names['lab-reserved.bin']%4)
    for i in range(npad):add(f'pad-b-{i}',bytes([i+5])*147)
    add('lab-control.bin',bytes(4*B))
    ids=tuple(names[n] for n in ('stream.bin','lab-reserved.bin','lab-control.bin'))
    with d.open('r+b',buffering=0) as f:
        def rd(o,n):f.seek(o);z=f.read(n);nt.ck(len(z)==n,'short read');return z
        boot=rd(0,512);nt.ck((nt.get(boot,11,'H'),boot[13],nt.get(boot,64,'b'))==(512,8,-10),'fixture geometry')
        mft=nt.data(nt.rec_decode(rd(nt.get(boot,48,'Q')*B,1024),512))[3]
        pos=tuple(nt.mapstart(mft,i*1024,1024,B) for i in ids)
        base=sorted(set(p//B*B for p in pos[:2]));cp=pos[2]//B*B
        nt.ck(len(base)==(2 if split else 1) and cp not in base,'MFT shape')
        raw=tuple(rd(p,1024) for p in pos)
        dec=tuple(nt.rec_decode(z,512) for z in raw)
        runs=[nt.data(z)[3] for z in dec]
        nt.ck(all(len(rr)==1 and rr[0][0]==0 for rr in runs) and [rr[0][2]*B for rr in runs]==[N,N,4*B],'prealloc')
        nt.ck(all(nt.get(z,18,'H')==1 and nt.get(z,44,'I')==i for z,i in zip(dec,ids)),'fixture identity')
        ranges=[rr[0][1]*B for rr in runs];ctl=ranges[2]
        intervals=sorted(list(zip(ranges,[N,N,4*B]))+[(p,B) for p in base+[cp]])
        nt.ck(all(x>=16*1024 and x+l<=y for (x,l),(y,_) in zip(intervals,intervals[1:])) and intervals[-1][0]+intervals[-1][1]<V,'anchor aliases or bounds')
        control=rd(cp,B);groups=[tuple(rd(p,B) for p in base)];decoded=[dec[0]]
        for e in range(1,4):
            prev=groups[-1];ps=[]
            for j in range(2):
                k=base.index(pos[j]//B*B);start=pos[j]%B
                ps.append(nt.rename_run(prev[k][start:start+1024],512,ranges[j^((e-1)%2)]//B,ranges[j^(e%2)]//B,N,B))
            g=[bytearray(x) for x in prev]
            for p,z in zip(pos,ps):g[base.index(p//B*B)][p%B:p%B+1024]=z
            groups.append(tuple(bytes(z) for z in g));decoded.append(nt.rec_decode(ps[0],512))
        cookie=hashlib.sha256(boot+struct.pack('<'+str(len(base)+6)+'Q',*base,*ranges,*ids)+control+b''.join(groups[0])).digest()
        f.seek(ctl);f.write(cert(cookie,0)*2);os.fsync(f.fileno())
    header='\n'.join(f'#define {k} {v}ULL' for k,v in {'SWAP_VOLUME':V,'SWAP_BYTES':N,'SWAP_CTL':ctl,'SWAP_CONTROL_GROUP':cp,'SWAP_TARGET':ids[0],'SWAP_RESERVED':ids[1],'SWAP_CONTROL':ids[2],'SWAP_TARGET_SEQ':nt.get(dec[0],16,'H'),'SWAP_RESERVED_SEQ':nt.get(dec[1],16,'H')}.items())+'\n'
    header+=f'#define SWAP_GROUPS {len(base)}U\n'
    header+='static const u64 swap_ranges[2] = {'+','.join(map(str,ranges[:2]))+'};\n'
    header+='static const u64 swap_group_at[SWAP_GROUPS] = {'+','.join(map(str,base))+'};\n'
    header+=array('swap_cookie','[32]',cookie)+array('swap_boot','[512]',boot)+array('swap_control_group','[4096]',control)
    header+=array('swap_groups_data','[4][SWAP_GROUPS][4096]',groups)+array('swap_target_decoded','[4][1024]',[bytes(z) for z in decoded])
    return d,header,groups,base,ranges,cookie
def instrument(dst,header):
    # Strict exact anchors make the test refuse source drift. Production
    # files in the caller's checkout remain untouched.
    dst.mkdir()
    for p in SRC.iterdir():
        if p.suffix in ('.rs','.c') or p.name=='Makefile':shutil.copyfile(p,dst/p.name)
    (dst/'swap_fixture.h').write_text(header)
    shutil.copyfile(HERE/'guest_swap_kernel.h',dst/'guest_swap_kernel.h')
    shutil.copyfile(HERE/'guest_swap_extent.h',dst/'guest_swap_extent.h')
    shutil.copyfile(HERE/'guest_swap_rust.rs',dst/'guest_swap_rust.rs')
    parser=dst/'parser.rs';rust=parser.read_text();nt.ck(rust.count('mod journal;')==1,'parser source drift')
    parser.write_text(rust.replace('mod journal;','mod journal;\n#[path="guest_swap_rust.rs"]\nmod swap_group_lab;'))
    p=dst/'vfs.c';s=p.read_text()
    def sub(a,b):
        nonlocal s
        nt.ck(s.count(a)==1,'source anchor drift: '+a[:90]);s=s.replace(a,b)
    sub('#define RNTFS_NAME "rustntfs"','#include "swap_fixture.h"\nstatic bool swap_hidden(u64 n);\n#define RNTFS_NAME "rustntfs"')
    sub('static ssize_t rntfs_write_iter(struct kiocb *iocb, struct iov_iter *from)\n{','#include "guest_swap_kernel.h"\nstatic ssize_t rntfs_write_iter(struct kiocb *iocb, struct iov_iter *from)\n{\n    return swap_write(iocb,from);')
    # Serialize every VFS lookup and complete file read; no old async
    # physical BIO can outlive the reader mutex. No shared writable mmap.
    sub('if (mount->journal) {\n\t\tmutex_lock(&mount->write_lock);\n\t\tlocked = true;', 'if (true) {\n\t\tmutex_lock(&mount->write_lock);\n\t\tlocked = true;')
    sub('if (rc == 1 && mount->journal_number != selected)','if (rc == 1 && mount->journal_number != selected && !swap_hidden(selected))')
    sub('if (record == emit->hidden) {','if (record == emit->hidden || swap_hidden(record)) {')
    sub('if (dir_record && workspace) {\n\t\tif (mount->journal)\n\t\t\tmutex_lock(&mount->write_lock);\n\t\tif (mount->journal && mount->write_failed)', 'if (dir_record && workspace) {\n\t\tmutex_lock(&mount->write_lock);\n\t\tif (mount->write_failed)')
    sub('\t\tif (mount->journal)\n\t\t\tmutex_unlock(&mount->write_lock);\n\t}\n\tkfree(dir_record);','\t\tmutex_unlock(&mount->write_lock);\n\t}\n\tkfree(dir_record);')
    sub('if (((struct rntfs_sb *)sb->s_fs_info)->redo_async) {\n        while ((folio = readahead_folio(rac)) != NULL)','if (true) { /* fixture: no physical readahead survives reader lock */\n        while ((folio = readahead_folio(rac)) != NULL)')
    sub('if (!mnt->journal && !mnt->redo)\n\t\treturn generic_file_read_iter(iocb, to);','if (false)\n\t\treturn generic_file_read_iter(iocb, to);')
    sub('if (iocb->ki_flags & IOCB_NOWAIT)\n\t\treturn -EOPNOTSUPP;\n\tmutex_lock(&mnt->write_lock);','if (iocb->ki_flags & (IOCB_NOWAIT|IOCB_DIRECT|IOCB_HIPRI))\n\t\treturn -EOPNOTSUPP;\n\tmutex_lock(&mnt->write_lock);')
    sub('if (mnt->journal || mnt->redo)\n\t\treturn -EOPNOTSUPP;\n\treturn filemap_splice_read','if (true)\n\t\treturn -EOPNOTSUPP;\n\treturn filemap_splice_read')
    sub('if (mnt->journal || mnt->redo)\n\t\treturn -EOPNOTSUPP;\n\treturn generic_file_readonly_mmap_prepare','if (true)\n\t\treturn -EOPNOTSUPP;\n\treturn generic_file_readonly_mmap_prepare')
    sub('\tsb->s_xattr = rntfs_xattr_handlers;','\tsb->s_xattr = NULL; /* disable raw metadata readers */')
    sub('\t.listxattr = rntfs_list_streams,','\t.listxattr = NULL,')
    sub('static int rntfs_parse_param(struct fs_context *fc, struct fs_parameter *p)\n{','static int rntfs_parse_param(struct fs_context *fc, struct fs_parameter *p)\n{\n    if(strcmp(p->key,"experimental_overwrite"))return -ENOPARAM;')
    sub('static int rntfs_reconfigure(struct fs_context *fc)\n{','static int rntfs_reconfigure(struct fs_context *fc)\n{\n    return -EOPNOTSUPP;')
    sub('\trc = rntfs_setup_journal(sb, mount, fc->fs_private);\n\tif (rc)\n\t\tgoto fail;','\trc = rntfs_setup_journal(sb, mount, fc->fs_private);\n\tif (rc)\n\t\tgoto fail;\n    rc=swap_mount(sb);if(rc)goto fail;')
    p.write_text(s)
def build(dst,kernel):
    cmd=['make','-C',str(kernel/'build'),'M='+str(dst),'RUSTC='+os.environ['RK_SWAP_RUSTC'],'PAHOLE='+os.environ['RK_SWAP_PAHOLE'],'-j2','modules']
    p=sp.run(cmd,stdout=sp.PIPE,stderr=sp.STDOUT);print(p.stdout.decode(errors='replace')[-7000:],flush=True);p.check_returncode()
    return (dst/'rust_ntfs.ko').read_bytes()
def mkinit(tmp,values,ko,exe,mode,cut,first):
    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),
      ('init',0o100755,exe,0,0),('rust_ntfs.ko',0o100400,ko,0,0),('mode',0o100400,f'{mode} {cut} {first}'.encode(),0,0)]
    if mode!=2:entries += [(f'expected-{i}',0o100400,z,0,0) for i,z in enumerate(values)]
    out=tmp/f'init-{mode}-{cut}-{first}.cpio.gz';out.write_bytes(newc(entries));return out
def runvm(kernel,img,rd,cut=0,readonly=False,private_fault=None):
    nt.ck(img.is_file() and not img.is_symlink() and img.stat().st_nlink==1 and img.stat().st_size==V,'only new regular lab images')
    # Used only by the independently seeded error gate. No passthrough
    # device; image and config both regular, privately created neighbors.
    jsonfmt=None
    if private_fault is not None:
        import json
        nt.ck(not cut and not readonly and private_fault.parent==img.parent and private_fault.name=='middata.conf' and private_fault.is_file() and not private_fault.is_symlink() and private_fault.stat().st_nlink==1,'private synthetic fault configuration')
        jsonfmt='json:'+json.dumps({'driver':'raw','file':{'driver':'blkdebug','config':str(private_fault),'image':{'driver':'file','filename':str(img)}}},separators=(',',':'))
    qargs=[]
    for env,option in [('RK_SWAP_BIOS','-bios'),('RK_SWAP_QEMU_L','-L')]:
        if env in os.environ:qargs += [option,os.environ[env]]
    cmd=['qemu-system-x86_64','-machine','pc,accel=tcg','-cpu','max','-smp','2','-m','512','-nodefaults','-display','none','-serial','stdio','-monitor','none','-nic','none','-no-reboot',*qargs,'-kernel',kernel/'vmlinuz','-initrd',rd,'-append','console=ttyS0 rdinit=/init panic=3 loglevel=7','-drive',(f'if=none,id=rd0,file={img},format=raw,cache=none,readonly={ "on" if readonly else "off" }' if jsonfmt is None else 'if=none,id=rd0,cache=none,file='+jsonfmt.replace(',',',,')),'-device','virtio-blk-pci,drive=rd0,logical_block_size=512,physical_block_size=4096']
    p=sp.Popen(cmd,stdout=sp.PIPE,stderr=sp.STDOUT);s=selectors.DefaultSelector();s.register(p.stdout,selectors.EVENT_READ)
    log=b'';seen=False;deadline=time.monotonic()+240
    try:
        while time.monotonic()<deadline:
            ready=s.select(1)
            if not ready:
                if p.poll() is not None:break
                continue
            x=os.read(p.stdout.fileno(),65536)
            if not x:break
            log+=x
            if cut and (f'OWNERSHIP_CUT={cut}\r\n'.encode() in log or f'OWNERSHIP_CUT={cut}\n'.encode() in log):
                seen=True;p.kill();break
        else:raise RuntimeError('VM timeout')
    finally:
        s.close()
        try:p.wait(timeout=5)
        except sp.TimeoutExpired:p.kill();p.wait()
    text=log.decode(errors='replace')
    print(text[-3500:],flush=True)
    if cut:nt.ck(seen and ('SWAP_GUEST_ACK=1' in text if cut==6 else 'SWAP_GUEST_ACK=' not in text),'cut gate/ACK order')
    else:nt.ck(p.returncode==0 and ('SWAP_GUEST=PASS' in text or 'SWAP_NTFS3_READONLY=PASS' in text) and '=FAIL' not in text and 'BUG:' not in text,'guest gate failed')
    return text
def exact_raw(img,seed,groups,base,ranges,epoch,values,bitmap):
    raw=img.read_bytes()
    nt.ck(all(raw[p:p+B]==z for p,z in zip(base,groups[epoch])),'raw exact group incl all bystanders')
    if epoch:
        nt.ck(raw[ranges[epoch%2]:ranges[epoch%2]+N]==values[epoch],'raw selected target')
        nt.ck(raw[ranges[1-epoch%2]:ranges[1-epoch%2]+N]==values[epoch-1],'raw old home')
    else:nt.ck(raw[ranges[0]:ranges[0]+N]==values[0],'predecision target unchanged')
    changed=sorted([(p,p+B) for p in base]+[(p,p+N) for p in ranges[:2]]+[(ranges[2],ranges[2]+4*B)])
    off=0
    for p,q in changed:
        nt.ck(raw[off:p]==seed[off:p],'unrelated disk bytes changed');off=q
    nt.ck(raw[off:]==seed[off:],'unrelated disk tail changed')
    nt.ck(nt.cli('ntfscat',str(img),'/$Bitmap')==bitmap,'bitmap changed')
    nt.ck(nt.cli('ntfscat',str(img),'/stream.bin')==values[epoch],'native file mismatch')
    if epoch:nt.ck(nt.cli('ntfscat',str(img),'/lab-reserved.bin')==values[epoch-1],'native old file mismatch')
def main():
    kernel=Path(os.environ['RK_SWAP_MODULES']).resolve()
    values=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)]
    reserved=random.Random(91).randbytes(N)
    with tempfile.TemporaryDirectory(prefix='roadntfs-swap-guest-') as name:
        tmp=Path(name)
        init=tmp/'pid1';sp.run(['cc','-static','-pthread','-O2','-Wall','-Wextra','-Werror',HERE/'guest_swap_init.c','-o',init],check=True)
        native=tmp/'native';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',HERE/'guest_native_init.c','-o',native],check=True)
        for split in (False,True):
            t=tmp/('split' if split else 'shared');t.mkdir()
            image,header,groups,base,ranges,cookie=generate(t,split,values,reserved)
            seed=image.read_bytes();bitmap=nt.cli('ntfscat',str(image),'/$Bitmap')
            buildroot=t/'src';instrument(buildroot,header);ko=build(buildroot,kernel)
            clean=mkinit(t,values,ko,init.read_bytes(),0,0,0);rec={i:mkinit(t,values,ko,init.read_bytes(),1,0,i) for i in (0,1)}
            img=t/'clean.img';shutil.copyfile(image,img)
            log=runvm(kernel,img,clean);nt.ck(log.count('OWNERSHIP_EXTENT windows=4 fallback=0 bytes=16777216')==2,'fast extent IO actually used for both generations');nt.ck('SWAP_GUEST_ACK=2' in log and log.count('rust_group=1')==2,'two real Rust-planned VFS epochs')
            sector_count=32768+6*8+len(base)*8
            observed=re.findall(r'OWNERSHIP_SECTORS epoch=(\d+) sectors=(\d+)',log)
            nt.ck(observed==[('1',str(sector_count)),('2',str(sector_count))],'unexpected guest block write amplification')
            exact_raw(img,seed,groups,base,ranges,2,values,bitmap)
            # Independent stock native kernel on same real VFS-written image.
            def module(rel):return sp.run(['zstd','-dc',kernel/'kernel'/rel],check=True,stdout=sp.PIPE).stdout
            n=t/'native.cpio.gz';n.write_bytes(newc([('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('init',0o100755,native.read_bytes(),0,0),('ntfs3.ko',0o100400,module('fs/ntfs3/ntfs3.ko.zst'),0,0),('nls_utf8.ko',0o100400,module('fs/nls/nls_utf8.ko.zst'),0,0),('target-expected',0o100400,values[2],0,0),('scratch-expected',0o100400,values[1],0,0)]))
            before=hashlib.sha256(img.read_bytes()).digest();runvm(kernel,img,n,readonly=True);nt.ck(hashlib.sha256(img.read_bytes()).digest()==before,'readonly native changed image')
            for cut in (1,2,3,4,5,6):
                img=t/f'cut-{cut}.img';shutil.copyfile(image,img)
                rd=mkinit(t,values,ko,init.read_bytes(),0,cut,0)
                runvm(kernel,img,rd,cut)
                # Exact independent wire oracle on actual interrupted media:
                # marker publication follows completed payload and prior
                # MFT blocks are untouched until the selected HOME phase.
                raw=img.read_bytes()
                nt.ck(raw[ranges[1]:ranges[1]+N]==values[1],'crash DATA fence / physical shadow')
                active=cert(cookie,1,binascii.crc32(values[1])&0xffffffff)
                clean_cert=cert(cookie,2 if cut>=5 else 0)
                c=ranges[2]
                nt.ck(raw[c:c+2*B]==clean_cert*2,'clean selector copies')
                nt.ck(raw[c+2*B:c+4*B]==(active*2 if cut>=2 else bytes(2*B)),'active selector copies')
                for i,p in enumerate(base):
                    e=int(cut>=4 or cut==3 and i==0)
                    nt.ck(raw[p:p+B]==groups[e][i],'actual interrupted HOME grouping')
                del raw
                if cut==2:
                    # Both selector replicas were stable. Run refusal controls
                    # from exact same cut bytes on separate private images.
                    refuse=mkinit(t,values,ko,init.read_bytes(),2,0,0)
                    for tag,offset in [('payload',ranges[1]),('bystander',base[0]+3*1024+100)]:
                        bad=t/f'{tag}.img';shutil.copyfile(img,bad)
                        # one lost replica is a positive control (below).
                        with bad.open('r+b',buffering=0) as f:
                            f.seek(offset);v=f.read(1);f.seek(offset);f.write(bytes([v[0]^0xff]))
                            os.fsync(f.fileno())
                        h=hashlib.sha256(bad.read_bytes()).digest();log=runvm(kernel,bad,refuse);nt.ck(('OWNERSHIP_REFUSE_DATA=' if tag=='payload' else 'OWNERSHIP_REFUSE_GROUP=') in log,'wrong refusal reason');nt.ck(hashlib.sha256(bad.read_bytes()).digest()==h,'failed recovery changed media')
                    one=t/'single-active-copy.img';shutil.copyfile(img,one)
                    with one.open('r+b',buffering=0) as f:f.seek(ranges[2]+2*B);f.write(b'X');os.fsync(f.fileno())
                    runvm(kernel,one,rec[1]);exact_raw(one,seed,groups,base,ranges,1,values,bitmap)
                    # Explicit old/new 512B sector mixtures in a 4KiB MFT
                    # HOME group. Both selectors remain genuinely ACTIVE
                    # from the real kernel cut, and a fresh kernel performs
                    # all recovery (no supplied decision or target pointer).
                    mixed=t/'mixed-sector-home.img';shutil.copyfile(img,mixed)
                    torn=0
                    with mixed.open('r+b',buffering=0) as f:
                        for p,old,new in zip(base,groups[0],groups[1]):
                            changed=[i for i in range(0,B,512) if old[i:i+512]!=new[i:i+512]]
                            for i in changed[::2]:
                                f.seek(p+i);f.write(new[i:i+512]);torn+=1
                        os.fsync(f.fileno())
                    nt.ck(torn>=1,'no actual selected MFT sector mixture')
                    runvm(kernel,mixed,rec[1]);exact_raw(mixed,seed,groups,base,ranges,1,values,bitmap)
                    # Second real termination *during private mount replay*
                    # after precisely the first physical HOME group.
                    recut=t/'recovery-recut.img';shutil.copyfile(img,recut)
                    pause_replay=mkinit(t,values,ko,init.read_bytes(),1,7,1)
                    runvm(kernel,recut,pause_replay,7)
                    rr=recut.read_bytes()
                    nt.ck(rr[c+2*B:c+4*B]==active*2,'recut lost ACTIVE')
                    for i,p in enumerate(base):nt.ck(rr[p:p+B]==groups[int(i==0)][i],'recut HOME group order')
                    del rr
                    runvm(kernel,recut,rec[1]);exact_raw(recut,seed,groups,base,ranges,1,values,bitmap)
                if cut==6:
                    # Post-ACK loss of either one currently selected CLEAN
                    # sector group still leaves a replicated clean decision.
                    one=t/'single-clean-copy.img';shutil.copyfile(img,one)
                    with one.open('r+b',buffering=0) as f:f.seek(c+B);f.write(b'X');os.fsync(f.fileno())
                    runvm(kernel,one,rec[1]);exact_raw(one,seed,groups,base,ranges,1,values,bitmap)
                e=int(cut>=2)
                runvm(kernel,img,rec[e])
                exact_raw(img,seed,groups,base,ranges,e,values,bitmap)
            print('OWNERSHIP_GATE_PASS', 'split' if split else 'shared', 'actual kernel pwrite/fsync, native clean read, six real guest termination points (including after VFS fsync ACK), single ACTIVE/post-ACK CLEAN replica loss, explicit 512B torn HOME and replay recut, two checked corruption refusals; no performance measurement',flush=True)
            # This layout's outputs are independently attested and never
            # read again. Keep the two QEMU fixture sets from filling tmpfs.
            shutil.rmtree(t)
if __name__=='__main__':main()
