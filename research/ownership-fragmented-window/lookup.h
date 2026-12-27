/* SPDX-License-Identifier: GPL-2.0-only */
#define PS_K 64u
#define PS_N 4096u
extern int rntfs_window_valid(const u8 *);
extern int rntfs_window_relation(const u8 *,const u8 *);
extern int rntfs_window_propose(const u8 *,size_t,size_t,u8 *);
static bool ps_valid(const u8 *m){return !rntfs_window_valid(m);}
static bool ps_relation(const u8 *a,const u8 *b){return !rntfs_window_relation(a,b);}
static unsigned int rside(const u8 *m,size_t v)
{
 unsigned int j,at=0;if(v>=PS_N)return UINT_MAX;if(!m[0])return v;
 if(memcmp(m,"PM01",4)||m[4]>32)return UINT_MAX;
 for(j=0;j<m[4];j++){
  unsigned int base=get_unaligned_le16(m+8+4*j),n=get_unaligned_le16(m+10+4*j);
  if(!n||at>PS_N||n>PS_N-at)return UINT_MAX;
  if(v<at+n){unsigned int code=base+(v-at);return code<PS_N+PS_K?code:UINT_MAX;}at+=n;
 }
 return UINT_MAX;
}
static u64 rphys(const struct rntfs_sb *mnt,const u8 *m,size_t v)
{
 unsigned int code=rside(m,v);size_t o,q,i;
 if(code>=PS_N+PS_K)return U64_MAX;o=code>=PS_N;q=o?code-PS_N:code;
 for(i=0;i<mnt->fragment.count[o];i++){
  const struct fragment_span *s=&mnt->fragment.spans[o][i];
  if(q>=s->vcn&&q-s->vcn<s->pages)return (s->lcn+q-s->vcn)*B;
 }
 return U64_MAX;
}
static int wf_data(struct super_block *sb,const u8 *m,const struct rntfs_buffered_batch *batch)
{
 struct rntfs_sb *mnt=sb->s_fs_info;size_t i=0;
 while(i<batch->count){
  u64 phys[RNTFS_BUFFERED_MEMBER_PAGES];size_t j,n=min_t(size_t,batch->count-i,ARRAY_SIZE(phys));int rc;
  for(j=0;j<n;j++){phys[j]=rphys(mnt,m,folio_pos(batch->folios[i+j])/B);if(phys[j]==U64_MAX)return -EUCLEAN;}
  rc=rntfs_write_disk_blocks(sb,phys,n,batch->data+i*B);if(rc)return rc;i+=n;
 }
 return 0;
}
