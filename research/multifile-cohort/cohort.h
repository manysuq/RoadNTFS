/* SPDX-License-Identifier: GPL-2.0-only
 * Two independently owned synchronous writeback captures. Never retain a
 * caller or borrowed buffer after its writepages invocation returns. */
#define CO_P RNTFS_BUFFERED_MEMBER_PAGES
static unsigned int cohort_ms;
module_param(cohort_ms,uint,0400);
struct co_stage {
    struct rntfs_epoch_member vec[2];u64 plan[2*CO_P],sorted[2*CO_P];u8 bytes[2*CO_P*RNTFS_SCRATCH];
};
struct co_req {
    struct inode *inode;struct rntfs_epoch_member item;
    struct folio *fo[CO_P];u64 plan[CO_P];int rc;struct completion done;
    u8 bytes[];
};
static int co_publish(struct rntfs_sb *mnt,struct co_stage *g,struct co_req *a,struct co_req *b)
{
    struct co_req *req[2]={a,b};struct super_block *sb=a->inode->i_sb;
    size_t i,p,total=0,n=b?2:1;int rc;
    lockdep_assert_held(&mnt->write_lock);
    if(b&&a->inode->i_ino>b->inode->i_ino)swap(req[0],req[1]);
    if(mnt->redo_closing||mnt->write_failed||mnt->redo_checkpointing||sb_rdonly(sb)||bdev_read_only(sb->s_bdev))return -EIO;
    if(!mnt->redo_arena||!mnt->redo_buffered||(b&&req[0]->inode->i_ino>=req[1]->inode->i_ino))return -EUCLEAN;
    for(i=0;i<n;i++){
        struct co_req *q=req[i];struct inode *in=q->inode;struct rntfs_file_data *d=in->i_private;
        struct rntfs_epoch_member *m=&g->vec[i];size_t sz=q->item.slots;u64 end;
        if(!d||!d->write_verified||d->resident||d->compression_unit||in->i_sb!=sb||!sz||sz>CO_P||
           q->item.file_state!=d->parser||q->item.owner!=in->i_ino||q->item.sequence!=in->i_generation||
           q->item.len!=sz*RNTFS_SCRATCH||!IS_ALIGNED(q->item.off,RNTFS_SCRATCH)||
           check_add_overflow(q->item.off,(u64)q->item.len,&end)||end>i_size_read(in))return -EUCLEAN;
        *m=q->item;m->input=g->bytes+total*RNTFS_SCRATCH;m->plan=g->plan+total;
        rc=rntfs_plan_overwrite(mnt->parser,d->parser,m->owner,m->off,m->len,g->plan+total,sz);if(rc)return rc;
        if(memcmp(g->plan+total,q->plan,sz*sizeof(u64)))return -EUCLEAN;
        memcpy(g->bytes+total*RNTFS_SCRATCH,q->bytes,m->len);total+=sz;
    }
    memcpy(g->sorted,g->plan,total*sizeof(u64));sort(g->sorted,total,sizeof(u64),rntfs_arena_compare_target,NULL);
    for(p=1;p<total;p++)if(g->sorted[p-1]==g->sorted[p])return -EUCLEAN;
    rc=rntfs_packed_admit_locked(mnt,n,total);if(rc<0)return rc;
    if(!rc){rc=rntfs_redo_checkpoint_locked(mnt);if(rc)return rc;mnt->arena_precommit_drains++;
        rc=rntfs_packed_admit_locked(mnt,n,total);if(rc!=1)return rc?rc:-EUCLEAN;}
    rc=rntfs_arena_append_vector(sb,mnt->parser,mnt->redo,g->vec,n,sizeof(g->vec[0]),mnt->redo_scratch,mnt->redo_cache);
    if(rc)return rc;
    mnt->buffered_epochs++;mnt->buffered_members+=n;mnt->buffered_pages+=total;
    mnt->buffered_max_pages=max_t(u64,mnt->buffered_max_pages,total);mnt->buffered_max_members=max_t(u64,mnt->buffered_max_members,n);
    if(b)mnt->co_pairs++;else mnt->co_solo++;
    rntfs_redo_schedule_locked(mnt);return 0;
}
static void co_end(struct co_req *q,int rc)
{
    size_t i;q->rc=rc;
    for(i=0;i<q->item.slots;i++){folio_end_writeback(q->fo[i]);folio_put(q->fo[i]);}
}
/* Called only on the final tail AFTER writeback_iter has returned NULL.
 * Whole initialized folios, one member, exact full pages, WB_SYNC_ALL.
 * false means the original path, with its original folios, remains intact. */
static bool co_submit(struct address_space *mapping,struct rntfs_buffered_batch *b,int *result)
{
    struct inode *inode=mapping->host;struct rntfs_sb *m=inode->i_sb->s_fs_info;struct co_req *q=NULL,*peer;struct co_stage *g=NULL;
    size_t i,len;int rc;bool lead;
    lockdep_assert_held(&m->buffered_wb_lock);
    if(!cohort_ms||cohort_ms>20||!m->redo_arena||b->nr!=1||!b->count||b->count>CO_P||b->items[0].len!=b->count*RNTFS_SCRATCH)return false;
    len=b->count*RNTFS_SCRATCH;q=kvzalloc(struct_size(q,bytes,len),GFP_NOFS);if(!q)return false;
    mutex_lock(&m->co_lock);
    if(m->co_running||(m->co_first&&m->co_first->inode->i_ino==inode->i_ino))goto decline;
    lead=!m->co_first;
    if(lead){g=kvzalloc(sizeof(*g),GFP_NOFS);if(!g)goto decline;}
    mutex_lock(&m->write_lock);rc=rntfs_arena_preflight_wb(mapping,b);mutex_unlock(&m->write_lock);
    if(rc)goto decline; /* Original commit owns propagation on this still-owned batch. */
    q->inode=inode;q->item=b->items[0];q->item.plan=NULL;q->item.input=NULL;
    memcpy(q->bytes,b->data,len);memcpy(q->plan,b->plan,b->count*sizeof(u64));
    for(i=0;i<b->count;i++){q->fo[i]=b->folios[i];b->folios[i]=NULL;}
    b->count=0;b->nr=0;init_completion(&q->done);
    if(lead)m->co_first=q;else {m->co_running=true;WRITE_ONCE(m->co_second,q);wake_up_all(&m->co_wait);}
    mutex_unlock(&m->co_lock);mutex_unlock(&m->buffered_wb_lock);
    if(lead){
        wait_event_timeout(m->co_wait,READ_ONCE(m->co_second)!=NULL,msecs_to_jiffies(cohort_ms));
        mutex_lock(&m->co_lock);m->co_running=true;peer=m->co_second;mutex_unlock(&m->co_lock);
        mutex_lock(&m->write_lock);rc=co_publish(m,g,q,peer);
        if(rc){rntfs_buffered_error_locked(m,mapping,rc);if(peer)mapping_set_error(peer->inode->i_mapping,rc);}
        mutex_unlock(&m->write_lock);
        co_end(q,rc);if(peer)co_end(peer,rc);
        mutex_lock(&m->co_lock);m->co_first=NULL;WRITE_ONCE(m->co_second,NULL);m->co_running=false;mutex_unlock(&m->co_lock);
        if(peer)complete(&peer->done);
    }else wait_for_completion(&q->done);
    *result=q->rc;kvfree(g);kvfree(q);mutex_lock(&m->buffered_wb_lock);return true;
decline:mutex_unlock(&m->co_lock);kvfree(g);kvfree(q);return false;
}
