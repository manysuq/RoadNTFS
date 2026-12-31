#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Independent native mapping, exact no-write log admission/negative/fault proof."""
import argparse,fcntl,hashlib,importlib.util,json,os,subprocess,sys,tempfile
from pathlib import Path
H=Path(__file__).resolve().parent
sp=importlib.util.spec_from_file_location('std_fault_original',H.parent/'standard-session-fast'/'fault_fast.py')
orig=importlib.util.module_from_spec(sp);sp.loader.exec_module(orig)
sm,rg,nt,B=orig.sm,orig.rg,orig.nt,orig.B
sys.path.insert(0,str(H.parent/'standard-large-folio-chunks'))
from chunk_native_console import attach as attach_native_console
attach_native_console(rg.base)
a=argparse.ArgumentParser(description=__doc__);a.add_argument('--module',type=Path,required=True)
a.add_argument('--density',choices=['sparse','dense'],nargs='+',default=['sparse','dense'])
modes=['base32','wide','shadow','bad64','nolog','nofast','poison0','poison31end','poison32','poison127end','poison128','poison511end','poison32-last','fault128','fault384']
a.add_argument('--mode',choices=modes,nargs='+',default=modes);a=a.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
sha=lambda b:hashlib.sha256(b).hexdigest()
poisons={'poison0':0,'poison31end':32*B-1,'poison32':32*B,'poison127end':128*B-1,'poison128':128*B,'poison511end':512*B-1,'poison32-last':512*B-1}
def fault_read(im,rd,sector,w):
    assert im.is_file()and not im.is_symlink()and im.stat().st_nlink==1 and im.stat().st_size==128<<20
    cfg=w/'fault.conf';cfg.write_text(f'[inject-error]\nevent = "read_aio"\niotype = "read"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{sector}"\n')
    extra=[]
    for env,option in [('RK_SWAP_BIOS','-bios'),('RK_SWAP_QEMU_L','-L')]:
        if env in os.environ:extra += [option,os.environ[env]]
    cmd=['qemu-system-x86_64','-machine','pc,accel=tcg','-cpu','max','-smp','2','-m','512','-nodefaults','-display','none','-serial','stdio','-monitor','none','-nic','none','-no-reboot',*extra,'-kernel',k/'vmlinuz','-initrd',rd,
         '-append','console=ttyS0 rdinit=/init panic=3 loglevel=7','-drive',f'if=none,id=rd0,file=blkdebug:{cfg}:{im},format=raw,cache=none','-device','virtio-blk-pci,drive=rd0,logical_block_size=512,physical_block_size=4096']
    with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
        fcntl.flock(lk,fcntl.LOCK_EX);p=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240)
    log=p.stdout.decode(errors='replace');print(log[-10000:],flush=True)
    assert p.returncode==0 and 'SWAP_GUEST=PASS'in log and '=FAIL'not in log and 'I/O error'in log
    return log
with tempfile.TemporaryDirectory(prefix='rntfs-log-window-admission-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1'
 subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',str(H/'admission_guest.c'),'-o',str(exe)],check=True)
 for density in a.density:
    d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
    seed=f['image'].read_bytes();assert len(seed)==128<<20
    records=sm.native_records(seed,f['ids']);mft_at=nt.get(seed,48,'Q')*B;mr=nt.rec_decode(seed[mft_at:mft_at+1024],512);_,_,_,mft_runs=nt.data(mr)
    at=nt.mapstart(mft_runs,2*1024,1024,B);rec=nt.rec_decode(seed[at:at+1024],512);assert nt.get(rec,44,'I')==2
    p,_,_,runs=nt.data(rec);assert all(nt.get(rec,p+x,'Q')==512*B for x in (40,48,56))
    pages={vcn+j:l+j for vcn,l,n in runs for j in range(n)};assert len(pages)==512 and len(set(pages.values()))==512
    clean=b''.join(seed[pages[i]*B:(pages[i]+1)*B]for i in range(512));assert clean==bytes([255])*512*B and clean==nt.cli('ntfscat',str(f['image']),'/$LogFile')
    bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap');assert all((bitmap[l//8]>>(l%8))&1 for l in pages.values())
    # Full fixture current log DATA is independently distinct from target/reserve/MFT.
    assert all(not set(pages.values())&{l+j for _,l,n in rr for j in range(n)}for rr in (mft_runs,records[0][0],records[1][0]))
    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
    for mode in a.mode:
        w=d/mode;w.mkdir();im=w/'disk.img';expected=bytearray(seed);logtruth=bytearray(clean);off=sector=None
        if mode in poisons:
            off=poisons[mode];raw_off=pages[off//B]*B+off%B;assert expected[raw_off]==255;expected[raw_off]=0xfe;logtruth[off]=0xfe
            guestmode='poison32'if mode=='poison32-last'else 'poison'
        elif mode.startswith('fault'):
            off=int(mode[5:])*B;sector=pages[off//B]*B//512;guestmode='fault'
        else:guestmode=mode
        im.write_bytes(expected);rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries+[(guestmode,0o100400,b'1',0,0)]))
        if sector is not None:log=fault_read(im,rd,sector,w)
        else:
            with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
        assert 'WARNING:' not in log and 'BUG:' not in log
        res=orig.fields(log,'LOG_ADMISSION');rc=-22 if mode in ('bad64','nolog','nofast')else-95 if mode in poisons else-5 if sector is not None else 0
        assert res==dict(rc=int(bool(rc))*-1,errno=-rc,expected=-rc),res
        row=dict(density=density,mode=mode,logical_offset=off,sector=sector,admission=res,module_sha256=sha(ko),seed_sha256=sha(seed),fixture_sha256=sha(expected))
        if rc==-22:assert 'STANDARD_LOG_WINDOW ' not in log
        else:
            win=orig.fields(log,'STANDARD_LOG_WINDOW');cap=32 if mode in ('base32','poison32-last')else 128
            assert win['cap']==cap and win['waves']==win['drained'] and win['refs']==win['released']==win['attempt_pages'] and win['max_refs']==cap and win['result']==rc,win
            assert win['shadow']==int(mode=='shadow'or(mode in poisons and cap==128)),win
            checked=512 if rc==0 else (off//(cap*B))*cap
            assert win['checked']==checked and win['batches']==checked//cap,win
            assert win['waves']==win['batches']+int(bool(rc)) and win['attempt_pages']==win['waves']*cap,win
            row['window']=win
        if rc==0:
            sv=orig.fields(log,'STANDARD_FAST_SUMMARY');assert sv['acknowledgements']==sv['maps']==sv['full_census']==sv['pending']==0,sv;row['session']=sv
            row['validation']=orig.fields(log,'STANDARD_VALIDATION')
            native_rd=rg.typed.native_init(w,k,native,[v,r]);ro=rg.base.runvm(k,im,native_rd,readonly=True);assert 'WARNING:' not in ro and 'BUG:' not in ro
            row['native_readonly']=True
        else:assert 'STANDARD_MOUNT native_initial=1' not in log and 'STANDARD_FAST_SUMMARY ' not in log
        assert im.read_bytes()==expected and sm.native_records(expected,f['ids'])==records
        assert nt.cli('ntfscat',str(im),'/$LogFile')==logtruth and nt.cli('ntfscat',str(im),'/$Bitmap')==bitmap
        for name,val in [('stream.bin',v),('lab-reserved.bin',r)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
        row['whole_fixture_unchanged']=True
        print('LOG_WINDOW_ADMISSION_ROW '+json.dumps(row),flush=True);im.unlink()
print('LOG_WINDOW_ADMISSION_PASS',flush=True)
