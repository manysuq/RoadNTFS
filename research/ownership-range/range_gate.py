#!/usr/bin/env python3
"""Range-scoped buffered ownership in a disposable copy of the real module.
Never opens a host device; all I/O uses brand new per-test regular images."""
from pathlib import Path
import sys,os,struct,random,subprocess as sp,tempfile,shutil
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ownership-buffered'))
import buffered_gate as buf
typed=buf.typed;base=buf.base;nt=buf.nt;N=buf.N;B=buf.B
import partial_pairs as pairs
K=4096
def replace1(s,old,new):
    nt.ck(s.count(old)==1,'source drift: '+old[:100]);return s.replace(old,new)
def between(s,left,right,new):
    nt.ck(s.count(left)==1,'source drift: '+left)
    i=s.index(left);j=s.index(right,i);return s[:i]+new+s[j:]
def marker(cookie,state,seq,attempt,epoch,digest,tag=b'RNRG4K01'):
    s=bytearray(typed.marker(cookie,state,seq,attempt,epoch,digest))
    s[:8]=tag;struct.pack_into('<I',s,40,1);struct.pack_into('<I',s,B-4,typed.crc(s[:-4]));return bytes(s)
def generate(t,split,values,reserve,tag=b'RNRG4K01'):
    f=typed.generate(t,split,values,reserve)
    with f['image'].open('r+b') as out:
        out.seek(f['ranges'][2]);out.write(marker(f['cookie'],0,0,0,0,0,tag)*2);out.flush();os.fsync(out.fileno())
    return f
def instrument(dst,f):
    buf.instrument(dst,f)
    rust=dst/'guest_swap_rust.rs';rust.write_text(rust.read_text()+'\n'+(HERE/'range_expected.rs').read_text())
    shutil.copyfile(HERE/'range_codec.rs',dst/'range_codec.rs')
    v=dst/'vfs.c';v.write_text(replace1(v.read_text(),'    bool typed_ready;','    u8 range_side[512];\n    bool typed_ready;'))
    p=dst/'guest_swap_kernel.h';s=p.read_text()
    s=s.replace('RNSW4K02','RNRG4K01').replace('RNSWDS02','RNRGDS01').replace('put_unaligned_le32(2,out+40)','put_unaligned_le32(1,out+40)').replace('put_unaligned_le32(2,d+40)','put_unaligned_le32(1,d+40)').replace('put_unaligned_le32(1,d+44)','put_unaligned_le32(3,d+44)')
    s=replace1(s,'static bool valid_choice(', (HERE/'range_history.h').read_text()+'\nstatic bool valid_choice(')
    s=replace1(s,'s->seq>=s->attempt&&s->seq<=LIMIT_EPOCH*3&&','range_reachable(s)&&')
    s=replace1(s,'        if(memcmp(w->a,"RNRG4K01",8)', '''        if(!memcmp(w->a,"RNSW4K02",8)||!memcmp(w->a,"RNMX4K03",8))return -EUCLEAN;
        if(memcmp(w->a,"RNRG4K01",8)''')
    s=replace1(s,'    return found?0:-EUCLEAN;','''    if(!found)return -EUCLEAN;
    for(i=0;i<4;i++)if(valid[i])for(j=0;j<4;j++)
        if(valid[j]&&seen[i].seq<seen[j].seq&&!range_history(&seen[i],&seen[j]))return -EUCLEAN;
    return 0;''')
    s=replace1(s,'struct typed_work {','''#define RMASK 512u
extern int rntfs_range_expected(const void *,u64,u16,u64,u16,u64,const u64 *,size_t,const u8 *,const u8 *,u8 *,u8 *);
static unsigned int rside(const u8 *mask,size_t i){return (mask[i/8]>>(i%8))&1;}
static u64 rphys(const u8 *mask,size_t i){return swap_ranges[rside(mask,i)]+i*B;}
struct typed_work {
    u8 prior[RMASK],next[RMASK];''')
    s=replace1(s,'u64 epoch,u32 payload)\n{','u64 epoch,u32 payload,const u8 *old,const u8 *new)\n{')
    s=replace1(s,'put_unaligned_le16(SWAP_TARGET_SEQ,d+176);','memcpy(d+256,old,RMASK);memcpy(d+768,new,RMASK);\n    put_unaligned_le16(SWAP_TARGET_SEQ,d+176);')
    s=replace1(s,'swap_ranges[epoch%2],d+120);put_unaligned_le64(swap_ranges[1-epoch%2]','swap_ranges[0],d+120);put_unaligned_le64(swap_ranges[1]')
    s=between(s,'    int rc=rntfs_typed_expected','    return rntfs_typed_guard','''    int rc=rntfs_range_expected(mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
           epoch,swap_group_at,SWAP_GROUPS,swap_initial_groups,w->prior,w->expected_old,w->decoded);
    if(rc)return rc;
    rc=rntfs_range_expected(mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
           epoch+1,swap_group_at,SWAP_GROUPS,swap_initial_groups,w->next,w->expected_new,w->decoded);
    if(rc)return rc;
''')
    s=replace1(s,'desc_header(w->a,g,s->attempt,s->old_epoch,payload);','''memcpy(w->prior,w->desc+256,RMASK);memcpy(w->next,w->desc+768,RMASK);
    if(!memcmp(w->prior,w->next,RMASK))return -EUCLEAN;
    desc_header(w->a,g,s->attempt,s->old_epoch,payload,w->prior,w->next);''')
    # The independent cold ownership census checks the immutable baseline
    # overlay: every outsider/bitmap/control owner still comes from current disk.
    # Above we derive *every* byte of OLD/NEW and the complement from that
    # same anchored baseline via two native decodes and compare whole groups.
    # Thus transferable union is unchanged; no third owner can alias either side.
    s=replace1(s,'u64 ranges[3]={swap_ranges[epoch%2],swap_ranges[1-epoch%2],SWAP_CTL};','u64 ranges[3]={swap_ranges[0],swap_ranges[1],SWAP_CTL};')
    s=replace1(s,'swap_group_at,SWAP_GROUPS,homes,SWAP_DIRTY_GROUP','swap_group_at,SWAP_GROUPS,swap_initial_groups,SWAP_DIRTY_GROUP')
    s=replace1(s,'for(i=0;i<SWAP_BYTES;i+=B){\n        rc=rntfs_read_disk(sb,swap_ranges[(epoch+1)%2]+i,w->a,B);','''for(i=0;i<SWAP_BYTES/B;i++){
        if(rside(w->prior,i)==rside(w->next,i))continue;
        rc=rntfs_read_disk(sb,rphys(w->next,i),w->a,B);''')
    s=replace1(s,'mnt->typed_epoch=current_epoch(&s);','mnt->typed_epoch=current_epoch(&s);memcpy(mnt->range_side,s.state==CLEAN_NEW?w->next:w->prior,RMASK);')
    # Remove dead legacy synchronous whole-file function from this fixture.
    s=between(s,'static __maybe_unused ssize_t swap_write(','/* SPDX-License-Identifier: GPL-2.0-only','')
    s=replace1(s,'return rc==1&&phys==swap_ranges[epoch%2]&&span==SWAP_BYTES?0:-EUCLEAN;',
                'return rc==1&&phys==rphys(mnt->range_side,0)&&span>=B&&span<=SWAP_BYTES?0:-EUCLEAN;')
    s=replace1(s,'struct inode *inode,const u8 *input)','struct inode *inode,const struct rntfs_buffered_batch *batch)')
    s=replace1(s,'phys=0,span=0,plan[2]={},at','phys=0,span=0,at')
    s=between(s,'    rc=expected(mnt,w,epoch);','    rc=rntfs_cache_file_checked_record','''    if(memcmp(mnt->range_side,selected.state==CLEAN_NEW?w->next:w->prior,RMASK)){rc=-EUCLEAN;goto out;}
    memcpy(w->prior,mnt->range_side,RMASK);memcpy(w->next,w->prior,RMASK);
    for(i=0;i<batch->count;i++){
        size_t v=folio_pos(batch->folios[i])/B;
        w->next[v/8]^=1u<<(v%8);
    }
    rc=expected(mnt,w,epoch);if(rc)goto out;
    rc=home_check(sb,w,w->expected_old,w->expected_old,false);if(rc)goto out;
''')
    s=between(s,'    rc=rntfs_map_direct_span(mnt->parser,future','    rc=audit(sb,w,epoch+1','''    {
        unsigned int proof_runs=0;
        for(i=0;i<SWAP_BYTES/B;){
            size_t end=i+1;unsigned int side=rside(w->next,i);u8 all=side?0xff:0;
            while(end<SWAP_BYTES/B&&(end&7)&&rside(w->next,end)==side)end++;
            if(!(end&7))while(end<SWAP_BYTES/B&&w->next[end>>3]==all)end+=8;
            while(end<SWAP_BYTES/B&&rside(w->next,end)==side)end++;
            rc=rntfs_map_direct_span(mnt->parser,future,i*B,B,&phys,&span);
            if(rc!=1||phys!=rphys(w->next,i)||span!=(end-i)*B||++proof_runs>32){rc=-EUCLEAN;goto out;}
            i=end;
        }
        pr_debug("RANGE_PROOF segments=%u pages=%u\\n",proof_runs,(unsigned int)(SWAP_BYTES/B));
    }
''')
    s=replace1(s,'typed_crc(input,SWAP_BYTES))','typed_crc(batch->data,batch->count*B),w->prior,w->next)')
    s=replace1(s,'memcpy(NEW(w),w->raw_plan,2*B)','memcpy(NEW(w),w->expected_new,2*B)')
    s=replace1(s,'for(i=0;i<SWAP_BYTES;i+=B){rc=rntfs_write_disk_raw(sb,phys+i,input+i,B);if(rc)goto out;}','''for(i=0;i<batch->count;i++){
        size_t v=folio_pos(batch->folios[i])/B;
        rc=rntfs_write_disk_raw(sb,rphys(w->next,v),batch->data+i*B,B);if(rc)goto out;
    }
    pr_info("RANGE_DATA pages=%zu bytes=%zu\\n",batch->count,batch->count*(size_t)B);''')
    s=replace1(s,'memcpy(data->parser,future,mapsz);','memcpy(data->parser,future,mapsz);memcpy(mnt->range_side,w->next,RMASK);')
    s=replace1(s,'u8 *snapshot=NULL;const u8 *input=b->data;','')
    s=between(s,'    if(b->count!=RNTFS_ARENA_WB_PAGES){','    if(!rc){\n        mnt->buffered_epochs','    rc=typed_publish_locked(inode,b);\n')
    s=replace1(s,'kvfree(snapshot);rntfs_buffered_release_batch','rntfs_buffered_release_batch')
    s=replace1(s,'rc=typed_drain_locked(mnt,"worker");', """/* Harness-only quiescent cut. Holding write_lock makes later HOME
         * impossible even if host serial collection is delayed. */
        if((ownership_cut==6&&mnt->typed_epoch==1)||(ownership_cut==14&&mnt->typed_epoch==2)){
            mutex_unlock(&mnt->write_lock);return;
        }
        rc=typed_drain_locked(mnt,"worker");""")
    s=replace1(s,"if(!i)swap_pause(hooks?5:7);","if(!i){if(hooks&&s->old_epoch==1)swap_pause(22);swap_pause(hooks?5:7);}")
    p.write_text(s)
def guest_src(t):
    s=(HERE.parent/'ownership-buffered'/'guest_buffered_init.c').read_text()
    s=replace1(s,'#define N (16U<<20)',r"""#include <stdarg.h>
/* Put guest proofs and kernel status on a single record-framed console.
 * A raw ttyS0 printf can be split inside a token by asynchronous printk. */
static void guest_log(const char *fmt,...){
    char text[512];va_list ap;va_start(ap,fmt);int n=vsnprintf(text,sizeof(text),fmt,ap);va_end(ap);
    if(n<=0||n>=(int)sizeof(text))_exit(125);
    /* Terminal cut is also sent directly, once the ACK and refault proofs
     * have been generated. No delayed worker may run at cuts 6 or 14. */
    if(strstr(text,"OWNERSHIP_CUT=")) (void)write(STDOUT_FILENO,text,n);
    int fd=open("/dev/kmsg",O_WRONLY|O_CLOEXEC);
    if(fd<0){(void)write(STDOUT_FILENO,text,n);return;}
    char *start=text,*end;
    while((end=strchr(start,'\n'))){*end=0;if(*start)dprintf(fd,"<5>%s\n",start);start=end+1;}
    if(*start)dprintf(fd,"<5>%s\n",start);
    close(fd);
}
#define printf guest_log
#define N (16U<<20)""")
    s=replace1(s,'unsigned long long before=written();',r"""if(mode==7){
        unsigned long long init=written();
        for(unsigned v=1;v<34;v+=2)ck(pwrite(w,buf,B,v*B)==B,"capacity batch accepted in cache");
        ck(fsync(w)<0,"fragmented mapping must not get a durable ACK");
        ck(init==written(),"over-capacity plan must issue zero sector writes");
        ck(fsync(w)<0,"terminal writeback error is latched");
        printf("RANGE_CAPACITY_REFUSAL=PASS\n");
        close(w);close(r);free(buf);ck(!umount("/mnt"),"failed umount detached");stop(1);
    }
    unsigned long long before=written();""")
    # Leave existing capture, cold mount, read/refault, worker and
    # EIO assertions unchanged. Both epochs now have discontiguous 8KiB.
    s=replace1(s,'ck(pwrite(w,expected[1],N,0)==N,"full buffered acceptance");',
       '''for(int j=0;j<2;j++){unsigned m=j?3000:17;ck(pwrite(w,expected[1]+m*B,B,m*B)==B,"first two separated pages");}''')
    s=replace1(s,'ck(pwrite(w,expected[2],B,0)==B,"partial first page");','ck(pwrite(w,expected[2]+17*B,B,17*B)==B,"repeated page");')
    s=replace1(s,'ck(pwrite(w,expected[2]+N-B,B,N-B)==B,"partial last page");','ck(pwrite(w,expected[2]+2999*B,B,2999*B)==B,"prior discontiguous neighbor");')
    # Mark when second worker first HOME is durable only in volatile cache.
    s=replace1(s,'if(cut==14){','if(cut==22){sleep(40);ck(0,"second worker did not pause");}\n    if(cut==14){')
    s=replace1(s,'sleep(32);','sleep(32);')
    p=t/'init.c';p.write_text(s);return p
PAGES=([17,3000],[17,2999])
def payload():
    seed=random.Random(3102).randbytes(N);v=[seed]
    for e,indices in enumerate(PAGES):
        a=bytearray(v[-1])
        for i in indices:a[i*B:i*B+B]=random.Random(1118+103*e+i).randbytes(B)
        v.append(bytes(a))
    return v,random.Random(91).randbytes(N)
def gold(f,seed,values,reserve,epoch):
    # Independent Python runlist/USA encoder + explicitly tracked contents
    # of each *physical* twin. Nothing outside touched shadow pages changes.
    groups=list(f['groups'][0]);mask=bytearray(K);sides=[bytearray(values[0]),bytearray(reserve)]
    # MFT fixture is not assumed to be contiguous physically.
    slots=[(j,k) for j,g in enumerate(groups) for k in range(0,B,1024)]
    slots=[next((j,k) for j,k in slots if nt.get(groups[j],k+44,'I')==n and groups[j][k:k+4]==b'FILE') for n in f['ids'][:2]]
    for e in range(1,epoch+1):
        for i in PAGES[e-1]:
            mask[i]^=1;sides[mask[i]][i*B:i*B+B]=values[e][i*B:i*B+B]
        prior=[groups[j][k:k+1024] for j,k in slots]
        post,runs=pairs.shape(prior,mask,[p//B for p in f['ranges'][:2]])
        z=[bytearray(g) for g in groups]
        for (j,k),p in zip(slots,post):z[j][k:k+1024]=p
        groups=list(map(bytes,z))
    r=b''.join(sides[1-mask[i]][i*B:i*B+B] for i in range(K))
    return groups,sides,r
def active_certificate(raw,f,epoch,v,reserve,compact=False):
    old,_,_=gold(f,None,v,reserve,epoch-1);new,_,_=gold(f,None,v,reserve,epoch)
    marks=bytearray(512);prev=bytes(marks)
    for indices in PAGES[:epoch]:
        prev=bytes(marks)
        for i in indices:marks[i//8]^=1<<(i%8)
    payload=b''.join(v[epoch][i*B:i*B+B] for i in sorted(PAGES[epoch-1]))
    gs=3*(epoch-1)+1;h=bytearray(B);h[:8]=b'RNRCDS01' if compact else b'RNRGDS01';h[8:40]=f['cookie']
    struct.pack_into('<IIQQQII',h,40,1,3,gs,epoch,epoch-1,typed.crc(payload),len(f['plans']))
    struct.pack_into('<12Q',h,80,*f['ids'],N,typed.CTL,*f['ranges'][:2],f['plans'][0],
                     f['plans'][1] if len(f['plans'])>1 else 0,f['guard'],f['mirror'],f['cp'])
    struct.pack_into('<3H',h,176,*f['seq']);h[256:768]=prev;h[768:1280]=marks
    desc=bytes(h)+b''.join(old).ljust(2*B,b'\0')+b''.join(new).ljust(2*B,b'\0')+f['clean'][0]+f['dirty'][0]+f['clean'][1]+f['dirty'][1]
    ctl=f['ranges'][2];off=ctl+(4+(epoch%2)*typed.DP)*B
    if compact:
        desc=desc[:B]
        nt.ck(raw[off+B:off+typed.DP*B]==bytes((typed.DP-1)*B),'unused descriptor pages must remain untouched')
    nt.ck(raw[off:off+len(desc)]==desc,'typed descriptor bytes, native groups, exact masks and payload CRC')
    for seq,state in [(gs,typed.GUARD),(gs+1,typed.ACTIVE)]:
        off=ctl+2*B*(seq%2);z=marker(f['cookie'],state,seq,epoch,epoch-1,typed.crc(desc),b'RNRC4K01' if compact else b'RNRG4K01')
        nt.ck(raw[off:off+2*B]==z*2,'duplicate exact GUARD/ACTIVE selector')
    for off,z in zip([f['guard'],f['mirror']],f['dirty']):nt.ck(raw[off:off+B]==z,'selected native dirty flags')
def exact(img,seed,f,v,reserve,epoch,bitmap):
    raw=img.read_bytes()
    groups,phys,prior=gold(f,seed,v,reserve,epoch)
    nt.ck(all(raw[p:p+B]==z for p,z in zip(f['plans'],groups)),'independently encoded native paired groups')
    nt.ck(all(raw[p:p+N]==z for p,z in zip(f['ranges'],phys)),'all touched and untouched physical pages')
    for p,z in zip((f['guard'],f['mirror']),f['clean']):nt.ck(raw[p:p+B]==z,'native clean guard')
    intervals=sorted([(p,p+B) for p in f['plans']]+[(p,p+N) for p in f['ranges'][:2]]+[(f['ranges'][2],f['ranges'][2]+typed.CTL)])
    off=0
    for p,q in intervals:nt.ck(raw[off:p]==seed[off:p],'unrelated image bytes');off=q
    nt.ck(raw[off:]==seed[off:],'unrelated tail')
    for name,value in [('stream.bin',v[epoch]),('lab-reserved.bin',prior),('$Bitmap',bitmap)]:
        nt.ck(nt.cli('ntfscat',str(img),'/'+name)==value,'ntfs-3g '+name)
    return prior
def main(builder=instrument,generator=generate,certificate=active_certificate):
    kernel=Path(os.environ['RK_SWAP_MODULES']).resolve()
    v,reserve=payload()
    layout=sys.argv[1:];nt.ck(layout in ([],['shared'],['split'],['smoke']),'layout or smoke')
    with tempfile.TemporaryDirectory(prefix='rntfs-range-gate-') as name:
        tmp=Path(name);exe=tmp/'pid1';native=tmp/'native'
        sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',guest_src(tmp),'-o',exe],check=True)
        sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',HERE.parent/'ownership-swap'/'guest_native_init.c','-o',native],check=True)
        for split in ((False,True) if not layout else (layout[0]=='split',)):
            t=tmp/('split' if split else 'shared');t.mkdir()
            f=generator(t,split,v,reserve);image=f['image'];seed=image.read_bytes()
            bitmap=nt.cli('ntfscat',str(image),'/$Bitmap')
            src=t/'src';builder(src,f);ko=base.build(src,kernel)
            for cut in ([14] if layout==['smoke'] else [6,14,22,0]):
                img=t/f'cut-{cut}.img';shutil.copyfile(image,img)
                rd=base.mkinit(t,v,ko,exe.read_bytes(),0,cut,0)
                log=base.runvm(kernel,img,rd,cut);rd.unlink()
                first=['TYPED_GUEST_VOLATILE_ACCEPT=1','RANGE_DATA pages=2 bytes=8192','TYPED_WB epoch=1 pages=2 members=2','TYPED_GUEST_ACK=1','TYPED_GUEST_REFAULT=1']
                second=['TYPED_DRAIN actor=reuse epoch=1','RANGE_DATA pages=2 bytes=8192','TYPED_WB epoch=2 pages=2 members=2','TYPED_GUEST_ACK=2']
                # User serial printf and deferred kernel printk can interleave out
                # of chronological order. Each stream has its own program order.
                # Guest fsync return/ACK + frozen on-disk selector/HOME is the
                # durability witness (never infer it from print scheduling).
                marks=first+([] if cut==6 else second)
                buf.check_log(log,[x for x in marks if 'TYPED_GUEST_' not in x])
                buf.check_log(log,[x for x in marks if 'TYPED_GUEST_' in x])
                e=1 if cut==6 else 2
                if cut:
                    raw=img.read_bytes();old,_,_=gold(f,seed,v,reserve,e-1);new,sides,_=gold(f,seed,v,reserve,e)
                    certificate(raw,f,e,v,reserve)
                    expect=[new[0],*old[1:]] if cut==22 else old
                    nt.ck(all(raw[p:p+B]==z for p,z in zip(f['plans'],expect)),'ACK/worker HOME pre-fence state')
                    nt.ck(all(raw[p:p+N]==z for p,z in zip(f['ranges'],sides)),'untouched committed range and raw twin pages before cold replay')
                    rec=base.mkinit(t,v,ko,exe.read_bytes(),1,0,e);reclog=base.runvm(kernel,img,rec);rec.unlink()
                    buf.check_log(reclog,['TYPED_REPLAY epoch='+str(e),'TYPED_SHUTDOWN epoch='+str(e)])
                prior=exact(img,seed,f,v,reserve,e,bitmap)
                nr=typed.native_init(t,kernel,native.read_bytes(),[v[e],prior]);base.runvm(kernel,img,nr,readonly=True);nr.unlink();img.unlink()
                print('RANGE_BUFFERED_PASS',('split' if split else 'shared'),'cut',cut,'epochs',e,'per_epoch_data_bytes',2*B,flush=True)
if __name__=='__main__':main()
