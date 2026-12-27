/* SPDX-License-Identifier: GPL-2.0-only
 * Guest-only research enrollment. One privileged, read-only initramfs seed per
 * module lifetime. A profile cannot enroll a disk at mount or modify a device.
 * External trust boundary unchanged vs embedding the same seed at build time:
 * this is a laboratory package, not an arbitrary-media trust/discovery scheme.
 */
#include <linux/crc32.h>
#include <linux/file.h>
#include <linux/fcntl.h>
#define SWAP_VOLUME (128ULL<<20)
#define SWAP_BYTES (16ULL<<20)
#define EN_B 4096U
#define EN_H 256U
#define EN_LEN (EN_H+512U+4096U+8192U+8192U+4U)
static struct {
    u64 ctl,cm,dm,mm,id[3],seq[3],ranges[2],groups_at[2];
    u32 count;
    u8 cookie[32],boot[512],control_group[4096],groups[8192],guards[8192];
} en __ro_after_init;
#define SWAP_CTL (en.ctl)
#define SWAP_CONTROL_GROUP (en.cm)
#define SWAP_DIRTY_GROUP (en.dm)
#define SWAP_MIRROR_GROUP (en.mm)
#define SWAP_TARGET (en.id[0])
#define SWAP_RESERVED (en.id[1])
#define SWAP_CONTROL (en.id[2])
#define SWAP_TARGET_SEQ (en.seq[0])
#define SWAP_RESERVED_SEQ (en.seq[1])
#define SWAP_CONTROL_SEQ (en.seq[2])
#define SWAP_GROUPS (en.count)
#define swap_ranges (en.ranges)
#define swap_group_at (en.groups_at)
#define swap_cookie (en.cookie)
#define swap_boot (en.boot)
#define swap_control_group (en.control_group)
#define swap_initial_groups (en.groups)
#define swap_guard_clean (en.guards)
static int __init en_load(void)
{
    struct file *fp;loff_t pos=0;ssize_t n;size_t done=0;u8 *p;
    struct {u64 off,len;} ranges[8];unsigned int i,j,nr=0;
    int rc=-EINVAL;
    fp=filp_open("/roadntfs-test-seed",O_RDONLY|O_NOFOLLOW,0);
    if(IS_ERR(fp))return PTR_ERR(fp);
    if(!S_ISREG(file_inode(fp)->i_mode)||i_size_read(file_inode(fp))!=EN_LEN)goto close;
    p=kvzalloc(EN_LEN,GFP_KERNEL);if(!p){rc=-ENOMEM;goto close;}
    while(done<EN_LEN){n=kernel_read(fp,p+done,EN_LEN-done,&pos);if(n<=0){rc=n?n:-EIO;goto out;}done+=n;}
    if(memcmp(p,"RNFGEN01",8)||get_unaligned_le32(p+8)!=1||get_unaligned_le32(p+12)!=EN_LEN||
       get_unaligned_le64(p+16)!=SWAP_VOLUME||get_unaligned_le64(p+24)!=SWAP_BYTES||
       get_unaligned_le32(p+EN_LEN-4)!=(crc32_le(~0U,p,EN_LEN-4)^~0U))goto out;
    en.count=get_unaligned_le32(p+32);
    if(en.count<1||en.count>2||memchr_inv(p+36,0,4)||get_unaligned_le64(p+184)!=64ULL*EN_B||get_unaligned_le64(p+192)!=22ULL*EN_B||memchr_inv(p+200,0,EN_H-200))goto out;
    en.ctl=get_unaligned_le64(p+40);en.cm=get_unaligned_le64(p+48);
    en.dm=get_unaligned_le64(p+56);en.mm=get_unaligned_le64(p+64);
    for(i=0;i<3;i++){
        en.id[i]=get_unaligned_le64(p+72+8*i);en.seq[i]=get_unaligned_le64(p+96+8*i);
        if(en.id[i]<16||en.id[i]>0xffffffffULL||!en.seq[i]||en.seq[i]>0xffff)goto out;
        for(j=0;j<i;j++)if(en.id[i]==en.id[j])goto out;
    }
    for(i=0;i<2;i++){en.ranges[i]=get_unaligned_le64(p+120+8*i);en.groups_at[i]=get_unaligned_le64(p+136+8*i);}
    if((en.count==1&&en.groups_at[1])||(en.count==2&&en.groups_at[0]>=en.groups_at[1]))goto out;
#define EN_ADD(a,b) do {ranges[nr].off=(a);ranges[nr].len=(b);nr++;} while(0)
    /* The original FILEs may be fragmented. These two fields are hints for
     * only the first 4 KiB: every span is derived from the trusted FILEs and
     * subsequently subjected to the complete current native allocation census.
     * Claiming a gap between the first and last LCN would be incorrect. */
    EN_ADD(en.ranges[0],EN_B);EN_ADD(en.ranges[1],EN_B);EN_ADD(en.ctl,22ULL*EN_B);
    EN_ADD(en.cm,EN_B);EN_ADD(en.dm,EN_B);EN_ADD(en.mm,EN_B);
    for(i=0;i<en.count;i++)EN_ADD(en.groups_at[i],EN_B);
#undef EN_ADD
    for(i=0;i<nr;i++){
        u64 a=ranges[i].off,nbytes=ranges[i].len;
        if(a%EN_B||a<4*EN_B||a>SWAP_VOLUME-nbytes)goto out;
        for(j=0;j<i;j++)if(a<ranges[j].off+ranges[j].len && ranges[j].off<a+nbytes)goto out;
    }
    memcpy(en.cookie,p+152,32);memcpy(en.boot,p+EN_H,512);memcpy(en.control_group,p+EN_H+512,4096);
    memcpy(en.groups,p+EN_H+512+4096,8192);memcpy(en.guards,p+EN_H+512+4096+8192,8192);
    if(en.count==1 && memchr_inv(en.groups+EN_B,0,EN_B))goto out;
    pr_info("JOINT_ENROLLED_SYNTHETIC groups=%u owners=%llu/%llu\n",en.count,en.id[0],en.id[1]);
    rc=0;
out:kvfree(p);
close:filp_close(fp,NULL);return rc;
}
