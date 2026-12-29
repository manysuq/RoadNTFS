#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Cold native read-window whole-image refusal/control proof on generated regular images."""
import argparse,fcntl,hashlib,importlib.util,json,os,re,struct,subprocess,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('writer',HERE.parent/'standard-direct-writer'/'test.py')
writer=importlib.util.module_from_spec(spec);spec.loader.exec_module(writer)
rg,sm,pr,B,R=writer.rg,writer.sm,writer.pr,writer.B,writer.R
OPT='standard_native_direct=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_grouped=1 standard_log_batch=1 standard_native_ordinary=1 ordinary_pair_writeback=1 ordinary_bound_prepare=1 ordinary_raw_stamp=1 ordinary_scatter_epochs=1 ordinary_capture_window=1'
def run(args):
    assert os.geteuid()!=0 and args.module.is_file()and not args.module.is_symlink()
    k=Path(os.environ['RK_SWAP_MODULES']);ko=args.module.read_bytes()
    vs,rs=rg.payload();v=vs[0];r=rs[:2048*B]
    with tempfile.TemporaryDirectory(prefix='rntfs-native-read-test-')as tmp:
        z=Path(tmp);src=(HERE.parent/'standard-pair-writeback'/'fault_guest.c').read_text()
        # Borrow only existing checked PID1 setup; no test in this file writes to /dev/vda.
        a=src.index('static char msgs');b=src.index('int main(void)',a)
        src=src[:a]+src[b:];a=src.index(' module("/rust_ntfs.ko",')
        src=src[:a]+(' module("/rust_ntfs.ko","'+OPT+'");\n')+r'''
 int fail=access("/expect-error",F_OK)==0;
 errno=0;int x=mount("/dev/vda","/mnt","rntfsstdord",MS_NOSUID|MS_NODEV|MS_NOATIME,"standard_native_ordinary"),e=errno;
 if(fail){ck(x==-1&&(e==EIO||e==EUCLEAN),"read-error mount refused");}
 else{ck(x==0,"same clean control");ck(!umount("/mnt"),"unmount no changes");}
 printf("COLD_READ_RESULT failed=%d err=%d\n",x<0,x<0?e:0);stop(1);return 0;
}
'''
        guest=z/'guest.c';guest.write_text(src);exe=z/'pid1'
        subprocess.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',guest,'-o',exe],check=True)
        d=z/'dense';d.mkdir();f=sm.gate.prep(d,True,[v]*3,r,0,bystanders=1024)
        srcimg=f['image'];seed=srcimg.read_bytes();wire,_,_,_=writer.base.bundle(srcimg,f['ids'])
        m0=struct.unpack_from('<Q',seed,48)[0]*B
        mft,_,_=pr.stream(seed,pr.decode(seed[m0:m0+R]),0x80)
        up,runs,_=pr.stream(seed,pr.decode(mft[10*R:11*R]),0x80)
        assert len(up)==32*B
        q=[(l+16-vcn)*B for vcn,l,n in runs if vcn<=16<vcn+n];assert len(q)==1
        sector=q[0]//512
        ent=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),
             ('proc',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),
             ('roadntfs-test-pin',0o100400,f['regpin'],0,0),('roadntfs-direct-pin',0o100400,hashlib.sha256(wire).digest(),0,0),
             ('roadntfs-direct-seed',0o100400,wire,0,0),('roadntfs-direct-rw-lab',0o100400,b'DIRECT-NTFS-LAB1',0,0),
             ('roadntfs-ordinary-contract',0o100400,b'ORDINARY-NTFS-L1',0,0)]
        result=[]
        for fail in (False,True):
            img=d/('fault.img' if fail else 'control.img');img.write_bytes(seed)
            assert img.is_file() and not img.is_symlink() and img.stat().st_nlink==1 and img.stat().st_size==rg.base.V
            rd=d/'guest.gz';rd.write_bytes(rg.typed.newc(ent+([('expect-error',0o100400,b'1',0,0)] if fail else [])))
            cfg=d/'read-error.conf';cfg.write_text('[inject-error]\nevent = "read_aio"\niotype = "read"\nerrno = "5"\nonce = "off"\nimmediately = "on"\nsector = "'+str(sector)+'"\n')
            drive=f'blkdebug:{cfg}:{img}' if fail else str(img)
            extra=[]
            for env,option in [('RK_SWAP_BIOS','-bios'),('RK_SWAP_QEMU_L','-L')]:
                if env in os.environ:extra += [option,os.environ[env]]
            cmd=['qemu-system-x86_64','-machine','pc,accel=tcg','-cpu','max','-smp','2','-m','512','-nodefaults','-display','none','-serial','stdio','-monitor','none','-nic','none','-no-reboot',*extra,'-kernel',k/'vmlinuz','-initrd',rd,'-append','console=ttyS0 rdinit=/init panic=3 loglevel=7','-drive',f'if=none,id=rd0,file={drive},format=raw,cache=none','-device','virtio-blk-pci,drive=rd0,logical_block_size=512,physical_block_size=4096']
            with open(os.environ['POOL_TIMING_LOCK'],'a')as lk:
                fcntl.flock(lk,fcntl.LOCK_EX);p=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240)
            log=p.stdout.decode(errors='replace');print(log[-2200:],flush=True)
            assert p.returncode==0 and 'SWAP_GUEST=PASS' in log and '=FAIL' not in log and 'BUG:' not in log and 'WARNING:' not in log
            m=re.findall(r'COLD_READ_RESULT failed=(\d+) err=(\d+)',log);assert len(m)==1 and int(m[0][0])==int(fail)
            h=writer.sha(img.read_bytes());assert h==writer.sha(seed)
            result.append(dict(fault='read' if fail else 'none',file='$UpCase',vcn=16,sector=sector,errno=int(m[0][1]),image_unchanged=h==writer.sha(seed),image_sha256=h,guest_sha256=writer.sha(exe.read_bytes()),module_sha256=writer.sha(ko)))
        args.output.write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--module',type=Path,required=True);p.add_argument('--output',type=Path,required=True);run(p.parse_args())
