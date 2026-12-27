/* SPDX-License-Identifier: GPL-2.0-only
 * Fast lookup for an ALREADY fully validated private 512-byte view. No
 * relative address outside the enrolled two extents can be converted.
 */
#define PS_N 4096u
#define PS_K 64u
extern int rntfs_sl_valid(const u8 *);
extern int rntfs_sl_relation(const u8 *,const u8 *);
extern int rntfs_sl_plan(const u8 *,const u16 *,size_t,u8 *);
static bool ps_valid(const u8 *m){return !rntfs_sl_valid(m);}
static bool ps_relation(const u8 *a,const u8 *b){return !rntfs_sl_relation(a,b);}
static unsigned int rside(const u8 *m,size_t v)
{
 unsigned int j,at=0;
 if(v>=PS_N)return UINT_MAX;
 if(!m[0])return v;
 if(memcmp(m,"PM01",4)||m[4]>32)return UINT_MAX;
 for(j=0;j<m[4];j++){
  unsigned int base=get_unaligned_le16(m+8+4*j),n=get_unaligned_le16(m+10+4*j);
  if(!n||at>PS_N||n>PS_N-at)return UINT_MAX;
  if(v<at+n){unsigned int code=base+(v-at);return code<PS_N+PS_K?code:UINT_MAX;}at+=n;
 }
 return UINT_MAX;
}
static u64 rphys(const u8 *m,size_t v)
{
 unsigned int code=rside(m,v);if(code>=PS_N+PS_K)return U64_MAX;
 return code<PS_N?swap_ranges[0]+(u64)code*B:swap_ranges[1]+(u64)(code-PS_N)*B;
}
