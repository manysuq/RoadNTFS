#!/usr/bin/env python3
"""The SAME module and same kernel-generated durable S image: strict writer,
cold clean RO demand readers and full native checks. No external drive accepted."""
import os,subprocess as sp
from pathlib import Path
import leaf_warm_gate as lg
import leaf_warm_normal as normal
rg=lg.rg;Q=lg.HERE;R=lg.R
old=lg.instrument
def instrument(dst,f):
    old(dst,f);p=dst/'guest_swap_kernel.h';s=p.read_text()
    s=R(s,'static int swap_mount(struct super_block *sb)',(Q/'leaf_clean_ro.h').read_text()+'\nstatic int swap_mount(struct super_block *sb)')
    s=R(s,'if(sb_rdonly(sb)||bdev_read_only(sb->s_bdev)||!mnt->experimental_overwrite||','''if((leaf_demand_ro?(!sb_rdonly(sb)||!bdev_read_only(sb->s_bdev)||mnt->experimental_overwrite):
           (sb_rdonly(sb)||bdev_read_only(sb->s_bdev)||!mnt->experimental_overwrite))||''')
    s=R(s,'    rc=fence(sb);if(!rc)rc=ss_verify_open(sb,w);','''    if(leaf_demand_ro)rc=lx_ro_open(sb,w);
    else{rc=fence(sb);if(!rc)rc=ss_verify_open(sb,w);}''');p.write_text(s)
    p=dst/'vfs.c';s=R(p.read_text(),'__le32 *sp_crc,*ls_base;','bool lx_clean_ro;atomic64_t lx_verified;__le32 *sp_crc,*ls_base;')
    s=R(s,'    rc=typed_buffered_setup(sb);if(rc)goto fail;','    if(!mount->lx_clean_ro){rc=typed_buffered_setup(sb);if(rc)goto fail;}')
    s=R(s,'static ssize_t rntfs_read_iter(struct kiocb *iocb, struct iov_iter *to)\n{','#include "leaf_same_read.h"\nstatic ssize_t rntfs_read_iter(struct kiocb *iocb, struct iov_iter *to)\n{\n    if(((struct rntfs_sb*)file_inode(iocb->ki_filp)->i_sb->s_fs_info)->lx_clean_ro && file_inode(iocb->ki_filp)->i_ino==SWAP_TARGET)return lf_read(iocb,to);')
    needle='if (mount){kvfree(mount->ls_base);kvfree(mount->sp_crc);}'
    assert s.count(needle)==2;s=s.replace(needle,'if (mount){if(mount->lx_clean_ro)pr_info("LEAF_SAME_IMAGE_END verified=%lld\\n",atomic64_read(&mount->lx_verified));kvfree(mount->ls_base);kvfree(mount->sp_crc);}')
    # Existing fixture explicitly refuses splice/mmap, so the target cannot
    # bypass read_iter through those paths. No generic readahead/VFS export.
    assert 'return -EOPNOTSUPP;\n\treturn filemap_splice_read' in s and 'return -EOPNOTSUPP;\n\treturn generic_file_readonly_mmap_prepare' in s
    p.write_text(s)
    reader=(Q/'leaf_reader.h').read_text();reader=reader[reader.index('static ssize_t lf_read('):]
    reader=reader.replace('m->lf_table','m->sp_crc').replace('m->lf_checked','m->lx_verified').replace('LF_TARGET_SEQ','SWAP_TARGET_SEQ').replace('LF_N','4096u').replace('LF_B','4096u').replace('lf_crc(','typed_crc(')
    (dst/'leaf_same_read.h').write_text(reader)
def same_image(t,k,img,ko,target):
    entry=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('rust_ntfs.ko',0o100400,ko,0,0),('target',0o100400,target,0,0)]
    asis=img.read_bytes()
    for entire in (False,True):
        code=(rg.HERE/'range_bench_init.c').read_text();code=code[:code.index('int main(void)')]
        code+=r'''
int main(void){
 if(getpid()!=1)return 125;setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 module("/rust_ntfs.ko","leaf_demand_ro=1");struct io pre=used();uint64_t t=ns();
 ck(!mount("/dev/vda","/mnt","rustntfs",MS_RDONLY|MS_NOSUID|MS_NODEV,NULL),"strict->demand read-only mount");
 int f=open("/mnt/stream.bin",O_RDONLY),g=open("/target",O_RDONLY);ck(f>=0&&g>=0,"native target");
 struct io m=used();uint64_t o=ns();unsigned char a[65536],b[65536];
 ck(pread(f,a,6000,4090)==6000&&pread(g,b,6000,4090)==6000&&!memcmp(a,b,6000),"3 pages");
 ck(pread(f,a,32,(16u<<20)-6)==6&&pread(g,b,32,(16u<<20)-6)==6&&!memcmp(a,b,6),"last page");
 ck(pread(f,a,1,16u<<20)==0,"eof");
 if(ENTIRE)for(int j=0;j<256;j++){ck(read(f,a,65536)==65536&&read(g,b,65536)==65536&&!memcmp(a,b,65536),"native full result");}
 close(f);close(g);ck(!umount("/mnt"),"clean RO unmount");struct io z=used();
 printf("LEAF_SAME_IO mount_rd=%llu actual_request_rd=%llu writes=%llu cold_ns=%llu\n",m.rd-pre.rd,z.rd-m.rd,z.wr-pre.wr,(unsigned long long)(o-t));stop(1);return 0;
}
'''.replace('ENTIRE',str(int(entire)))
        c=t/'indexed.c';b=t/'indexed';c.write_text(code)
        sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function','-Wno-misleading-indentation',c,'-o',b],check=True)
        rd=t/'ro.cpio';rd.write_bytes(rg.base.newc(entry+[('init',0o100755,b.read_bytes(),0,0)]));log=rg.base.runvm(k,img,rd,readonly=True)
        assert 'LEAF_SAME_IMAGE_RO epoch=70 ' in log and f'LEAF_SAME_IMAGE_END verified={4100 if entire else 4}\r' in log
        assert 'writes=0 cold_ns=' in log and img.read_bytes()==asis
    print('LEAF_WRITER_THEN_DEMAND_PASS: same module, same on-disk clean S image, independent clean authority, exact demand and full readers; no writes')
if __name__=='__main__':lg.instrument=instrument;normal.main(after_clean=same_image)
