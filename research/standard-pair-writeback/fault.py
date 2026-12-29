#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Actual QEMU blkdebug failure targeted at one of two native metadata groups.
No host mounts, real devices, successful failed-epoch ack, or crash-recovery claim.
"""
import argparse,fcntl,hashlib,importlib.util,json,os,re,struct,subprocess,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('writer',HERE.parent/'standard-direct-writer'/'test.py')
writer=importlib.util.module_from_spec(spec);spec.loader.exec_module(writer)
sm,pr,nt,B,R,a,rg=writer.sm,writer.pr,writer.nt,writer.B,writer.R,writer.a,writer.rg
def runfault(k,img,rd,off,t):
    assert img.is_file()and not img.is_symlink()and img.stat().st_nlink==1 and img.stat().st_size==rg.base.V
    cfg=t/'fault.conf'
    if off is None:
        # State changes at the first device flush (dirty guard); the next
        # flush errors once, after both actual home completions.
        cfg.write_text('[set-state]\nevent = "flush_to_disk"\nstate = "1"\nnew_state = "2"\n\n[inject-error]\nevent = "flush_to_disk"\nstate = "2"\niotype = "flush"\nerrno = "5"\nonce = "on"\nimmediately = "on"\n')
    else:
        cfg.write_text(f'[inject-error]\nevent = "write_aio"\niotype = "write"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{off//512}"\n')
    extra=[]
    for env,option in [('RK_SWAP_BIOS','-bios'),('RK_SWAP_QEMU_L','-L')]:
        if env in os.environ:extra += [option,os.environ[env]]
    cmd=['qemu-system-x86_64','-machine','pc,accel=tcg','-cpu','max','-smp','2','-m','512','-nodefaults','-display','none','-serial','stdio','-monitor','none','-nic','none','-no-reboot',*extra,'-kernel',k/'vmlinuz','-initrd',rd,'-append','console=ttyS0 rdinit=/init panic=3 loglevel=7','-drive',f'if=none,id=rd0,file=blkdebug:{cfg}:{img},format=raw,cache=none','-device','virtio-blk-pci,drive=rd0,logical_block_size=512,physical_block_size=4096']
    with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
        fcntl.flock(lk,fcntl.LOCK_EX);p=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240)
    log=p.stdout.decode(errors='replace');print(log[-7000:],flush=True)
    assert p.returncode==0 and 'SWAP_GUEST=PASS' in log and '=FAIL' not in log and 'BUG:' not in log and 'WARNING:' not in log, log[-5000:]
    assert 'DIRECT_UNCLEAN_SHUTDOWN=-5' in log and 'buffered DATA writeback failed (-5)' in log
    return log
def kv(log,tag):
    found=re.findall(tag+r' ([^\r\n]+)',log);assert len(found)==1,(tag,found)
    return {k:int(v)for k,v in re.findall(r'(\w+)=(-?\d+)(?:\s|$)',found[0])}
def main(args):
    assert os.geteuid()!=0 and args.module.is_file() and not args.module.is_symlink() and (not args.raw or args.bound) and (not args.wave or args.raw) and (not args.compiled or args.wave)
    k=Path(os.environ['RK_SWAP_MODULES']);ko=args.module.read_bytes()
    vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
    truth=bytearray(v);truth[61*B:65*B]=bytes([0x9d])*(4*B);truth=bytes(truth)
    rows=[]
    with tempfile.TemporaryDirectory(prefix='rntfs-pair-eio-')as tmp:
        z=Path(tmp);exe=z/'pid1'
        subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',HERE/'fault_guest.c','-o',exe],check=True)
        for density in args.density:
            d=z/density;d.mkdir()
            f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024 if density=='dense'else 0)
            image=f['image'];seed=image.read_bytes();wire,_,_,_=writer.base.bundle(image,f['ids'])
            g=struct.unpack_from('<Q',seed,48)[0]*B;mirror=struct.unpack_from('<Q',seed,56)[0]*B
            assert seed[g:g+B]==seed[mirror:mirror+B]
            _,state,table,lcns,shape=pr.wrapped_inputs(seed,f['ids'])
            _,info=pr.one(*state,f['ids'][0],table,pr.TIMES[0])
            assert info['node']>=0
            loc={'file':shape['target_group_lcn']*B,'indx':lcns[info['node']]*B}
            assert len({*loc.values(),g,mirror})==4
            entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),
                     ('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),
                     ('roadntfs-test-pin',0o100400,f['regpin'],0,0),('roadntfs-direct-pin',0o100400,hashlib.sha256(wire).digest(),0,0),
                     ('roadntfs-direct-seed',0o100400,wire,0,0),('roadntfs-direct-rw-lab',0o100400,b'DIRECT-NTFS-LAB1',0,0),
                     ('roadntfs-ordinary-contract',0o100400,b'ORDINARY-NTFS-L1',0,0)]
            if args.bound:entries.append(('bound',0o100400,b'1',0,0))
            if args.raw:entries.append(('raw',0o100400,b'1',0,0))
            if args.wave:entries.append(('wave',0o100400,b'1',0,0))
            if args.compiled:entries.append(('compiled',0o100400,b'1',0,0))
            rd=d/'fault.gz';rd.write_bytes(rg.typed.newc(entries))
            for mode in args.faults:
                w=d/mode;w.mkdir();im=w/'disk.img';im.write_bytes(seed)
                assert im.read_bytes()==seed
                log=runfault(k,im,rd,loc.get(mode),w)
                result=kv(log,'PAIR_FAULT_RESULT');assert result['first_errno']==result['second_errno']==result['next_write_errno']==5 and result['reopen_errno']>0
                ds=kv(log,'DIRECT_WRITER_SUMMARY');ps=kv(log,'DIRECT_PAIR_SUMMARY');ss=kv(log,'STANDARD_SUMMARY')
                bs=writer.bound_oracle(log,1,args.bound,False)
                raw_stats=writer.raw_oracle(log,1,args.raw,False)
                compiled=writer.compiled_oracle(log,1,args.compiled,False)
                ws=kv(log,'DIRECT_WAVE_SUMMARY') if args.wave else None
                assert ds['rc']==-5 and ds['dirty']==1 and ds['guard_transitions']==1 and ds['checked_flushes']==1,ds
                assert ss['rc']==-5 and ss['batches']==0 and ss['errors']>=1,ss
                if args.wave:
                    # Prove this is a real wave I/O failure, not a fallback
                    # to the previously tested writeback path.
                    writer.pair_oracle(log,0,True)
                    assert ws['enabled']==ws['attempts']==1 and ws['fallbacks']==0 and ws['submits']==ws['waits']==2,ws
                    if mode=='flush':assert ws['completed']==1 and ws['errors']==0 and ds['metadata_pages']==4,ws
                    else:assert ws['completed']==0 and ws['errors']==1 and ds['metadata_pages']==2,ws
                    assert 'I/O error' in log
                else:
                    assert ps['enabled']==ps['epochs']==1 and ps['waits']==2,ps
                    if mode=='flush':
                        assert ps['completed']==1 and ps['errors']==0 and ps['submits']==2 and ds['metadata_pages']==4,ps
                    else:
                        assert ps['completed']==0 and ps['errors']==1 and 1<=ps['submits']<=2 and ds['metadata_pages']==2,ps
                        assert 'I/O error' in log
                after,_=writer.model(seed,f['ids'],truth,[(result['mtime'],result['ctime'])])
                dirty=a.guard(seed[g:g+B],True);raw=im.read_bytes();expect=bytearray(after)
                expect[g:g+B]=expect[mirror:mirror+B]=dirty
                outcomes={}
                for target,at in loc.items():
                    observed=raw[at:at+B]
                    if mode==target:assert observed==seed[at:at+B],(target,'failed request must be unchanged')
                    elif mode=='flush':assert observed==after[at:at+B],target
                    else:assert observed in (seed[at:at+B],after[at:at+B]),target
                    if observed==seed[at:at+B]:expect[at:at+B]=observed;outcomes[target]='old'
                    else:outcomes[target]='new'
                assert raw==bytes(expect),'unexpected raw bytes outside exact guarded epoch'
                row=dict(case=density,fault=mode,locations=loc,dirty_primary=g,dirty_mirror=mirror,result=result,writer=ds,pair=ps,bound=bs,raw_stamp=raw_stats,wave=ws,compiled=compiled,standard=ss,metadata_outcomes=outcomes,exact_raw=True,module_sha256=writer.sha(ko),postimage_sha256=writer.sha(raw),guest_sha256=writer.sha(exe.read_bytes()),cfg=(w/'fault.conf').read_text())
                rows.append(row);print('DIRECT_PAIR_EIO_ROW '+json.dumps(row),flush=True)
                if args.output:args.output.write_text(json.dumps(rows,indent=2)+'\n')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True)
    p.add_argument('--density',nargs='+',choices=['sparse','dense'],default=['sparse','dense'])
    p.add_argument('--faults',nargs='+',choices=['file','indx','flush'],default=['file','indx','flush'])
    p.add_argument('--bound',action='store_true');p.add_argument('--raw',action='store_true');p.add_argument('--wave',action='store_true');p.add_argument('--compiled',action='store_true');p.add_argument('--output',type=Path);main(p.parse_args())
