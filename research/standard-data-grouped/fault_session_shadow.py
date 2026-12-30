#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Controlled ordinary write-completion/fence EIO on fresh grouped DATA clones.
Never cut/power-loss, use malformed data, remount writable, or access host devices.
"""
from pathlib import Path
import argparse,fcntl,hashlib,json,os,re,subprocess,tempfile,sys
H=Path(__file__).resolve().parent
sys.path.insert(0,str(H.parent/'standard-data-only'))
import compare as c
sm,oracle,rg,nt,B=c.sm,c.oracle,c.rg,c.nt,c.B
def runfault(k,img,rd,sector,t):
    assert img.is_file()and not img.is_symlink()and img.stat().st_nlink==1 and img.stat().st_size==128<<20
    cfg=t/'fault.conf'
    if sector is None:
        rule='[inject-error]\nevent = "flush_to_disk"\niotype = "flush"\nerrno = "5"\nonce = "on"\nimmediately = "on"\n'
    else:
        rule=f'[inject-error]\nevent = "write_aio"\niotype = "write"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{sector}"\n'
    cfg.write_text(rule)
    extra=[]
    for env,option in [('RK_SWAP_BIOS','-bios'),('RK_SWAP_QEMU_L','-L')]:
        if env in os.environ:extra += [option,os.environ[env]]
    cmd=['qemu-system-x86_64','-machine','pc,accel=tcg','-cpu','max','-smp','2','-m','512','-nodefaults','-display','none','-serial','stdio','-monitor','none','-nic','none','-no-reboot',*extra,'-kernel',k/'vmlinuz','-initrd',rd,
      '-append','console=ttyS0 rdinit=/init panic=3 loglevel=7','-drive',f'if=none,id=rd0,file=blkdebug:{cfg}:{img},format=raw,cache=none','-device','virtio-blk-pci,drive=rd0,logical_block_size=512,physical_block_size=4096']
    with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
        fcntl.flock(lk,fcntl.LOCK_EX);p=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240)
    log=p.stdout.decode(errors='replace');print(log[-6500:],flush=True)
    assert p.returncode==0 and 'SWAP_GUEST=PASS' in log and '=FAIL' not in log and 'BUG:' not in log and 'WARNING:' not in log
    assert 'I/O error' in log and 'buffered DATA writeback failed (-5)' in log
    return log
def fields(log,tag):
    found=re.findall(tag+r' ([^\r\n]+)',log);assert len(found)==1,(tag,found)
    return {k:int(v)for k,v in re.findall(r'(\w+)=(-?\d+)',found[0])}
def main(a):
    assert a.session_shadow and a.validation_log and a.control_grouped and not a.validation_both and not a.bitmap_plan and not a.mft_equality
    assert not (a.validation_both and a.validation_log)
    assert not (a.bitmap_plan and a.mft_equality)
    assert not (a.bitmap_plan or a.mft_equality) or (a.validation_log and a.control_grouped and not a.validation_both)
    assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
    k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes()
    vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
    with tempfile.TemporaryDirectory(prefix='rntfs-grouped-eio-')as tmp:
        z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1'
        source=H/'fault_guest.c'
        if a.validation_both or a.validation_log or a.control_grouped:
            text=source.read_text()
            old='s_window_pages=2048"';assert text.count(old)==1
            extra=(' standard_grouped=1 standard_log_batch=1'if a.validation_both else ' standard_log_batch=1'if a.validation_log else '')+(' standard_control_grouped=1'if a.control_grouped else '')+(' standard_bitmap_plan=1'if a.bitmap_plan else '')+(' standard_mft_equality=1'if a.mft_equality else '')
            extra+=' standard_normal_contract_shadow=1'
            text=text.replace(old,'s_window_pages=2048'+extra+'"')
            mount='MS_NOSUID|MS_NODEV|MS_NOATIME,"standard_data_only"';assert text.count(mount)==1
            text=text.replace(mount,'MS_NOSUID|MS_NODEV|MS_NOATIME,"standard_data_only,standard_normal_contract_shadow_no_raw_writers"')
            old='"STANDARD_SUMMARY ",'
            tags='"STANDARD_SUMMARY ","STANDARD_VALIDATION ",'+('"STANDARD_CONTROL ",'if a.control_grouped else '')+('"STANDARD_BITMAP ",'if a.bitmap_plan else '')+('"STANDARD_MFT_EQUALITY ",'if a.mft_equality else '')
            assert text.count(old)==1;text=text.replace(old,tags+'"STANDARD_SESSION_SUMMARY ",')
            source=z/'fault-validation.c';source.write_text(text)
        subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',str(source),'-o',str(exe)],check=True)
        for density in a.density:
            d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
            img=f['image'];seed=img.read_bytes();assert len(seed)==128<<20
            records=sm.native_records(seed,f['ids']);runs=records[0][0]
            raw_bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
            pages={vcn+j:l+j for vcn,l,n in runs for j in range(n)}
            targets={pages[p]:(p,0x9d if p<65 else 0x6a)for p in list(range(61,65))+list(range(320,324))}
            assert len(targets)==8
            entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),
                     ('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
            rd=d/'fault.gz';rd.write_bytes(rg.typed.newc(entries))
            for mode in ('write','flush'):
                w=d/mode;w.mkdir();im=w/'disk.img';im.write_bytes(seed)
                assert im.read_bytes()==seed
                log=runfault(k,im,rd,pages[320]*B//512 if mode=='write'else None,w)
                result=fields(log,'GROUP_FAULT_RESULT');assert result==dict(first_errno=5,second_errno=5,next_write_errno=5)
                ss=fields(log,'STANDARD_SUMMARY');assert ss['rc']==-5 and ss['batches']==0 and ss['pages']==0 and ss['errors']>=1,ss
                raw=im.read_bytes();actual=bytearray(v);changes=[];at=0
                # Check all bytes outside the eight intended user pages,
                # not just the native bitmap or named file records.
                for l,(p,byte) in sorted(targets.items()):
                    off=l*B;assert raw[at:off]==seed[at:off]
                    old=seed[off:off+B];new=bytes([byte])*B
                    got=raw[off:off+B]
                    assert got in (old,new),'unexpected controlled-EIO payload'
                    changes.append((p,int(got==new)));actual[p*B:(p+1)*B]=got
                    at=off+B
                assert raw[at:]==seed[at:] and sm.native_records(raw,f['ids'])==records
                if mode=='write':assert dict(changes)[320]==0
                else:assert all(was_new for _,was_new in changes),'fence after all completions'
                for name,val in [('stream.bin',actual),('lab-reserved.bin',r),('$Bitmap',raw_bitmap)]:
                    assert nt.cli('ntfscat',str(im),'/'+name)==val
                native_rd=rg.typed.native_init(w,k,native,[bytes(actual),r]);rg.base.runvm(k,im,native_rd,readonly=True)
                assert im.read_bytes()==raw
                row=dict(density=density,mode=mode,errors=result,summary=ss,changed=changes,only_intended_data=True,native_readonly=True)
                if a.validation_both or a.validation_log or a.control_grouped:
                    vd=fields(log,'STANDARD_VALIDATION')
                    assert vd['grouped']==int(a.validation_both) and vd['log_batch']==int(a.validation_both or a.validation_log) and vd['shadow']==0
                    assert vd['log_pages']==(512 if a.validation_both or a.validation_log else 0) and vd['log_batches']==(16 if a.validation_both or a.validation_log else 0)
                    assert vd['calls']==vd['hits']==1 and vd['full']==0 and vd['context_bytes']==4096
                    if a.validation_both:assert vd['pages']==vd['native_blocks']==vd['hot']+vd['fallback'] and vd['spans']>0
                    else:assert vd['spans']==vd['pages']==vd['hot']==vd['fallback']==vd['batches']==0
                    row['validation']=vd;row['module_sha256']=hashlib.sha256(ko).hexdigest()
                    if a.control_grouped:
                        cd=fields(log,'STANDARD_CONTROL')
                        assert cd['grouped']==1 and cd['shadow']==cd['negative']==0
                        assert cd['calls']==cd['spans']==1 and cd['bytes']==38*B and cd['pages']==38==cd['hot']+cd['fallback']
                        row['control']=cd
                if a.bitmap_plan:
                    bd=fields(log,'STANDARD_BITMAP')
                    mft_at=nt.get(seed,48,'Q')*B;mr=nt.rec_decode(seed[mft_at:mft_at+1024],512)
                    nr=nt.get(mr,nt.data(mr)[0]+48,'Q')//1024
                    assert bd==dict(compiled=1,shadow=0,calls=1,live_bytes=(nr+7)//8+(len(seed)//B+7)//8,key_bytes=4096,independent=0),bd
                    row['bitmap_plan']=bd
                if a.mft_equality:
                    ed=fields(log,'STANDARD_MFT_EQUALITY')
                    nb,nbytes=c.native_mft_extent_counts(seed,f['ids'])
                    assert ed['enabled']==1 and ed['shadow']==ed['independent']==ed['negative']==0
                    assert ed['blocks']==nb==vd['native_blocks']==ed['fast']+ed['fallback']
                    assert ed['bytes']==nbytes
                    row['mft_equality']=ed
                sv=fields(log,'STANDARD_SESSION_SUMMARY')
                assert sv==dict(normal_shadow=1,live_exact=1,strict_terminal=0,maps=1,map_pages=4096,prospective=0,full_compares=1,acknowledgements=0,mismatches=0,oracle_rejects=0,pending=0),sv
                row['session_shadow']=sv
                print('GROUP_FAULT_ROW '+json.dumps(row),flush=True)
    print('GROUP_FAULT_PASS',flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True)
    p.add_argument('--density',choices=['sparse','dense'],nargs='+',default=['sparse','dense'])
    p.add_argument('--validation-both',action='store_true',help='Use both the independently tested exact census transport and empty-log verification flags')
    p.add_argument('--control-grouped',action='store_true',help='Use the separately tested exact immutable control-region transport')
    p.add_argument('--validation-log',action='store_true',help='Use only the exact batched native-log reader, MFT scalar')
    p.add_argument('--bitmap-plan',action='store_true',help='Use exact compiled bitmap/key proof with scalar MFT, batched log and grouped controls')
    p.add_argument('--mft-equality',action='store_true',help='Use new exact scalar MFT page equality, batched log and grouped controls')
    p.add_argument('--session-shadow',action='store_true',required=True)
    main(p.parse_args())
