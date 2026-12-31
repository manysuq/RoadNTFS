#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual synthetic mount-only overlap, independently mapped poison/EIO and raw proof."""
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
modes=['serial','parallel','shadow','nomount','nomodule','nolog','nocold','log-poison-first','log-poison-last','control-poison','both-poison','log-eio','control-eio','census-eio']
a.add_argument('--mode',choices=modes,nargs='+',default=modes);a.add_argument('--probe',choices=['normal','delay','fallback'],default='normal');a=a.parse_args()
assert os.geteuid()!=0 and a.module.is_file()and not a.module.is_symlink()
k=Path(os.environ['RK_SWAP_MODULES']);ko=a.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
sha=lambda b:hashlib.sha256(b).hexdigest()
bad=('nomount','nomodule','nolog','nocold')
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
with tempfile.TemporaryDirectory(prefix='rntfs-mount-parallel-')as tmp:
 z=Path(tmp);native=sm.stock_init(z);exe=z/'pid1'
 subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',str(H/'admission_guest.c'),'-o',str(exe)],check=True)
 for density in a.density:
    d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
    seed=f['image'].read_bytes();assert len(seed)==128<<20
    records=sm.native_records(seed,f['ids']);mft_at=nt.get(seed,48,'Q')*B;mr=nt.rec_decode(seed[mft_at:mft_at+1024],512);_,_,_,mft_runs=nt.data(mr)
    mfp,_,_,_=nt.data(mr);mft_records=nt.get(mr,mfp+48,'Q')//1024
    at=nt.mapstart(mft_runs,2*1024,1024,B);rec=nt.rec_decode(seed[at:at+1024],512);assert nt.get(rec,44,'I')==2
    p,_,_,runs=nt.data(rec);assert all(nt.get(rec,p+x,'Q')==512*B for x in (40,48,56))
    pages={vcn+j:l+j for vcn,l,n in runs for j in range(n)};assert len(pages)==512 and len(set(pages.values()))==512
    clean=b''.join(seed[pages[i]*B:(pages[i]+1)*B]for i in range(512));assert clean==bytes([255])*512*B and clean==nt.cli('ntfscat',str(f['image']),'/$LogFile')
    bitmap=nt.cli('ntfscat',str(f['image']),'/$Bitmap');assert all((bitmap[l//8]>>(l%8))&1 for l in pages.values())
    assert all(not set(pages.values())&{l+j for _,l,n in rr for j in range(n)}for rr in (mft_runs,records[0][0],records[1][0]))
    ctl=f['ranges'][2]+12*B;assert seed[ctl:ctl+B]==bytes(B)
    entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,f['regpin'],0,0)]
    for mode in a.mode:
      if mode=='census-eio'and density!='dense':continue
      w=d/mode;w.mkdir();im=w/'disk.img';expected=bytearray(seed);logtruth=bytearray(clean);off=sector=None;guestmode=mode;log_rc=primary_rc=0
      if mode.startswith('log-poison')or mode=='both-poison':
        off=0 if mode in ('log-poison-first','both-poison')else 512*B-1;raw_off=pages[off//B]*B+off%B;assert expected[raw_off]==255
        expected[raw_off]=logtruth[off]=0xfe;guestmode='both'if mode=='both-poison'else'logpoison';log_rc=-95
      if mode in ('control-poison','both-poison'):
        expected[ctl]=0x42;guestmode='both'if mode=='both-poison'else'ctlpoison';primary_rc=-117
      if mode=='log-eio':sector=pages[128]*B//512;guestmode='fault';log_rc=-5
      if mode=='control-eio':sector=ctl//512;guestmode='fault';primary_rc=-5
      if mode=='census-eio':
        assert mft_records>516 and 512 not in f['ids'];phys=nt.mapstart(mft_runs,512*1024,B,B);assert phys%B==0;sector=phys//512;guestmode='fault';primary_rc=-5
      im.write_bytes(expected);rd=w/'guest.gz';rd.write_bytes(rg.typed.newc(entries+[(guestmode,0o100400,b'1',0,0)]))
      if sector is not None:log=fault_read(im,rd,sector,w)
      else:
        with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
          fcntl.flock(lk,fcntl.LOCK_EX);log=rg.base.runvm(k,im,rd)
      assert 'WARNING:' not in log and 'BUG:' not in log
      rc=-95 if mode=='nomodule'else -22 if mode in bad else log_rc or primary_rc
      res=orig.fields(log,'MOUNT_PARALLEL_ADMISSION');assert res==dict(rc=-int(bool(rc)),errno=-rc,expected=-rc),res
      row=dict(density=density,mode=mode,probe=a.probe,admission=res,module_sha256=sha(ko),seed_sha256=sha(seed),fixture_sha256=sha(expected),fault_sector=sector,log_poison_offset=off)
      if mode in bad or mode=='serial':assert 'STANDARD_MOUNT_PARALLEL 'not in log
      else:
        pr=orig.fields(log,'STANDARD_MOUNT_PARALLEL')
        if a.probe=='fallback':
          assert pr['queued']==pr['joined']==0 and pr['fallback']==1 and pr['rc']==rc and 'MOUNT_PARALLEL_TEST_FALLBACK'in log,pr
        else:
          assert pr['queued']==pr['joined']==1 and pr['fallback']==0 and pr['rc']==rc and pr['log_rc']==log_rc and pr['primary_rc']==primary_rc,pr
          assert pr['census_valid']==int(rc==0) and pr['total_ns']>=pr['worker_ns'] and pr['total_ns']>=pr['primary_ns'] and pr['overlap_ns']<=min(pr['worker_ns'],pr['primary_ns']),pr
          if not log_rc:assert pr['log_pages']==512 and pr['log_batches']==16,pr
          if a.probe=='delay':assert 'MOUNT_PARALLEL_TEST_DELAY'in log and pr['worker_ns']>=150_000_000 and pr['join_wait_ns']>=50_000_000,pr
        row['parallel']=pr
      if rc==0:
        sv=orig.fields(log,'STANDARD_FAST_SUMMARY');assert sv['acknowledgements']==sv['maps']==sv['full_census']==sv['pending']==0,sv;row['session']=sv
        row['validation']=orig.fields(log,'STANDARD_VALIDATION');row['cold_capture']=orig.fields(log,'COLD_MFT_CAPTURE')
        native_rd=rg.typed.native_init(w,k,native,[v,r]);ro=rg.base.runvm(k,im,native_rd,readonly=True);assert 'WARNING:' not in ro and 'BUG:' not in ro
        row['native_readonly']=True
      else:assert 'STANDARD_MOUNT native_initial=1' not in log and 'STANDARD_FAST_SUMMARY ' not in log
      assert im.read_bytes()==expected and sm.native_records(expected,f['ids'])==records
      assert nt.cli('ntfscat',str(im),'/$LogFile')==logtruth and nt.cli('ntfscat',str(im),'/$Bitmap')==bitmap
      for name,val in [('stream.bin',v),('lab-reserved.bin',r)]:assert nt.cli('ntfscat',str(im),'/'+name)==val
      row['whole_fixture_unchanged']=True;print('MOUNT_PARALLEL_ADMISSION_ROW '+json.dumps(row),flush=True);im.unlink()
print('MOUNT_PARALLEL_ADMISSION_PASS',flush=True)
