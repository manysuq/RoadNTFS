#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check only existing ordinary guard transitions under disposable QEMU EIO."""
import argparse,fcntl,hashlib,importlib.util,json,os,struct,subprocess,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
P=HERE.parent/'standard-pair-writeback'/'fault.py'
spec=importlib.util.spec_from_file_location('pair',P);base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
w,sm,pr,a,rg,B=base.writer,base.sm,base.pr,base.a,base.rg,base.B
CASES=('opening-mirror','opening-flush','closing-mirror','closing-flush')

def guest(d):
    s=(P.parent/'fault_guest.c').read_text()
    s=s.replace('const char *tags[]={','const char *tags[]={"DIRECT_NATIVE_META_SUMMARY ","DIRECT_OWNED_COHORT_SUMMARY ",')
    lo=s.index(' module("/rust_ntfs.ko",');hi=s.index('\n',lo)
    opts='OPT " ordinary_bound_prepare=1 ordinary_raw_stamp=1 ordinary_meta_wave=1 ordinary_compiled_stamp=1 ordinary_scatter_epochs=1"'
    typed=opts[:-1]+' ordinary_native_meta_txn=1"'
    owned=typed[:-1]+' ordinary_owned_cohort=1"'
    shadow=owned[:-1]+' ordinary_scope_shadow=1 direct_projection_shadow=1 direct_locator_shadow=1"'
    s=s[:lo]+f' module("/rust_ntfs.ko",access("/owned-shadow",F_OK)==0?{shadow}:access("/owned",F_OK)==0?{owned}:access("/typed-meta",F_OK)==0?{typed}:{opts});'+s[hi:]
    lo=s.index(' errno=0;int x=fsync(f)');hi=s.index(' stop(1);return 0;',lo)
    s=s[:lo]+''' int closing=access("/closing",F_OK)==0;
 errno=0;int x=fsync(f),e=errno;int ey=-1,ez=-1;
 if(closing){ck(x==0,"first fsync acknowledged before closure fault");}
 else{
   ck(x==-1&&e==EIO,"opening guard fsync failure");
   errno=0;int y=fsync(f);ey=errno;ck(y==-1&&ey==EIO,"latched fsync failure");
   memset(data,0x4a,sizeof(data));
   errno=0;ssize_t z=pwrite(f,data,sizeof(data),161*B);ez=errno;ck(z==-1&&ez==EIO,"latched write failure");
 }
 errno=0;int cl=close(f),ec=errno;ck(!umount("/mnt"),"unmount failed session");
 trace();
 errno=0;int re=mount("/dev/vda","/mnt","rntfsstdord",flags,"standard_native_ordinary"),er=errno;
 if(!closing)ck(re==-1,"opening guard dirty/mismatch must refuse ordinary remount");
 if(re==0)ck(!umount("/mnt"),"empty clean remount");
 printf("GUARD_FAULT_RESULT first_rc=%d first_errno=%d second_errno=%d next_write_errno=%d close_rc=%d close_errno=%d reopen_rc=%d reopen_errno=%d mtime=%llu ctime=%llu\\n",x,e,ey,ez,cl,ec,re,er,m,c);
'''+s[hi:]
    src=d/'guard_guest.c';src.write_text(s);exe=d/'pid1'
    subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',src,'-o',exe],check=True)
    return exe.read_bytes()

def run(k,img,rd,case,mirror,out):
    assert img.is_file()and not img.is_symlink()and img.stat().st_nlink==1 and img.stat().st_size==rg.base.V
    closing=case.startswith('closing-');flush=case.endswith('-flush');state=3 if closing else 1
    cfg=out/'fault.conf'
    text=''.join(f'[set-state]\nevent = "flush_to_disk"\nstate = "{i}"\nnew_state = "{i+1}"\n\n'for i in range(1,state))
    text+=f'[inject-error]\nevent = "{"flush_to_disk" if flush else "write_aio"}"\nstate = "{state}"\niotype = "{"flush" if flush else "write"}"\nerrno = "5"\nonce = "on"\nimmediately = "on"\n'
    if not flush:text+=f'sector = "{mirror//512}"\n'
    cfg.write_text(text)
    extra=[]
    for env,option in [('RK_SWAP_BIOS','-bios'),('RK_SWAP_QEMU_L','-L')]:
        if env in os.environ:extra += [option,os.environ[env]]
    cmd=['qemu-system-x86_64','-machine','pc,accel=tcg','-cpu','max','-smp','2','-m','512','-nodefaults','-display','none','-serial','stdio','-monitor','none','-nic','none','-no-reboot',*extra,
        '-kernel',k/'vmlinuz','-initrd',rd,'-append','console=ttyS0 rdinit=/init panic=3 loglevel=7',
        '-drive',f'if=none,id=rd0,file=blkdebug:{cfg}:{img},format=raw,cache=none','-device','virtio-blk-pci,drive=rd0,logical_block_size=512,physical_block_size=4096']
    with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
        fcntl.flock(lk,fcntl.LOCK_EX);p=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240)
    log=p.stdout.decode(errors='replace');print(log[-10000:],flush=True)
    assert p.returncode==0 and 'SWAP_GUEST=PASS'in log and '=FAIL'not in log and 'BUG:'not in log and 'WARNING:'not in log,log[-6000:]
    assert 'DIRECT_UNCLEAN_SHUTDOWN=-5' in log,'fault did not reach checked guard'
    return log,text

def main(args):
    assert os.geteuid()!=0 and args.module.is_file()and not args.module.is_symlink()
    k=Path(os.environ['RK_SWAP_MODULES']);ko=args.module.read_bytes();vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
    truth=bytearray(v);truth[61*B:65*B]=bytes([0x9d])*(4*B);truth=bytes(truth);rows=[]
    with tempfile.TemporaryDirectory(prefix='rntfs-guard-eio-')as tmp:
        z=Path(tmp);exe=guest(z)
        for density in args.density:
            d=z/density;d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
            seed=f['image'].read_bytes();wire,_,_,_=w.base.bundle(f['image'],f['ids'])
            g=struct.unpack_from('<Q',seed,48)[0]*B;m=struct.unpack_from('<Q',seed,56)[0]*B
            assert seed[g:g+B]==seed[m:m+B]
            dirty=a.guard(seed[g:g+B],True);clean=a.guard(dirty,False)
            entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),
              ('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),('rust_ntfs.ko',0o100400,ko,0,0),
              ('roadntfs-test-pin',0o100400,f['regpin'],0,0),('roadntfs-direct-pin',0o100400,hashlib.sha256(wire).digest(),0,0),
              ('roadntfs-direct-seed',0o100400,wire,0,0),('roadntfs-direct-rw-lab',0o100400,b'DIRECT-NTFS-LAB1',0,0),
              ('roadntfs-ordinary-contract',0o100400,b'ORDINARY-NTFS-L1',0,0)]
            for case in args.cases:
                closing=case.startswith('closing-');flush=case.endswith('-flush')
                for mode in args.modes:
                    typed=mode in ('typed','owned','owned-shadow');owned=mode.startswith('owned');shadow=mode=='owned-shadow';t=d/(case+'-'+mode);t.mkdir();im=t/'disk.img';im.write_bytes(seed);assert im.read_bytes()==seed
                    flags=[]
                    if closing:flags.append(('closing',0o100400,b'1',0,0))
                    if typed:flags.append(('typed-meta',0o100400,b'1',0,0))
                    if owned:flags.append(('owned',0o100400,b'1',0,0))
                    if shadow:flags.append(('owned-shadow',0o100400,b'1',0,0))
                    rd=t/'init.gz';rd.write_bytes(rg.typed.newc(entries+flags));log,cfg=run(k,im,rd,case,m,t)
                    q=base.kv(log,'GUARD_FAULT_RESULT');stats=base.kv(log,'DIRECT_WRITER_SUMMARY');st=base.kv(log,'STANDARD_SUMMARY')
                    # No data or timestamp mutation before a successful initial guard fence.
                    if closing:
                        assert q['first_rc']==q['first_errno']==0 and q['second_errno']==q['next_write_errno']==-1,q
                        expected,_=w.model(seed,f['ids'],truth,[(q['mtime'],q['ctime'])])
                    else:
                        assert q['first_rc']==-1 and q['first_errno']==q['second_errno']==q['next_write_errno']==5 and q['reopen_rc']==-1,q
                        expected=seed
                    raw=im.read_bytes();want=bytearray(expected);previous=dirty if closing else seed[g:g+B];next_guard=clean if closing else dirty
                    # Mirror write failure may be completed later by VM writeback
                    # during orderly shutdown; never claims successful flush.
                    assert raw[g:g+B]==next_guard,(case,'primary completed before mirror/flush')
                    assert raw[m:m+B] in ((next_guard,) if flush else (previous,next_guard)),case
                    want[g:g+B]=raw[g:g+B];want[m:m+B]=raw[m:m+B]
                    assert raw==bytes(want),'unexpected raw bytes outside exact guard and acknowledged overwrite'
                    if q['reopen_rc']==0:assert closing and raw[g:g+B]==raw[m:m+B]==clean
                    else:assert q['reopen_errno']>0
                    assert stats['rc']==st['rc']==-5 and stats['guard_transitions']==int(closing) and stats['dirty']==int(closing)
                    assert stats['checked_flushes']==(2 if closing else 0) and st['batches']==int(closing), (stats,st)
                    assert stats['metadata_pages']==(4 if closing else 0)+(2 if flush else 1),stats
                    native=base.kv(log,'DIRECT_NATIVE_META_SUMMARY')
                    if typed:
                        assert native['enabled']==1 and native['state']==3 and native['prepares']==(3 if closing else 1) and native['commits']==(2 if closing else 0) and native['aborts']==1 and native['shadows']==((3 if closing else 1) if shadow else 0),native
                    else:assert native['enabled']==0,native
                    cohort=None
                    if 'DIRECT_OWNED_COHORT_SUMMARY ' in log:
                        cohort=base.kv(log,'DIRECT_OWNED_COHORT_SUMMARY')
                        assert cohort['enabled']==int(owned) and cohort['token']==0 and cohort['mutable_alias']==int(not owned),cohort
                        if owned:
                            assert cohort['state']==3 and 0<cohort['owner_bytes']<cohort['copy_engine_bytes'],cohort
                            assert cohort['copy_prepares']==((3 if closing else 1) if shadow else 0) and cohort['copy_commits']==((2 if closing else 0) if shadow else 0),cohort
                            assert cohort['shadow_checks']==((13 if closing else 3) if shadow else 0) and cohort['shadow_state']==(3 if shadow else 0),cohort
                    else:assert not owned
                    row=dict(case=density,fault=case,mode=mode,seed_sha256=w.sha(seed),module_sha256=w.sha(ko),guest_sha256=w.sha(exe),
                      result=q,writer=stats,standard=st,native_meta=native,owned_cohort=cohort,exact_raw=True,primary='next',mirror='next'if raw[m:m+B]==next_guard else 'previous',
                      postimage_sha256=w.sha(raw),cfg=cfg)
                    rows.append(row);print('GUARD_EIO_ROW '+json.dumps(row),flush=True)
                    if args.output:args.output.write_text(json.dumps(rows,indent=2)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True)
    p.add_argument('--density',nargs='+',choices=['sparse','dense'],default=['sparse','dense'])
    p.add_argument('--modes',nargs='+',choices=['old','typed','owned','owned-shadow'],default=['old','typed'])
    p.add_argument('--cases',nargs='+',choices=CASES,default=CASES);p.add_argument('--output',type=Path);main(p.parse_args())
