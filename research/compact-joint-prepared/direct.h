/* SPDX-License-Identifier: GPL-2.0-only
 * Compact enrolled target only. Ordinary O_DSYNC calls snapshot user bytes
 * before holding storage locks. No page is dirtied until an exact, bounded
 * ownership proposal or an actual F choice was made. */
#include "coalesced_plan.h"
static bool joint_auto=true;module_param(joint_auto,bool,0400);
static unsigned int jx_extra=2,jx_headroom=2;
module_param(jx_extra,uint,0400);module_param(jx_headroom,uint,0400);
struct jx_candidate {struct rntfs_sb *mnt;struct typed_work *w;u64 epoch;};
static int jx_fit(void *ptr,const u8 *map)
{
 struct jx_candidate *a=ptr;int rc;
 memcpy(a->w->next,map,RMASK);rc=expected(a->mnt,a->w,a->epoch);
 return rc==-ENOSPC?CE_NO_FIT:rc;
}
static ssize_t jf_admit(struct kiocb *io,struct iov_iter *from)
{
 struct inode *inode=file_inode(io->ki_filp);struct super_block *sb=inode->i_sb;
 struct rntfs_sb *m=sb->s_fs_info;struct rntfs_file_data *data=inode->i_private;struct address_space *mapping=inode->i_mapping;
 struct ce_plan *plan=NULL;struct typed_work *w=NULL;struct jx_candidate ctx;struct jx_input tx={};u16 user[2];
 u8 *in=NULL,*payload=NULL;size_t len=iov_iter_count(from),n=0,i,k=0;u64 start,epoch;bool consumed=false,use_f=false,mutating=false;ssize_t rc=-EOPNOTSUPP;
 mutex_lock(&m->jf_admission);
 if(!joint_auto||!(io->ki_flags&IOCB_DSYNC)){rc=(io->ki_flags&IOCB_DSYNC)?jf_write(io,from):typed_buffered_write_iter(io,from);goto done;}
 if(!len||io->ki_pos<0||!is_sync_kiocb(io)||io->private||io->ki_write_stream||
    (io->ki_flags&~(IOCB_WRITE|IOCB_SYNC|IOCB_DSYNC))||inode->i_ino!=SWAP_TARGET||inode->i_generation!=SWAP_TARGET_SEQ||
    !data||!data->parser||inode->i_nlink!=1||data->resident||data->compression_unit||data->parser_charge||i_size_read(inode)!=SWAP_BYTES)goto done;
 start=io->ki_pos;if(start>=SWAP_BYTES||len>SWAP_BYTES-start||len>2*B)goto done;
 if(start+len>rlimit(RLIMIT_FSIZE)){rc=-EFBIG;goto done;}
 if(!IS_ALIGNED(start,B)||!IS_ALIGNED(len,B)){rc=jf_write(io,from);goto done;}
 if(jx_extra>CE_MAX_EXTRA||jx_headroom>CE_MAX_USER){rc=-EINVAL;goto done;}
 n=len/B;for(i=0;i<n;i++)user[i]=start/B+i;
 w=kvzalloc(sizeof(*w),GFP_NOFS);plan=kzalloc(sizeof(*plan),GFP_NOFS);
 in=kvmalloc(len,GFP_NOFS);payload=kvmalloc((n+jx_extra)*B,GFP_NOFS);
 if(!w||!plan||!in||!payload){rc=-ENOMEM;goto done;}
 if(!copy_from_iter_full(in,len,from)){rc=-EFAULT;goto done;}consumed=true;
 inode_lock(inode);filemap_invalidate_lock(mapping);
 rc=file_write_and_wait_range(io->ki_filp,0,LLONG_MAX);if(rc)goto out;
 rc=invalidate_inode_pages2_range(mapping,user[0],user[n-1]);if(rc)goto out;
 mutex_lock(&m->write_lock);epoch=m->typed_epoch;
 if(!m->typed_ready||m->write_failed||m->redo_closing||sb_rdonly(sb)||bdev_read_only(sb->s_bdev)){rc=-EIO;goto unlock;}
 if(epoch>=LIMIT_EPOCH){rc=-ENOSPC;goto unlock;}rc=typed_map(inode,epoch);if(rc)goto unlock;
 if(!m->typed_pin){m->typed_pin=igrab(inode);if(!m->typed_pin){rc=-ESTALE;goto unlock;}}
 if(m->typed_pin!=inode||!m->sp_crc||!ps_valid(m->range_side)||m->sc_epoch>epoch){rc=-EUCLEAN;goto unlock;}
 if(m->typed_pending){struct typed_active *a=m->typed_pending;
   if(a->generation!=epoch||a->s.state!=ACTIVE||a->s.old_epoch+1!=epoch||m->sc_epoch>=epoch){rc=-EUCLEAN;goto unlock;}
 }else if(m->sc_epoch!=epoch){rc=-EUCLEAN;goto unlock;}
 if(epoch-m->sc_epoch>=SUPER_DEPTH){rc=typed_drain_locked(m,"prepared-depth");if(rc)goto unlock;}
 memcpy(w->prior,m->range_side,RMASK);memcpy(w->next,w->prior,RMASK);
 rc=expected(m,w,epoch);if(rc)goto unlock;
 rc=super_checkpoint_group(m,w);if(rc)goto unlock;rc=home_check(sb,w,w->sc_home,w->sc_home,false);if(rc)goto unlock;
 ctx=(struct jx_candidate){m,w,epoch};rc=ce_plan_bounded(w->prior,user,n,0,min_t(unsigned int,jx_extra,n),jx_headroom,jx_fit,&ctx,plan);
 if(rc==CE_NO_FIT){use_f=true;rc=0;goto unlock;}if(rc)goto unlock;
 for(i=0;i<plan->n;i++){
  const u16 v=plan->edit[i];
  if(k<n&&v==user[k]){memcpy(payload+i*B,in+k*B,B);k++;}
  else{
   if(!rside(w->prior,v)||rside(plan->next,v)){rc=-EUCLEAN;goto unlock;}
   rc=rntfs_read_disk(sb,rphys(w->prior,v),payload+i*B,B);if(rc)goto unlock;
   if(typed_crc(payload+i*B,B)!=le32_to_cpu(m->sp_crc[v])){rc=-EUCLEAN;goto unlock;}
  }
 }
 if(k!=n){rc=-EUCLEAN;goto unlock;}
 tx=(struct jx_input){.page=plan->edit,.src=payload,.prior=w->prior,.proposed=plan->next,.n=plan->n,.epoch=epoch,.layout=m->jf_layout};
 WRITE_ONCE(data->write_verified,true);mutating=true;rc=jx_publish(inode,&tx);if(rc)goto unlock;
 pr_info("PREPARED_SYNC epoch=%llu family=S user=%zu extra=%u free=%u\n",m->typed_epoch,n,plan->n_keep,plan->free_after);
 io->ki_pos+=len;rc=len;
unlock:
 if(rc<0&&(mutating||rc==-EUCLEAN||rc==-EIO))rntfs_buffered_error_locked(m,mapping,rc);
 mutex_unlock(&m->write_lock);
out:filemap_invalidate_unlock(mapping);inode_unlock(inode);
 if(use_f){iov_iter_revert(from,len);consumed=false;rc=jf_write(io,from);
    if(rc>0)pr_info("PREPARED_SYNC epoch=%llu family=F user=%zu extra=0\n",m->typed_epoch,n);}
done:if(rc<0&&consumed)iov_iter_revert(from,len);
 kvfree(in);kvfree(payload);kvfree(w);kfree(plan);mutex_unlock(&m->jf_admission);return rc;
}
