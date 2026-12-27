#!/usr/bin/env python3
"""Actual deterministic QEMU blkdebug failure: pre-ACTIVE DATA and
post-ACK asynchronous or reuse HOME. No external devices."""
from pathlib import Path
import os,shutil,subprocess as sp,tempfile,random,sys
import buffered_gate as gate
typed=gate.typed;base=gate.base;nt=gate.nt;B=gate.B;N=gate.N;HERE=gate.HERE

def runfault(kernel,img,rd,off,t):
    nt.ck(img.is_file() and not img.is_symlink() and img.stat().st_nlink==1 and img.stat().st_size==base.V,'regular lab image only')
    cfg=t/'fault.conf';cfg.write_text(f'[inject-error]\nevent = "write_aio"\niotype = "write"\nerrno = "5"\nonce = "on"\nimmediately = "on"\nsector = "{off//512}"\n')
    extra=[]
    for env,option in [('RK_SWAP_BIOS','-bios'),('RK_SWAP_QEMU_L','-L')]:
        if env in os.environ:extra += [option,os.environ[env]]
    cmd=['qemu-system-x86_64','-machine','pc,accel=tcg','-cpu','max','-smp','2','-m','512','-nodefaults','-display','none','-serial','stdio','-monitor','none','-nic','none','-no-reboot',*extra,'-kernel',kernel/'vmlinuz','-initrd',rd,'-append','console=ttyS0 rdinit=/init panic=3 loglevel=7','-drive',f'if=none,id=rd0,file=blkdebug:{cfg}:{img},format=raw,cache=none','-device','virtio-blk-pci,drive=rd0,logical_block_size=512,physical_block_size=4096']
    p=sp.run(cmd,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=240)
    log=p.stdout.decode(errors='replace');print(log[-6500:],flush=True)
    nt.ck(p.returncode==0 and 'SWAP_GUEST=PASS' in log and '=FAIL' not in log and 'BUG:' not in log and 'WARNING:' not in log and 'I/O error' in log,'actual blkdebug guest proof')
    nt.ck('TYPED_UNCLEAN_SHUTDOWN=-5' in log,'failure must not declare clean shutdown');cfg.unlink();return log

def exact_partial_guard(img,seed,f,v,off):
    raw=img.read_bytes();c=f['ranges'][2]
    d=typed.desc(f,1,1,0,v[1]);g=typed.marker(f['cookie'],typed.GUARD,1,1,0,typed.crc(d));m0=typed.marker(f['cookie'],typed.INIT,0,0,0,0)
    nt.ck(raw[c:c+2*B]==m0*2 and raw[c+2*B:c+4*B]==g*2,'DATA EIO must retain selected GUARD')
    nt.ck(raw[c+(4+typed.DP)*B:c+(4+2*typed.DP)*B]==d,'failed payload exact typed descriptor')
    nt.ck(all(raw[p:p+B]==val for p,val in zip(f['plans'],f['groups'][0])),'no HOME before DATA completion')
    nt.ck(raw[f['guard']:f['guard']+B]==f['dirty'][0] and raw[f['mirror']:f['mirror']+B]==f['dirty'][1],'failed DATA retains native dirty guard')
    start=f['ranges'][1];n=off-start
    nt.ck(raw[start:off]==v[1][:n] and raw[off:start+N]==typed.seed_reserved[n:],'only exact completed scratch prefix changed')
    nt.ck(raw[f['ranges'][0]:f['ranges'][0]+N]==v[0],'old user bytes intact')
    ranges=sorted([(c,c+typed.CTL),(start,start+N),(f['guard'],f['guard']+B),(f['mirror'],f['mirror']+B)])
    o=0
    for p,q in ranges:nt.ck(raw[o:p]==seed[o:p],'other native bytes changed');o=q
    nt.ck(raw[o:]==seed[o:],'other native tail changed')

def main():
    kernel=Path(os.environ['RK_SWAP_MODULES']).resolve();v=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)]
    v[2]=v[2][:B]+v[1][B:-B]+v[2][-B:];typed.seed_reserved=random.Random(91).randbytes(N)
    with tempfile.TemporaryDirectory(prefix='rntfs-typed-fault-') as name:
        t=Path(name);exe=t/'pid1';sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',HERE/'guest_buffered_init.c','-o',exe],check=True)
        f=typed.generate(t,True,v,typed.seed_reserved);image=f['image'];seed=image.read_bytes();bitmap=nt.cli('ntfscat',str(image),'/$Bitmap')
        src=t/'src';gate.instrument(src,f);ko=base.build(src,kernel)
        rec={i:base.mkinit(t,v,ko,exe.read_bytes(),1,0,i) for i in (0,1)}
        for mode,off in ((4,f['ranges'][1]+N//2),(5,f['plans'][1]),(6,f['plans'][1])):
            img=t/f'mode-{mode}.img';shutil.copyfile(image,img);rd=base.mkinit(t,v,ko,exe.read_bytes(),mode,0,0)
            log=runfault(kernel,img,rd,off,t);rd.unlink()
            if mode==4:
                nt.ck('TYPED_GUEST_DATA_EIO=PASS' in log and 'TYPED_GUEST_ACK=' not in log and 'TYPED_BUFFERED_ACTIVE' not in log,'DATA EIO no ACK')
                exact_partial_guard(img,seed,f,v,off);epoch=0
            else:
                nt.ck('TYPED_GUEST_ACK=1' in log and 'TYPED_GUEST_ACK=2' not in log and 'TYPED_BUFFERED_ACTIVE attempt=2' not in log,'HOME error does not activate next mapping')
                nt.ck(('TYPED_GUEST_WORKER_EIO=PASS' if mode==5 else 'TYPED_GUEST_REUSE_EIO=PASS') in log,'expected HOME error actor')
                typed.exact_cut(img,f,v,5);epoch=1
            base.runvm(kernel,img,rec[epoch]);typed.exact(img,seed,f,epoch,v,bitmap);img.unlink()
            print('TYPED_BUFFERED_EIO_PASS',mode,'epoch',epoch,flush=True)
if __name__=='__main__':main()
