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
#define EN_MAX_TARGET_PAGES 8192u
#define EN_MAX_RESERVE_PAGES 2048u
#define EN_B 4096U
#define JOINT_FIXED_MAX 4U
#define JOINT_CONTROL_PAGES 38U
#define EN_H 256U
#define EN_LEN (EN_H+512U+4096U+8192U+8192U+4U)
struct en_state {
    size_t tp,rp;u64 logical[2];
    u64 ctl,cm,dm,mm,id[3],seq[3],ranges[2],groups_at[2];
    u32 count;
    u8 cookie[32],boot[512],control_group[4096],groups[8192],guards[8192];
};

#define SWAP_CTL (enp->ctl)
#define SWAP_CONTROL_GROUP (enp->cm)
#define SWAP_DIRTY_GROUP (enp->dm)
#define SWAP_MIRROR_GROUP (enp->mm)
#define SWAP_TARGET (enp->id[0])
#define SWAP_RESERVED (enp->id[1])
#define SWAP_CONTROL (enp->id[2])
#define SWAP_TARGET_SEQ (enp->seq[0])
#define SWAP_RESERVED_SEQ (enp->seq[1])
#define SWAP_CONTROL_SEQ (enp->seq[2])
#define SWAP_GROUPS (enp->count)
#define swap_ranges (enp->ranges)
#define swap_group_at (enp->groups_at)
#define swap_cookie (enp->cookie)
#define swap_boot (enp->boot)
#define swap_control_group (enp->control_group)
#define swap_initial_groups (enp->groups)
#define swap_guard_clean (enp->guards)
static int en_parse(struct en_state *dst,const u8 *p)
{
 struct {u64 off,len;} ranges[8];unsigned int i,j,nr=0;int rc=-EINVAL;
    if(memcmp(p,"RTL5GEN1",8)||get_unaligned_le32(p+8)!=1||get_unaligned_le32(p+12)!=EN_LEN||
       get_unaligned_le64(p+16)!=SWAP_VOLUME||
       get_unaligned_le32(p+EN_LEN-4)!=(crc32_le(~0U,p,EN_LEN-4)^~0U))goto out;
    dst->count=get_unaligned_le32(p+32);
    if(dst->count<1||dst->count>2||memchr_inv(p+36,0,4)||get_unaligned_le64(p+192)!=(u64)JOINT_CONTROL_PAGES*EN_B||memchr_inv(p+200,0,EN_H-200))goto out;
    {
      u64 t=get_unaligned_le64(p+24),r=get_unaligned_le64(p+184);
      if(!r||!t||t<r||t%EN_B!=r%EN_B||(t%EN_B&&r<=EN_B)||
         t>(u64)EN_MAX_TARGET_PAGES*EN_B||r>(u64)EN_MAX_RESERVE_PAGES*EN_B)goto out;
      dst->logical[0]=t;dst->logical[1]=r;dst->tp=DIV_ROUND_UP(t,EN_B);dst->rp=DIV_ROUND_UP(r,EN_B);
    }
    dst->ctl=get_unaligned_le64(p+40);dst->cm=get_unaligned_le64(p+48);
    dst->dm=get_unaligned_le64(p+56);dst->mm=get_unaligned_le64(p+64);
    for(i=0;i<3;i++){
        dst->id[i]=get_unaligned_le64(p+72+8*i);dst->seq[i]=get_unaligned_le64(p+96+8*i);
        if(dst->id[i]<16||dst->id[i]>0xffffffffULL||!dst->seq[i]||dst->seq[i]>0xffff)goto out;
        for(j=0;j<i;j++)if(dst->id[i]==dst->id[j])goto out;
    }
    for(i=0;i<2;i++){dst->ranges[i]=get_unaligned_le64(p+120+8*i);dst->groups_at[i]=get_unaligned_le64(p+136+8*i);}
    if((dst->count==1&&dst->groups_at[1])||(dst->count==2&&dst->groups_at[0]>=dst->groups_at[1]))goto out;
#define EN_ADD(a,b) do {ranges[nr].off=(a);ranges[nr].len=(b);nr++;} while(0)
    /* The original FILEs may be fragmented. These two fields are hints for
     * only the first 4 KiB: every span is derived from the trusted FILEs and
     * subsequently subjected to the complete current native allocation census.
     * Claiming a gap between the first and last LCN would be incorrect. */
    EN_ADD(dst->ranges[0],EN_B);EN_ADD(dst->ranges[1],EN_B);EN_ADD(dst->ctl,(u64)JOINT_CONTROL_PAGES*EN_B);
    EN_ADD(dst->cm,EN_B);EN_ADD(dst->dm,EN_B);EN_ADD(dst->mm,EN_B);
    for(i=0;i<dst->count;i++)EN_ADD(dst->groups_at[i],EN_B);
#undef EN_ADD
    for(i=0;i<nr;i++){
        u64 a=ranges[i].off,nbytes=ranges[i].len;
        if(a%EN_B||a<4*EN_B||a>SWAP_VOLUME-nbytes)goto out;
        for(j=0;j<i;j++)if(a<ranges[j].off+ranges[j].len && ranges[j].off<a+nbytes)goto out;
    }
    memcpy(dst->cookie,p+152,32);memcpy(dst->boot,p+EN_H,512);memcpy(dst->control_group,p+EN_H+512,4096);
    memcpy(dst->groups,p+EN_H+512+4096,8192);memcpy(dst->guards,p+EN_H+512+4096+8192,8192);
    if(dst->count==1 && memchr_inv(dst->groups+EN_B,0,EN_B))goto out;
    pr_info("JOINT_ENROLLED_SYNTHETIC groups=%u owners=%llu/%llu\n",dst->count,dst->id[0],dst->id[1]);
    rc=0;
out:return rc;
}
