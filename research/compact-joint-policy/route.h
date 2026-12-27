/* SPDX-License-Identifier: GPL-2.0-only
 * Optional normal lab dispatcher for one/two-page O_DSYNC writes. F is
 * a checked alternative only to an unrepresentable new S layout, never to
 * a failed current owner, previous writeback or foreign storage change.
 */
static bool joint_auto=true;module_param(joint_auto,bool,0400);
static ssize_t jf_admit(struct kiocb *io,struct iov_iter *from)
{
 struct inode *inode=file_inode(io->ki_filp);struct rntfs_sb *m=inode->i_sb->s_fs_info;
 struct typed_work *w=NULL;size_t bytes=iov_iter_count(from);u64 start,end,epoch;u32 pages,i,first;
 ssize_t rc=-EOPNOTSUPP;bool fixed=false;
 mutex_lock(&m->jf_admission);
 if(!joint_auto||!(io->ki_flags&IOCB_DSYNC)){
  rc=io->ki_flags&IOCB_DSYNC?jf_write(io,from):typed_buffered_write_iter(io,from);goto done;
 }
 if(inode->i_ino!=SWAP_TARGET||inode->i_generation!=SWAP_TARGET_SEQ||io->ki_pos<0||!is_sync_kiocb(io)||io->private||io->ki_write_stream||
    (io->ki_flags&~(IOCB_WRITE|IOCB_SYNC|IOCB_DSYNC))||!bytes)goto done;
 start=io->ki_pos;if(start>=SWAP_BYTES||bytes>SWAP_BYTES-start)goto done;end=start+bytes;
 first=start/B;pages=DIV_ROUND_UP(end-first*(u64)B,B);if(!pages||pages>2)goto done;
 /* This first policy test deliberately makes no claim to plan arbitrary
  * extension/partial-page S: F handles these checked bounded RMW calls. */
 if(!IS_ALIGNED(start,B)||!IS_ALIGNED(bytes,B)){rc=jf_write(io,from);goto done;}
 w=kvzalloc(sizeof(*w),GFP_NOFS);if(!w){rc=-ENOMEM;goto done;}
 inode_lock(inode);rc=file_write_and_wait_range(io->ki_filp,0,LLONG_MAX);if(rc){inode_unlock(inode);goto done;}
 mutex_lock(&m->write_lock);epoch=m->typed_epoch;
 if(!m->typed_ready||m->write_failed||m->redo_closing||sb_rdonly(inode->i_sb)){rc=-EIO;goto decided;}
 if(epoch>=LIMIT_EPOCH){rc=-ENOSPC;goto decided;}
 rc=typed_map(inode,epoch);if(rc)goto decided;
 memcpy(w->prior,m->range_side,RMASK);memcpy(w->next,w->prior,RMASK);
 if(!ps_valid(w->prior)){rc=-EUCLEAN;goto decided;}
 rc=expected(m,w,epoch);if(rc)goto decided; /* both CURRENT maps must be representable */
 for(i=0;i<pages;i++){
  rc=ps_change(w->prior,w->next,first+i);
  if(rc==-ENOSPC){rc=0;fixed=true;break;}if(rc)goto decided;
 }
 if(!fixed){rc=expected(m,w,epoch);if(rc==-EOPNOTSUPP){rc=0;fixed=true;}}
 if(!rc)pr_info("JOINT_ROUTE epoch=%llu family=%c first=%u pages=%u\n",epoch,fixed?'F':'S',first,pages);
decided:mutex_unlock(&m->write_lock);inode_unlock(inode);if(rc)goto done;
 rc=fixed?jf_write(io,from):typed_buffered_write_iter(io,from);
done:kvfree(w);mutex_unlock(&m->jf_admission);return rc;
}
