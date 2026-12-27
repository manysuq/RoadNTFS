/* SPDX-License-Identifier: GPL-2.0-only
 * One-use admission evidence. Starts only from mount-enrolled, verified native
 * origins and a fresh proposed relative coordinate table, never an input LCN.
 * The native checked FILE parser is a separate witness and must agree on every
 * maximal span. No cross-call or cross-epoch permission is cached here. */
struct ep_plan {struct fragment_span span[32];size_t used,pages;};
static int ep_add(struct ep_plan *p,size_t v,u64 lcn,size_t n,u64 max)
{
 struct fragment_span *s;u64 end;
 if(!n||!lcn||v!=p->pages||check_add_overflow(lcn,(u64)n,&end)||end>max)return -EUCLEAN;
 if(p->used){
  s=&p->span[p->used-1];
  /* All previous span ends were range-checked on entry. */
  if(s->lcn+s->pages==lcn){s->pages+=n;p->pages+=n;return 0;}
 }
 if(p->used>=ARRAY_SIZE(p->span))return -EOPNOTSUPP;
 s=&p->span[p->used++];s->vcn=v;s->lcn=lcn;s->pages=n;p->pages+=n;return 0;
}
static int ep_compile(const struct rntfs_sb *mnt,const u8 *view,u64 limit,struct ep_plan *p)
{
 size_t i,nr,v=0,nt=PS_N,nq=PS_K;int rc;
 bool genesis=!memchr_inv(view,0,496);
 if(!nt||!nq||nt!=mnt->fragment.pages[0]||nq!=mnt->fragment.pages[1])return -EUCLEAN;
 if(!genesis&&(memcmp(view,"RWM1",4)||get_unaligned_le16(view+4)!=nt||
   get_unaligned_le16(view+6)!=nq||get_unaligned_le16(view+10)||!view[8]||view[8]>32))return -EUCLEAN;
 p->used=p->pages=0;nr=genesis?1:view[8];
 for(i=0;i<nr;i++){
  size_t code=genesis?0:get_unaligned_le16(view+12+4*i),left=genesis?nt:get_unaligned_le16(view+14+4*i);
  size_t owner=code>=nt,origin=owner?code-nt:code,q,norig=mnt->fragment.count[owner],pages=owner?nq:nt;
  if(!left||origin>=pages||left>pages-origin||v>nt||left>nt-v||!norig||norig>32)return -EUCLEAN;
  for(q=0;q<norig&&left;q++){
   const struct fragment_span *s=&mnt->fragment.spans[owner][q];
   size_t offset,take;u64 lcn;
   if(origin<s->vcn)return -EUCLEAN;
   offset=origin-s->vcn;if(offset>=s->pages)continue;
   take=min(left,s->pages-offset);
   if(check_add_overflow(s->lcn,(u64)offset,&lcn))return -EUCLEAN;
   rc=ep_add(p,v,lcn,take,limit);if(rc)return rc;
   left-=take;origin+=take;v+=take;
  }
  if(left)return -EUCLEAN;
 }
 return v==nt&&p->pages==nt&&p->used?0:-EUCLEAN;
}
/* Canonical immutable FILE evidence is checked before any selected DATA write.
 * A byte address is materialized only for this batch's already bounded VCN. */
static u64 ep_byte(const struct ep_plan *p,size_t v)
{
 size_t i;u64 lcn;
 if(!p||v>=p->pages)return U64_MAX;
 for(i=0;i<p->used;i++){
  const struct fragment_span *s=&p->span[i];
  if(v<s->vcn)break;
  if(v-s->vcn<s->pages){
   if(check_add_overflow(s->lcn,(u64)(v-s->vcn),&lcn)||lcn>U64_MAX/B)return U64_MAX;
   return lcn*B;
  }
 }
 return U64_MAX;
}
