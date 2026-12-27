/* SPDX-License-Identifier: GPL-2.0-only
 * Explicit private, read-only policy for a CLEAN and checkpointed S image.
 * No HOME/repair/replica rewrite; all H/C/D ownership/bitmap/canonical
 * checks still apply. DATA pages are verified before return, not at mount.
 */
static bool leaf_demand_ro;
module_param(leaf_demand_ro,bool,0400);
static int lx_both(struct super_block *sb,struct typed_work *w,unsigned int k,const struct ss_rec *r)
{
 u64 o=ss_off(k,2*((k?r->serial:r->gen)&1));unsigned int j;int rc;
 ss_wire(w->b,k,r);
 for(j=0;j<2;j++){rc=rntfs_read_disk(sb,o+j*B,w->a,B);if(rc)return rc;
   if(memcmp(w->a,w->b,B))return -EUCLEAN;}
 return 0;
}
static int lx_ro_open(struct super_block *sb,struct typed_work *w)
{
 struct rntfs_sb *m=sb->s_fs_info;struct ss_rec *all=kvcalloc(3,sizeof(*all),GFP_NOFS),*d,*h,*c;
 unsigned int j,cur;bool clean=false;u32 tag;int rc=-ENOMEM;
 if(!all)return rc;d=all;h=all+1;c=all+2;
 if(!leaf_demand_ro||!sb_rdonly(sb)||!bdev_read_only(sb->s_bdev)||m->experimental_overwrite){rc=-EROFS;goto out;}
 rc=ss_select(sb,w,0,d);if(rc)goto out;rc=ss_select(sb,w,1,h);if(rc)goto out;rc=ss_select(sb,w,2,c);if(rc)goto out;
 if((h->serial&1)||h->gen!=d->gen||c->gen!=d->gen||d->serial>h->serial||
    (d->gen&&d->serial>=h->serial)){rc=-EUCLEAN;goto out;}
 ss_wire(w->a,0,d);tag=d->gen?typed_crc(w->a,B-4):0;
 if(h->sum!=tag||memcmp(h->next,d->next,RMASK)){rc=-EUCLEAN;goto out;}
 rc=super_cursor_view(m,d,c,tag);if(rc)goto out;
 for(j=0;j<3;j++){rc=lx_both(sb,w,j,all+j);if(rc)goto out;}
 memcpy(w->prior,d->prior,RMASK);memcpy(w->next,d->next,RMASK);
 rc=expected(m,w,d->gen?d->gen-1:0);if(rc)goto out;
 rc=guard_check(sb,w,false,true,&clean);if(rc||!clean){if(!rc)rc=-EUCLEAN;goto out;}
 {const u8 *selected=d->gen?w->expected_new:w->expected_old;
  rc=home_check(sb,w,selected,selected,false);if(rc)goto out;
  rc=audit(sb,w,d->gen,selected);if(rc)goto out;}
 rc=rntfs_typed_clean_volume(sb,m->parser,w->a);if(rc)goto out;
 if(m->sp_crc){rc=-EUCLEAN;goto out;}
 m->sp_crc=kvcalloc(LX_LEAVES*LX_PER,sizeof(*m->sp_crc),GFP_NOFS);if(!m->sp_crc){rc=-ENOMEM;goto out;}
 cur=0;
 for(j=0;j<LX_LEAVES;j++){
   __le32 *b=m->sp_crc+j*LX_PER;
   rc=rntfs_read_disk(sb,lx_addr(j,(d->lx_bank>>j)&1),(u8 *)b,B);if(rc)goto out;
   if(typed_crc((u8 *)b,B)!=d->lx_root[j]){rc=-EUCLEAN;goto out;}
   while(cur<d->lx_count&&d->lx_v[cur]/LX_PER==j){
      unsigned int n=d->lx_v[cur]%LX_PER;__le32 t=cpu_to_le32(d->lx_c[cur++]);
      if(b[n]==t){rc=-EUCLEAN;goto out;}b[n]=t;
   }
 }
 if(cur!=d->lx_count||typed_crc((u8 *)m->sp_crc,LX_LEAVES*B)!=d->lx_sum||
    (d->gen&&d->lx_sum!=d->whole)){rc=-EUCLEAN;goto out;}
 atomic64_set(&m->lx_verified,0);m->lx_clean_ro=true;rc=0;
 pr_info("LEAF_SAME_IMAGE_RO epoch=%llu cursor=%llu index_pages=4 initial_data_pages=0\n",d->gen,c->serial);
out:kvfree(all);return rc;
}
