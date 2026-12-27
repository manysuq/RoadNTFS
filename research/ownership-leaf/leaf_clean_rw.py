#!/usr/bin/env python3
"""Normal CLEAN-only verified-cache writer. Separate policy: no DATA corruption
promise before an untouched page is read. No fallback after an error."""
from pathlib import Path
import tempfile,subprocess as sp,os,re
import leaf_shared as ro
lg=ro.lg;normal=ro.normal;rg=ro.rg;Q=ro.Q;R=ro.R
def instrument(dst,f):
    ro.instrument(dst,f);p=dst/'guest_swap_kernel.h';s=p.read_text()
    s=R(s,'static bool leaf_demand_ro;','static bool leaf_demand_rw;\nmodule_param(leaf_demand_rw,bool,0400);\nstatic bool leaf_demand_ro;')
    s=R(s,'if(!leaf_demand_ro||!sb_rdonly(sb)||!bdev_read_only(sb->s_bdev)||m->experimental_overwrite){rc=-EROFS;goto out;}', '''if(leaf_demand_ro==leaf_demand_rw ||
        (leaf_demand_ro && (!sb_rdonly(sb)||!bdev_read_only(sb->s_bdev)||m->experimental_overwrite)) ||
        (leaf_demand_rw && (sb_rdonly(sb)||bdev_read_only(sb->s_bdev)||!m->experimental_overwrite))){rc=-EROFS;goto out;}''')
    s=R(s,' cur=0;\n for(j=0;j<LX_LEAVES;j++){',''' if(leaf_demand_rw){
   if(m->ls_base){rc=-EUCLEAN;goto out;}
   m->ls_base=kvcalloc(LX_LEAVES*LX_PER,sizeof(*m->ls_base),GFP_NOFS);
   if(!m->ls_base){rc=-ENOMEM;goto out;}
 }cur=0;
 for(j=0;j<LX_LEAVES;j++){''')
    s=R(s,'   while(cur<d->lx_count','   if(leaf_demand_rw)memcpy(m->ls_base+j*LX_PER,b,B);\n   while(cur<d->lx_count')
    s=R(s,' atomic64_set(&m->lx_verified,0);m->lx_clean_ro=true;rc=0;', ''' atomic64_set(&m->lx_verified,0);
 if(leaf_demand_rw){
   m->ls_bank=d->lx_bank;memcpy(m->ls_root,d->lx_root,sizeof(m->ls_root));
   m->typed_epoch=d->gen;m->ss_tag=tag;m->ss_serial=h->serial;m->ss_base=h->gen;
   memcpy(m->range_side,d->next,RMASK);m->lx_clean_rw=true;atomic64_set(&m->lx_rechecked,0);
   pr_info("LEAF_SAME_CLEAN_RW epoch=%llu cursor=%llu index_pages=4 initial_data_pages=0\\n",d->gen,c->serial);
   rc=0;goto out;
 }
 m->lx_clean_ro=true;rc=0;''')
    s=R(s,'    if(leaf_demand_ro)rc=lx_ro_open(sb,w);','    if(leaf_demand_ro)rc=lx_ro_open(sb,w);\n    else if(leaf_demand_rw){rc=fence(sb);if(!rc)rc=lx_ro_open(sb,w);}')
    s=R(s,'    rc=ss_open(sb,w);if(rc)goto out;','''    if(mnt->lx_clean_rw)for(i=0;i<batch->count;i++){
        size_t v=folio_pos(batch->folios[i])/B;
        if(v>=SWAP_BYTES/B || (i&&folio_pos(batch->folios[i-1])>=folio_pos(batch->folios[i]))){rc=-EUCLEAN;goto out;}
        rc=rntfs_read_disk(sb,rphys(w->prior,v),w->a,B);if(rc)goto out;
        if(typed_crc(w->a,B)!=le32_to_cpu(mnt->sp_crc[v])){rc=-EUCLEAN;goto out;}
        atomic64_inc(&mnt->lx_rechecked);
    }
    rc=ss_open(sb,w);if(rc)goto out;''')
    p.write_text(s);p=dst/'vfs.c';s=R(p.read_text(),'bool lx_clean_ro;atomic64_t lx_verified;','bool lx_clean_ro,lx_clean_rw;atomic64_t lx_verified,lx_rechecked;')
    i=s.index('static int rntfs_buffered_fill_locked(');j=s.index('static int rntfs_buffered_read_folio(',i);a=s[:i];z=s[j:];s=s[i:j]
    s=R(s,'        if (rc!=n) {if(rc>=0)rc=-EIO;goto out;}','''        if (rc!=n) {if(rc>=0)rc=-EIO;goto out;}
        /* Same kernel-owned scratch is verified before it populates the
         * folio. write_lock protects logical map and sparse checksum table. */
        if(mnt->lx_clean_rw && inode->i_ino==SWAP_TARGET){
           size_t v=(u64)pos/B;
           if(!mnt->sp_crc||inode->i_generation!=SWAP_TARGET_SEQ||size!=SWAP_BYTES||
              n!=B||(pos&(B-1))||v>=SWAP_BYTES/B||
              typed_crc(mnt->redo_scratch,B)!=le32_to_cpu(mnt->sp_crc[v])){rc=-EUCLEAN;goto out;}
           atomic64_inc(&mnt->lx_verified);
        }''');s=a+s+z
    # Only partial existing pages consult the fetch-on-short-copy path.
    # A full overwrite can avoid that fill; its predecessor is still checked
    # under write_lock before DATA/H/D publication above.
    a='if(mount->lx_clean_ro)pr_info(';assert s.count(a)==2
    s=s.replace(a,'if(mount->lx_clean_rw)pr_info("LEAF_CLEAN_RW_END fills=%lld replaced=%lld\\n",atomic64_read(&mount->lx_verified),atomic64_read(&mount->lx_rechecked));'+a)
    p.write_text(s)
def reopen_strict(t,k,img,ko,target):
    # Independent fresh strict/default writer mount performs zero user writes.
    src=(rg.HERE/'range_bench_init.c').read_text();src=src[:src.index('int main(void)')]
    src+=r'''
int main(void){setbuf(stdout,NULL);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 module("/rust_ntfs.ko","");struct io pre=used();ck(!mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV,"experimental_overwrite"),"strict fresh");
 int f=open("/mnt/stream.bin",O_RDONLY),g=open("/expected",O_RDONLY);ck(f>=0&&g>=0,"files");char a[65536],b[65536];
 for(int i=0;i<256;i++)ck(read(f,a,sizeof(a))==sizeof(a)&&read(g,b,sizeof(b))==sizeof(b)&&!memcmp(a,b,sizeof(a)),"all bytes");
 close(f);close(g);ck(!umount("/mnt"),"unmount");ck(used().wr==pre.wr,"no writes");stop(1);return 0;}
'''
    c=t/'strict-follow.c';b=t/'strict-follow';c.write_text(src);sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',c,'-o',b],check=True)
    rd=t/'strict-follow.cpio';rd.write_bytes(rg.base.newc([('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,b.read_bytes(),0,0),('expected',0o100400,target,0,0),('rust_ntfs.ko',0o100400,ko,0,0)]))
    raw=img.read_bytes();log=rg.base.runvm(k,img,rd);assert 'LEAF_STRICT_COLD epoch=70 index_pages=4 data_pages=4096 patches=10' in log and img.read_bytes()==raw
    print('LEAF_CLEAN_RW_PASS: verified buffered reads + verified overwrite predecessors; strict cold read subsequently validates all 4096; stock ntfs3 checks both full files',flush=True)
def main():
    body=R(normal.BODY,'typed_delay_ms=60000','typed_delay_ms=60000 leaf_demand_rw=1')
    body=R(body,'   ck(pread(f,got,n,0)==(ssize_t)n&&!memcmp(expected,got,n),"cold full file");',r'''   struct io opened=used();ck(!posix_fadvise(f,0,0,POSIX_FADV_RANDOM),"no speculative executable IO");
   ck(pread(f,got,23,4092)==23&&!memcmp(expected+4092,got,23),"cold crossing");
   if(m==2)ck(pread(f,got,n,0)==(ssize_t)n&&!memcmp(expected,got,n),"all logical data");
   printf("LEAF_CLEAN_RW_IO m=%d mount_rd=%llu actual_rd=%llu\n",m,opened.rd-old.rd,used().rd-opened.rd);''')
    body=R(body,'        ck(pwrite(f,q,B,(off_t)pg*B)==B,"captured range");}',r'''        if(e==0 && j==0){unsigned char old[B];ck(pread(f,old,B,0)==B,"predecessor");ck(pwrite(f,q,31,0)==31,"partial write");
          ck(pread(f,got,B,0)==B&&!memcmp(got,q,31)&&!memcmp(got+31,old+31,B-31),"pre-ACK dirty prefix and untouched suffix");
          ck(pwrite(f,q+31,B-31,31)==B-31,"remaining page");}
        else ck(pwrite(f,q,B,(off_t)pg*B)==B,"captured range");}''')
    def audit(log):
        assert [(int(a),int(b)) for a,b in re.findall(r'LEAF_SAME_CLEAN_RW epoch=(\d+) cursor=(\d+)',log)]==[(0,0),(32,1),(70,3)]
        vals=[(int(a),int(b)) for a,b in re.findall(r'LEAF_CLEAN_RW_END fills=(\d+) replaced=(\d+)',log)]
        assert len(vals)==3 and [b for a,b in vals]==[64,76,0] and vals[0][0]>=2 and vals[-1][0]==4096,vals
        io=[(int(m),int(a),int(b)) for m,a,b in re.findall(r'LEAF_CLEAN_RW_IO m=(\d+) mount_rd=(\d+) actual_rd=(\d+)',log)]
        assert len(io)==3 and all(a<2048 for m,a,b in io) and io[0][2]<=32 and io[2][2]>=32768,io
        print('LEAF_RW_NORMAL_COUNTS',vals,io,flush=True)
    lg.instrument=instrument;normal.main(after_clean=reopen_strict,guest_body=body,audit_mounts=audit)
if __name__=='__main__':main()
