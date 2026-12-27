/* SPDX-License-Identifier: GPL-2.0-only
 * Current/previous 64-slot native file-exchange maps. A wire entry stores
 * VCN+1 or zero; never a physical block number. Canonical 384-byte tail.
 */
#define PS_K 64u
#define PS_N 4096u
static unsigned int ps_val(const u8 *m,unsigned int j){return get_unaligned_le16(m+2*j);}
static unsigned int rside(const u8 *m,size_t v)
{
 unsigned int j;for(j=0;j<PS_K;j++)if(ps_val(m,j)==v+1)return j+1;return 0;
}
static u64 rphys(const u8 *m,size_t v)
{
 unsigned int j=rside(m,v);return j?swap_ranges[1]+(u64)(j-1)*B:swap_ranges[0]+(u64)v*B;
}
static bool ps_valid(const u8 *m)
{
 unsigned int j,k;if(memchr_inv(m+PS_K*2,0,RMASK-PS_K*2))return false;
 for(j=0;j<PS_K;j++){unsigned int v=ps_val(m,j);if(v>PS_N)return false;
  if(v)for(k=0;k<j;k++)if(ps_val(m,k)==v)return false;}
 return true;
}
static int ps_change(const u8 *prior,u8 *next,size_t v)
{
 unsigned int old=rside(prior,v),j;if(v>=PS_N)return -EUCLEAN;
 if(old){if(ps_val(next,old-1)!=v+1)return -EUCLEAN;put_unaligned_le16(0,next+2*(old-1));return 0;}
 for(j=0;j<PS_K;j++)if(!ps_val(prior,j)&&!ps_val(next,j)){put_unaligned_le16(v+1,next+2*j);return 0;}
 return -ENOSPC;
}
static bool ps_relation(const u8 *pre,const u8 *post)
{
 u8 expect[RMASK];unsigned int v;bool changed=false;
 if(!ps_valid(pre)||!ps_valid(post))return false;
 memcpy(expect,pre,sizeof(expect));
 for(v=0;v<PS_N;v++){
  unsigned int a=rside(pre,v),b=rside(post,v);if(a==b)continue;
  if((a&&b)||ps_change(pre,expect,v))return false;changed=true;
 }
 return changed&&!memcmp(expect,post,sizeof(expect));
}
