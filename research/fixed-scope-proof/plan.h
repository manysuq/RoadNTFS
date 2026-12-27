/* SPDX-License-Identifier: GPL-2.0-only
 * Two ranges, one immutable call-local native view. No proof stored in the
 * mount, across transactions, after releasing write_lock or on the device.
 */
extern int rntfs_fx_pair(void *,const void *,u64,u16,u64,u32,u64,u32,u64*,u8*,u8*);
static int p2_pair_plan(struct super_block *sb,struct typed_work *w,struct fx_range *cur,struct typed_work *old,struct fx_range *prev)
{
 struct rntfs_sb *mnt=sb->s_fs_info;u64 pos[2*FX_MAX]={},scratch[FX_MAX];u32 nr[2]={},i,j,idx;int rc;
 if(!fx_bounds(cur->off,cur->n)||(prev&&!fx_bounds(prev->off,prev->n))||(!!prev!=!!old))return -EUCLEAN;
 rc=rntfs_fx_pair(sb,mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,cur->off,cur->n,prev?prev->off:0,prev?prev->n:0,pos,w->a,w->b);if(rc)return rc;
 rc=rntfs_fx_native_runs(sb,mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,w->runs[0],&nr[0],w->a,w->b);if(rc)return rc;
 rc=rntfs_fx_native_runs(sb,mnt->parser,SWAP_RESERVED,SWAP_RESERVED_SEQ,w->runs[1],&nr[1],w->a,w->b);if(rc)return rc;
 if(!mv_observe(&w->mv,0,swap_ranges[0]/B,swap_ranges[1]/B,w->runs[0],nr[0],w->runs[1],nr[1])||memchr_inv(w->mv.target_side,0,RMASK))return -EUCLEAN;
 for(idx=0;idx<(prev?2U:1U);idx++){
  struct fx_range *r=idx?prev:cur;
  memcpy(r->phys,pos+idx*FX_MAX,r->n*sizeof(*pos));
  for(i=0;i<r->n;i++){
   u64 v=r->off/B+i;
   for(j=0;j<nr[1];j++){const struct mv_run *q=w->runs[1]+j;
    if(v>=q->vcn&&v-q->vcn<q->n){scratch[i]=(q->lcn+v-q->vcn)*B;break;}}
   if(j==nr[1])return -EUCLEAN;
  }
  if(!mv_match_span(&w->mv,0,r->off/B,r->n,r->phys,scratch))return -EUCLEAN;
 }
 if(old)old->mv=w->mv;
 return 0;
}
