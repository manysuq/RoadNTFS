#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary EIO before first publish and after one live-qualified acknowledged batch.
Independent whole-image allowed DATA subset; no cut/crash and no host devices."""
import argparse,fcntl,hashlib,json,os,re,subprocess,tempfile,sys
from pathlib import Path
H=Path(__file__).resolve().parent
sys.path.insert(0,str(H.parent/'standard-data-only'))
import compare as c
sm,rg,nt,B=c.sm,c.rg,c.nt,c.B
def fields(log,tag):
    found=re.findall(r'^'+tag+r' ([^\r\n]+)',log,re.M);assert len(found)==1,(tag,found)
    return {k:int(v)for k,v in re.findall(r'(\w+)=(-?\d+)',found[0])}
def runfault(k,img,rd,sector,t,qualified,mode):
    assert img.is_file()and not img.is_symlink()and img.stat().st_nlink==1 and img.stat().st_size==128<<20
    cfg=t/'fault.conf'
    if sector is None:
        rule='[inject-error]\nevent = "flush_to_disk"\niotype = "flush"\nerrno = "5"\nonce = "on"\nimmediately = "on"\n'
        # Documented blkdebug state transition on first flush; inject on next.
        # https://www.qemu.org/docs/master/devel/testing/blkdebug.html
        if qualified:rule='[set-state]\nevent = "flush_to_disk"\nstate = "1"\nnew_state = "2"\n\n'+rule+'state = "2"\n'
    else:
        op='read' if mode=='read' else 'write'
        rule=f'[inject-error]\nevent = "{op}_aio"\niotype = "{op}"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{sector}"\n'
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
    assert 'I/O error' in log
    if mode!='read':assert 'buffered DATA writeback failed (-5)' in log
    assert ('QUALIFIED_FIRST=PASS' in log)==qualified
    return log
def main(a):
    assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
    k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes()
    vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
    with tempfile.TemporaryDirectory(prefix='rntfs-fast-eio-')as tmp:
        z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1'
        subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',str(H/'fault_guest.c'),'-o',str(exe)],check=True)
        for density in a.density:
            d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
            img=f['image'];seed=img.read_bytes();assert len(seed)==128<<20
            records=sm.native_records(seed,f['ids']);runs=records[0][0];raw_bitmap=nt.cli('ntfscat',str(img),'/$Bitmap')
            pages={vcn+j:l+j for vcn,l,n in runs for j in range(n)}
            entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
            for qualified in (False,True):
                targets={pages[p]:(p,0x9d if p<65 else 0x6a)for p in list(range(61,65))+list(range(320,324))}
                if qualified:targets.update({pages[p]:(p,0x39)for p in range(1200,1204)})
                assert len(targets)==8+4*qualified
                rd=d/f'fault-{int(qualified)}.gz';rd.write_bytes(rg.typed.newc(entries+[('qualified',0o100400,b'1',0,0)] if qualified else entries))
                for mode in ('write','flush'):
                    w=d/f'{mode}-{qualified}';w.mkdir();im=w/'disk.img';im.write_bytes(seed);assert im.read_bytes()==seed
                    log=runfault(k,im,rd,pages[320]*B//512 if mode=='write'else None,w,qualified,mode)
                    result=fields(log,'GROUP_FAULT_RESULT');assert result==dict(first_errno=5,second_errno=5,next_write_errno=5)
                    ss=fields(log,'STANDARD_SUMMARY');assert ss['rc']==-5 and ss['batches']==int(qualified) and ss['pages']==4*qualified and ss['errors']>=1,ss
                    raw=im.read_bytes();actual=bytearray(v);changes=[];at=0
                    for l,(p,byte) in sorted(targets.items()):
                        off=l*B;assert raw[at:off]==seed[at:off]
                        old=seed[off:off+B];new=bytes([byte])*B;got=raw[off:off+B]
                        assert got in (old,new),'unexpected controlled-EIO payload'
                        changes.append((p,int(got==new)));actual[p*B:(p+1)*B]=got;at=off+B
                    assert raw[at:]==seed[at:] and sm.native_records(raw,f['ids'])==records
                    if qualified:assert all(dict(changes)[p] for p in range(1200,1204))
                    if mode=='write':assert dict(changes)[320]==0
                    else:assert all(was_new for _,was_new in changes),'fence after all completions'
                    for name,val in [('stream.bin',actual),('lab-reserved.bin',r),('$Bitmap',raw_bitmap)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
                    native_rd=rg.typed.native_init(w,k,native,[bytes(actual),r]);ro=rg.base.runvm(k,im,native_rd,readonly=True)
                    assert 'WARNING:' not in ro and 'BUG:' not in ro and im.read_bytes()==raw
                    vd=fields(log,'STANDARD_VALIDATION');assert vd['grouped']==vd['shadow']==0 and vd['log_batch']==1
                    assert vd['log_pages']==512 and vd['log_batches']==16 and vd['calls']==vd['hits']==1 and vd['full']==0 and vd['context_bytes']==4096
                    assert vd['spans']==vd['pages']==vd['hot']==vd['fallback']==vd['batches']==0
                    cd=fields(log,'STANDARD_CONTROL');assert cd['grouped']==1 and cd['shadow']==cd['negative']==0
                    assert cd['calls']==cd['spans']==1+qualified and cd['bytes']==cd['calls']*38*B and cd['pages']==cd['calls']*38==cd['hot']+cd['fallback']
                    sv=fields(log,'STANDARD_FAST_SUMMARY')
                    assert sv==dict(normal_fast=1,assumes_no_raw_metadata_writers=1,strict_terminal=0,live_home_control=1,maps=1,map_pages=4096,prospective=int(qualified),member_compares=1+int(qualified),full_census=1,omitted_census=int(qualified),acknowledgements=int(qualified),mismatches=0,oracle_rejects=0,pending=0,observed_error=0),sv
                    row=dict(density=density,mode=mode,qualified=qualified,errors=result,summary=ss,changed=changes,only_intended_data=True,native_readonly=True,validation=vd,control=cd,session=sv,module_sha256=hashlib.sha256(ko).hexdigest(),seed_sha256=hashlib.sha256(seed).hexdigest())
                    print('GROUP_FAULT_ROW '+json.dumps(row),flush=True);im.unlink()
            # A real targeted read completion EIO after the first qualification.
            # No failed write request in this case: only the acknowledged four pages may differ.
            w=d/'after-qualification-read';w.mkdir();im=w/'disk.img';im.write_bytes(seed)
            rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries+[('qualified',0o100400,b'1',0,0),('read-fault',0o100400,b'1',0,0)]))
            log=runfault(k,im,rd,pages[1500]*B//512,w,True,'read')
            result=fields(log,'READ_FAULT_RESULT');assert result==dict(read_errno=5,fsync_errno=5,next_write_errno=5)
            ss=fields(log,'STANDARD_SUMMARY');assert ss['rc']==-5 and ss['batches']==1 and ss['pages']==4,ss
            raw=im.read_bytes();actual=bytearray(v);expected=bytearray(seed)
            for p in range(1200,1204):
                o=pages[p]*B;expected[o:o+B]=bytes([0x39])*B;actual[p*B:(p+1)*B]=bytes([0x39])*B
            assert raw==expected and sm.native_records(raw,f['ids'])==records
            for name,val in [('stream.bin',actual),('lab-reserved.bin',r),('$Bitmap',raw_bitmap)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
            native_rd=rg.typed.native_init(w,k,native,[bytes(actual),r]);ro=rg.base.runvm(k,im,native_rd,readonly=True)
            assert 'WARNING:' not in ro and 'BUG:' not in ro and im.read_bytes()==raw
            vd=fields(log,'STANDARD_VALIDATION');assert vd['calls']==vd['hits']==1 and vd['full']==0
            cd=fields(log,'STANDARD_CONTROL');assert cd['calls']==1 and cd['bytes']==38*B
            sv=fields(log,'STANDARD_FAST_SUMMARY')
            assert sv==dict(normal_fast=1,assumes_no_raw_metadata_writers=1,strict_terminal=0,live_home_control=1,maps=1,map_pages=4096,prospective=0,member_compares=1,full_census=1,omitted_census=0,acknowledgements=1,mismatches=0,oracle_rejects=0,pending=0,observed_error=1),sv
            row=dict(density=density,mode='read',qualified=True,errors=result,summary=ss,changed=[(p,1)for p in range(1200,1204)],only_intended_data=True,native_readonly=True,validation=vd,control=cd,session=sv,module_sha256=hashlib.sha256(ko).hexdigest(),seed_sha256=hashlib.sha256(seed).hexdigest())
            print('GROUP_FAULT_ROW '+json.dumps(row),flush=True);im.unlink()

    print('GROUP_FAULT_PASS',flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);p.add_argument('--density',choices=['sparse','dense'],nargs='+',default=['sparse','dense']);main(p.parse_args())
