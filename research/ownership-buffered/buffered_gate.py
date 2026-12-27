#!/usr/bin/env python3
"""Disposable typed buffered/async HOME gate. No production source edits."""
from pathlib import Path
import sys,os,subprocess as sp,tempfile,random,shutil
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-typed'))
import ledger_gate as typed
base=typed.base;nt=typed.nt;N=typed.N;B=typed.B

def instrument(dst,f):
    typed.instrument(dst,f)
    p=dst/'guest_swap_kernel.h';s=p.read_text()
    old='if(!rc)pr_info("TYPED_MOUNT state=%u seq=%llu attempt=%llu epoch=%llu\\n",s.state,s.seq,s.attempt,current_epoch(&s));'
    nt.ck(s.count(old)==1,'mount generation anchor')
    s=s.replace(old,'if(!rc){mnt->typed_epoch=current_epoch(&s);'+old+'}')
    # Original synchronous fixture can never be reached through VFS.
    s=s.replace('static ssize_t swap_write(','static __maybe_unused ssize_t swap_write(')
    p.write_text(s+'\n'+(HERE/'buffered_ledger.h').read_text())
    p=dst/'vfs.c';s=p.read_text()
    def sub(a,b):
        nonlocal s
        nt.ck(s.count(a)==1,'source drift: '+a[:90]);s=s.replace(a,b)
    sub('struct rntfs_file_data {','struct rntfs_file_data {\n    u64 typed_epoch;')
    sub('struct rntfs_sb {','struct typed_active;\nstruct rntfs_sb {\n    struct typed_active *typed_pending;\n    struct inode *typed_pin;\n    struct delayed_work typed_drain_work;\n    u64 typed_epoch;\n    bool typed_ready;')
    sub('\tinode->i_private = data;\n\tkfree(scratch);','    data->typed_epoch=mount->typed_epoch;\n\tinode->i_private = data;\n\tkfree(scratch);')
    sub('return swap_write(iocb,from);','return typed_buffered_write_iter(iocb,from);')
    sub('rc=swap_mount(sb);if(rc)goto fail;','rc=swap_mount(sb);if(rc)goto fail;\n    rc=typed_buffered_setup(sb);if(rc)goto fail;')
    sub('rc=rntfs_redo_cached_read(sb,mnt->parser,data->parser,data->resident,\n                                     mnt->redo,mnt->redo_cache,pos,mnt->redo_scratch,n);','{\n            if(inode->i_ino==SWAP_TARGET && typed_map(inode,mnt->typed_epoch)){rc=-EUCLEAN;goto out;}\n            if(inode->i_ino==SWAP_TARGET && mnt->typed_pending && pos==0){pr_info("TYPED_REFAULT_ACTIVE epoch=%llu\\n",mnt->typed_epoch);}\n            rc=rntfs_cached_read(sb,mnt->parser,data->parser,data->resident,pos,mnt->redo_scratch,n);\n            }')
    sub('static int rntfs_buffered_commit(struct address_space *mapping,struct rntfs_buffered_batch *b)\n{','static int rntfs_buffered_commit(struct address_space *mapping,struct rntfs_buffered_batch *b)\n{\n    return typed_buffered_commit(mapping,b);')
    sub('if (!mnt || !mnt->redo_async)\n        return 0;\n    mutex_lock(&mnt->write_lock);','if (!mnt || !mnt->redo_async)\n        return mnt && mnt->typed_ready && READ_ONCE(mnt->write_failed)?-EIO:0;\n    mutex_lock(&mnt->write_lock);')
    sub('return mnt && mnt->redo_async ? -EOPNOTSUPP : 0;','return mnt && (mnt->redo_async||mnt->typed_ready) ? -EOPNOTSUPP : 0;')
    sub('static void rntfs_redo_kill_sb(struct super_block *sb)\n{\n    struct rntfs_sb *mnt = sb->s_fs_info;','static void rntfs_redo_kill_sb(struct super_block *sb)\n{\n    struct rntfs_sb *mnt = sb->s_fs_info;\n    if(mnt&&mnt->typed_ready)typed_shutdown(sb);')
    sub('mount->redo_arena ? "EXPERIMENTAL buffered DATA / single-active 16MiB arena" :','mount->typed_ready ? "EXPERIMENTAL typed buffered / single-active MFT handoff" :')
    p.write_text(s)

def exact_active(img,seed,f,epoch,values):
    z=img.read_bytes();c=f['ranges'][2];seq=(epoch-1)*3+1
    d=typed.desc(f,seq,epoch,epoch-1,values[epoch]);digest=typed.crc(d)
    g=typed.marker(f['cookie'],typed.GUARD,seq,epoch,epoch-1,digest)
    a=typed.marker(f['cookie'],typed.ACTIVE,seq+1,epoch,epoch-1,digest)
    nt.ck(z[c+(seq%2)*2*B:c+(seq%2)*2*B+2*B]==g*2,'previous GUARD exact')
    ab=c+((seq+1)%2)*2*B
    nt.ck(z[ab:ab+2*B]==a*2,'selected ACTIVE exact')
    db=c+(4+(epoch%2)*typed.DP)*B
    nt.ck(z[db:db+typed.DP*B]==d,'selected descriptor exact')
    if epoch==2:
        db=c+(4+typed.DP)*B
        nt.ck(z[db:db+typed.DP*B]==typed.desc(f,1,1,0,values[1]),'old descriptor exact')
    nt.ck(all(z[p:p+B]==v for p,v in zip(f['plans'],f['groups'][epoch-1])),'ACK did not require HOME')
    nt.ck(z[f['guard']:f['guard']+B]==f['dirty'][0] and z[f['mirror']:f['mirror']+B]==f['dirty'][1],'native guard remains dirty')
    nt.ck(z[f['ranges'][(epoch-1)%2]:f['ranges'][(epoch-1)%2]+N]==values[epoch-1],'old HOME file exact')
    nt.ck(z[f['ranges'][epoch%2]:f['ranges'][epoch%2]+N]==values[epoch],'selected scratch exact')
    spans=sorted([(p,p+B) for p in f['plans']+[f['guard'],f['mirror']]]+[(p,p+N) for p in f['ranges'][:2]]+[(c,c+typed.CTL)])
    o=0
    for p,q in spans:
        nt.ck(z[o:p]==seed[o:p],'unrelated bytes changed while ACTIVE');o=q
    nt.ck(z[o:]==seed[o:],'unrelated tail while ACTIVE')

def check_log(log,lines):
    # All checks against actual complete kernel console, not truncated output.
    cursor=0
    for line in lines:
        n=log.find(line,cursor)
        nt.ck(n>=0,'missing or reordered actual guest proof: '+line);cursor=n+len(line)
    nt.ck('BUG:' not in log and 'WARNING:' not in log and 'TYPED_UNCLEAN_SHUTDOWN=' not in log,'guest kernel diagnostic')

def main():
    kernel=Path(os.environ['RK_SWAP_MODULES']).resolve()
    v=[random.Random(seed).randbytes(N) for seed in (3102,8673,404)]
    v[2]=v[2][:B]+v[1][B:-B]+v[2][-B:]
    typed.seed_reserved=random.Random(91).randbytes(N)
    layout=sys.argv[1:];nt.ck(layout in ([],['shared'],['split'],['smoke']),'layout or smoke')
    with tempfile.TemporaryDirectory(prefix='rntfs-buffered-gate-') as name:
        tmp=Path(name);exe=tmp/'pid1';native=tmp/'native'
        sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',HERE/'guest_buffered_init.c','-o',exe],check=True)
        sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',HERE.parent/'ownership-swap'/'guest_native_init.c','-o',native],check=True)
        for split in ((False,True) if not layout else (layout[0]=='split',)):
            t=tmp/('split' if split else 'shared');t.mkdir()
            f=typed.generate(t,split,v,typed.seed_reserved);image=f['image'];seed=image.read_bytes()
            bitmap=nt.cli('ntfscat',str(image),'/$Bitmap')
            src=t/'src';instrument(src,f);ko=base.build(src,kernel)
            rec={i:base.mkinit(t,v,ko,exe.read_bytes(),1,0,i) for i in range(3)}
            for cut in ([6] if layout==['smoke'] else [6,14,4,5,15,0]):
                img=t/f'cut-{cut}.img';shutil.copyfile(image,img)
                rd=base.mkinit(t,v,ko,exe.read_bytes(),0,cut,0)
                log=base.runvm(kernel,img,rd,cut);rd.unlink()
                first=['TYPED_PIN','TYPED_GUEST_VOLATILE_ACCEPT=1','TYPED_BUFFERED_ACTIVE attempt=1 epoch=1','TYPED_WB epoch=1 pages=4096 members=128','TYPED_GUEST_ACK=1']
                if cut==15:
                    check_log(log,first[:2]+['OWNERSHIP_CUT=15'])
                    nt.ck('TYPED_BUFFERED_ACTIVE' not in log and 'TYPED_GUEST_ACK=' not in log,'volatile write unexpectedly committed')
                    nt.ck(img.read_bytes()==seed,'volatile acceptance changed any medium bytes')
                    log=base.runvm(kernel,img,rec[0]);check_log(log,['TYPED_MOUNT state=0','TYPED_SHUTDOWN epoch=0']);typed.exact(img,seed,f,0,v,bitmap)
                    img.unlink();continue
                if cut==4:
                    check_log(log,first[:2]+['OWNERSHIP_CUT=4']);nt.ck('TYPED_GUEST_ACK=' not in log,'early ACK')
                    exact_active(img,seed,f,1,v);epoch=1
                elif cut==5:
                    check_log(log,first+['OWNERSHIP_CUT=5']);typed.exact_cut(img,f,v,5);epoch=1
                elif cut==6:
                    check_log(log,first+['TYPED_GUEST_RECLAIM_START','TYPED_REFAULT_ACTIVE epoch=1','TYPED_GUEST_REFAULT=1','OWNERSHIP_CUT=6'])
                    nt.ck('TYPED_DRAIN' not in log,'ACK proof must precede drain');exact_active(img,seed,f,1,v);epoch=1
                else:
                    check_log(log,first+['TYPED_GUEST_RECLAIM_START','TYPED_REFAULT_ACTIVE epoch=1','TYPED_GUEST_REFAULT=1','TYPED_DRAIN actor=reuse epoch=1','TYPED_BUFFERED_ACTIVE attempt=2 epoch=2','TYPED_WB epoch=2 pages=2 members=2','TYPED_GUEST_ACK=2','TYPED_REFAULT_ACTIVE epoch=2'])
                    epoch=2
                    if cut==14:exact_active(img,seed,f,2,v)
                    else:check_log(log,['TYPED_GUEST_ACK=2','TYPED_DRAIN actor=worker epoch=2','TYPED_SHUTDOWN epoch=2 wb_epochs=2 pages=4098 members=130 errors=0'])
                if cut:
                    log=base.runvm(kernel,img,rec[epoch]);check_log(log,['TYPED_REPLAY epoch='+str(epoch),'TYPED_SHUTDOWN epoch='+str(epoch)])
                typed.exact(img,seed,f,epoch,v,bitmap)
                nr=typed.native_init(t,kernel,native.read_bytes(),[v[epoch],v[epoch-1]])
                base.runvm(kernel,img,nr,readonly=True);nr.unlink();img.unlink()
            if layout!=['smoke']:
                img=t/'unmount-dirty.img';shutil.copyfile(image,img);rd=base.mkinit(t,v,ko,exe.read_bytes(),3,0,0)
                log=base.runvm(kernel,img,rd)
                check_log(log,['TYPED_GUEST_VOLATILE_ACCEPT=1','TYPED_BUFFERED_ACTIVE attempt=1 epoch=1','TYPED_WB epoch=1 pages=4096 members=128','TYPED_DRAIN actor=unmount epoch=1','TYPED_SHUTDOWN epoch=1 wb_epochs=1 pages=4096 members=128 errors=0'])
                nt.ck('TYPED_GUEST_ACK=' not in log,'dirty unmount no explicit fsync')
                typed.exact(img,seed,f,1,v,bitmap);img.unlink();rd.unlink()
            print('TYPED_BUFFERED_GATE_PASS', 'split' if split else 'shared',layout or 'full',flush=True)
            shutil.rmtree(t)
if __name__=='__main__':main()
