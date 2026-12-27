/* SPDX-License-Identifier: GPL-2.0-only
 * Separate laboratory branch: a fixed DATA overwrite under *the same*
 * S decision and checksum generation, with exact home before ACK. Two
 * pages per operation; ordinary clean handoff only, not a crash gate.
 */
static ssize_t jf_write(struct kiocb *io,struct iov_iter *from)
{
 struct inode *inode=file_inode(io->ki_filp);struct super_block *sb=inode->i_sb;
 struct rntfs_sb *m=sb->s_fs_info;struct rntfs_file_data *data=inode->i_private;
 struct address_space *mapping=inode->i_mapping;struct typed_work *w=NULL;struct ss_rec *d=NULL,*chosen=NULL;
 size_t count=iov_iter_count(from),mapsz=rntfs_file_state_size();u8 *input=NULL,*future=NULL;
 u64 start,end,epoch,offset,phys,span,at;u32 first,n,i,sz,sum;bool consumed=false,ml=false,mutating=false;ssize_t rc=-EOPNOTSUPP;
 if(!is_sync_kiocb(io)||io->private||io->ki_write_stream||(io->ki_flags&~(IOCB_WRITE|IOCB_SYNC|IOCB_DSYNC))||
    io->ki_pos<0||!count||inode->i_ino!=SWAP_TARGET||inode->i_generation!=SWAP_TARGET_SEQ||!data||!data->parser||
    !mapsz||mapsz>4096||inode->i_nlink!=1||data->resident||data->compression_unit||data->parser_charge||i_size_read(inode)!=SWAP_BYTES)return rc;
 start=io->ki_pos;if(start>=SWAP_BYTES||count>SWAP_BYTES-start)return rc;end=start+count;first=start/B;
 n=DIV_ROUND_UP(end-first*(u64)B,B);if(!n||n>2||first>PS_N-n)return rc;if(end>rlimit(RLIMIT_FSIZE))return -EFBIG;
 w=kvzalloc(sizeof(*w),GFP_NOFS);d=kvzalloc(sizeof(*d),GFP_NOFS);chosen=kvzalloc(sizeof(*chosen),GFP_NOFS);
 input=kvmalloc(count,GFP_NOFS);future=kvzalloc(mapsz,GFP_NOFS);if(!w||!input||!d||!chosen||!future){rc=-ENOMEM;goto free;}
 if(!copy_from_iter_full(input,count,from)){rc=-EFAULT;goto free;}consumed=true;
 inode_lock(inode);filemap_invalidate_lock(mapping);
 rc=file_write_and_wait_range(io->ki_filp,0,LLONG_MAX);if(rc)goto out;
 rc=invalidate_inode_pages2_range(mapping,first,first+n-1);if(rc)goto out;
 mutex_lock(&m->write_lock);ml=true;
 if(!m->typed_ready||m->write_failed||m->redo_closing||sb_rdonly(sb)||bdev_read_only(sb->s_bdev)){rc=-EIO;goto out;}
 epoch=m->typed_epoch;if(epoch>=LIMIT_EPOCH){rc=-ENOSPC;goto out;}
 rc=typed_map(inode,epoch);if(rc)goto out;
 if(!m->typed_pin){m->typed_pin=igrab(inode);if(!m->typed_pin){rc=-ESTALE;goto out;}}
 if(m->typed_pin!=inode||!m->sp_crc){rc=-EUCLEAN;goto out;}
 rc=typed_drain_locked(m,"joint-before-fixed");if(rc)goto out;
 if(m->sc_epoch!=epoch||m->sc_tag!=m->ss_tag||memcmp(m->sc_mask,m->range_side,RMASK)){rc=-EUCLEAN;goto out;}
 rc=ss_select(sb,w,false,chosen);if(rc)goto out;
 if(chosen->gen!=epoch||(epoch?chosen->checked_tag:0)!=m->ss_tag||memcmp(chosen->next,m->range_side,RMASK)){rc=-EUCLEAN;goto out;}
 memcpy(w->prior,m->range_side,RMASK);memcpy(w->next,w->prior,RMASK);
 rc=expected(m,w,epoch);if(rc)goto out;rc=home_check(sb,w,w->expected_old,w->expected_old,false);if(rc)goto out;
 rc=audit(sb,w,epoch,w->expected_old);if(rc)goto out;
 rc=rntfs_cache_file_checked_record(m->parser,inode->i_generation,w->decoded,future,mapsz,w->a);if(rc){if(rc>0)rc=-EUCLEAN;goto out;}
 memcpy(w->sp_next,m->sp_crc,sizeof(w->sp_next));
 for(i=0;i<n;i++){
  const u32 v=first+i;const u64 begin=(u64)v*B,lo=max(start,begin),hi=min(end,begin+B);
  u8 *old=w->desc+(1+i)*B,*new=w->desc+(1+n+i)*B;
  if(lo>=hi){rc=-EUCLEAN;goto out;}
  rc=rntfs_map_direct_span(m->parser,data->parser,begin,B,&phys,&span);if(rc!=1||phys!=rphys(w->prior,v)||span<B){rc=-EUCLEAN;goto out;}
  rc=rntfs_map_direct_span(m->parser,future,begin,B,&phys,&span);if(rc!=1||phys!=rphys(w->next,v)||span<B){rc=-EUCLEAN;goto out;}
  rc=rntfs_read_disk(sb,phys,old,B);if(rc)goto out;
  if(cpu_to_le32(typed_crc(old,B))!=m->sp_crc[v]){rc=-EUCLEAN;goto out;}
  memcpy(new,old,B);memcpy(new+(lo-begin),input+(lo-start),hi-lo);w->sp_next[v]=cpu_to_le32(typed_crc(new,B));
 }
 jf_header(w->desc,epoch+1,m->ss_tag,first,n,w->next);sz=(1+2*n)*B;sum=typed_crc(w->desc,sz);at=jf_slot(epoch+1);
 d->first=first;d->pages=n;mutating=true;rc=ss_open(sb,w);if(rc)goto out;
 for(i=0;i<1+2*n;i++){rc=rntfs_write_disk_raw(sb,at+i*B,w->desc+i*B,B);if(rc)goto out;}
 rc=fence(sb);if(rc)goto out;
 for(i=0;i<1+2*n;i++){rc=rntfs_read_disk(sb,at+i*B,w->a,B);if(rc)goto out;if(memcmp(w->a,w->desc+i*B,B)){rc=-EUCLEAN;goto out;}}
 rc=ss_decide(sb,w,d,epoch+1,sum);if(rc)goto out;
 for(i=0;i<n;i++){offset=rphys(w->next,first+i);rc=rntfs_write_disk_raw(sb,offset,w->desc+(1+n+i)*B,B);if(rc)goto out;}
 rc=fence(sb);if(rc)goto out;
 /* The entire independently encoded D/identity must be the one selected. */
 rc=ss_select(sb,w,false,chosen);if(rc)goto out;ss_wire(w->a,false,d);ss_wire(w->b,false,chosen);
 if(memcmp(w->a,w->b,B)||chosen->checked_tag!=m->ss_tag){rc=-EUCLEAN;goto out;}
 rc=jf_witness(sb,w,chosen);if(rc)goto out;
 memcpy(data->parser,future,mapsz);data->typed_epoch=++m->typed_epoch;
 memcpy(m->sp_crc,w->sp_next,sizeof(w->sp_next));rc=ss_home(sb,w);if(rc)goto out;
 pr_info("JOINT_FIXED epoch=%llu cursor=%llu vcn=%u n=%u side=%u\n",m->typed_epoch,m->sc_serial,first,n,rside(m->range_side,first));
 io->ki_pos+=count;rc=count;
out:
 if(ml&&rc<0&&(mutating||rc==-EUCLEAN||rc==-EIO))rntfs_buffered_error_locked(m,mapping,rc);
 if(ml)mutex_unlock(&m->write_lock);filemap_invalidate_unlock(mapping);inode_unlock(inode);
free:if(rc<0&&consumed)iov_iter_revert(from,count);kvfree(w);kvfree(input);kvfree(future);kvfree(d);kvfree(chosen);return rc;
}
