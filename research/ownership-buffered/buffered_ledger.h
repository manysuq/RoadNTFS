/* SPDX-License-Identifier: GPL-2.0-only
 * A separate fixture-only buffered/async ledger experiment. The mount
 * admits a single fixed-size inode; no generic redo or namespace mutation.
 * Logical immutable folio capture, DATA and ACTIVE precede ACK, while
 * selected HOME replacement is serialized by the mount-owned worker.
 */
static unsigned int typed_delay_ms=30000;
module_param(typed_delay_ms,uint,0400);
struct typed_active {
    struct typed_work *w;
    struct typed_choice s;
    u64 generation;
};
static void rntfs_buffered_release_batch(struct rntfs_buffered_batch *b);
static void rntfs_buffered_error_locked(struct rntfs_sb *mnt,struct address_space *mapping,int rc);

/* The single admitted inode stays pinned from first successful admission
 * until shutdown, including across inactive gaps. This bounded pin ensures
 * lookup/refault never constructs a stale parser from unfinished HOME.
 * Only typed_epoch's target parser is mutable, under write_lock. */
static int typed_map(struct inode *inode,u64 epoch)
{
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct rntfs_file_data *data=inode->i_private;
    u64 phys=0,span=0;
    int rc;
    lockdep_assert_held(&mnt->write_lock);
    if(inode->i_ino!=SWAP_TARGET||inode->i_generation!=SWAP_TARGET_SEQ||
       !S_ISREG(inode->i_mode)||!data||!data->parser||data->resident||
       data->compression_unit||data->parser_charge||inode->i_nlink!=1||
       i_size_read(inode)!=SWAP_BYTES||data->typed_epoch!=epoch||mnt->typed_epoch!=epoch)
        return -EUCLEAN;
    rc=rntfs_map_direct_span(mnt->parser,data->parser,0,B,&phys,&span);
    return rc==1&&phys==swap_ranges[epoch%2]&&span==SWAP_BYTES?0:-EUCLEAN;
}
static int typed_drain_locked(struct rntfs_sb *mnt,const char *who)
{
    struct typed_active *a=mnt->typed_pending;
    struct inode *inode=mnt->typed_pin;
    int rc;
    lockdep_assert_held(&mnt->write_lock);
    if(!a)return 0;
    if(mnt->write_failed)return -EIO;
    if(!inode||a->generation!=mnt->typed_epoch||a->s.state!=ACTIVE||
       a->generation!=a->s.old_epoch+1||typed_map(inode,a->generation))return -EUCLEAN;
    rc=finish_home(inode->i_sb,a->w,&a->s,true);
    if(rc)return rc;
    pr_info("TYPED_DRAIN actor=%s epoch=%llu\n",who,a->generation);
    mnt->typed_pending=NULL;
    kvfree(a->w);kfree(a);
    return 0;
}
static void typed_worker(struct work_struct *work)
{
    struct rntfs_sb *mnt=container_of(to_delayed_work(work),struct rntfs_sb,typed_drain_work);
    int rc;
    mutex_lock(&mnt->write_lock);
    if(!mnt->redo_closing&&mnt->typed_pending&&!mnt->write_failed){
        rc=typed_drain_locked(mnt,"worker");
        if(rc){
            if(mnt->typed_pin)rntfs_buffered_error_locked(mnt,mnt->typed_pin->i_mapping,rc);
            else rntfs_latch_write_failed_locked(mnt);
        }
    }
    mutex_unlock(&mnt->write_lock);
}
static int typed_buffered_setup(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    if(PAGE_SIZE!=B||typed_delay_ms>60000||mnt->redo||mnt->journal||mnt->redo_async)return -EOPNOTSUPP;
    mnt->buffered_work=kvzalloc(struct_size(mnt->buffered_work,data,SWAP_BYTES),GFP_NOFS);
    mnt->redo_scratch=kmalloc(B,GFP_NOFS);
    if(!mnt->buffered_work||!mnt->redo_scratch)return -ENOMEM;
    mnt->buffered_work->capacity=RNTFS_ARENA_WB_PAGES;
    mnt->buffered_work->member_capacity=RNTFS_ARENA_WB_MEMBERS;
    INIT_DELAYED_WORK(&mnt->typed_drain_work,typed_worker);
    mnt->typed_ready=true;mnt->redo_buffered=true;mnt->redo_buffered_full_page=true;
    return 0;
}
static ssize_t typed_buffered_write_iter(struct kiocb *iocb,struct iov_iter *from)
{
    struct inode *inode=file_inode(iocb->ki_filp);
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct rntfs_file_data *data=inode->i_private;
    size_t count=iov_iter_count(from);
    ssize_t rc=-EOPNOTSUPP;
    if(!mnt->typed_ready||inode->i_ino!=SWAP_TARGET||!is_sync_kiocb(iocb)||
       (iocb->ki_flags&~(IOCB_WRITE|IOCB_SYNC|IOCB_DSYNC))||iocb->private||iocb->ki_write_stream||
       iocb->ki_pos<0||iocb->ki_pos>SWAP_BYTES||count>SWAP_BYTES-iocb->ki_pos)return rc;
    if(!count)return 0;
    if(iocb->ki_pos+count>rlimit(RLIMIT_FSIZE))return -EFBIG;
    inode_lock(inode);mutex_lock(&mnt->write_lock);
    if(mnt->write_failed||mnt->redo_closing||sb_rdonly(inode->i_sb)||bdev_read_only(inode->i_sb->s_bdev)){
        rc=-EIO;goto out;
    }
    rc=typed_map(inode,mnt->typed_epoch);if(rc)goto refuse;
    if(!mnt->typed_pin){
        mnt->typed_pin=igrab(inode);
        if(!mnt->typed_pin){rc=-ESTALE;goto refuse;}
        pr_info("TYPED_PIN ino=%lu generation=%u epoch=%llu\n",inode->i_ino,inode->i_generation,mnt->typed_epoch);
    }
    if(mnt->typed_pin!=inode){rc=-EUCLEAN;goto refuse;}
    WRITE_ONCE(data->write_verified,true);
    mutex_unlock(&mnt->write_lock);
    /* Generic VFS now owns all dirty accounting and throttling. Never
     * acquire, invalidate or wait for page folios under write_lock. */
    rc=generic_perform_write(iocb,from);
    if(rc>0){atomic64_inc(&mnt->buffered_calls);atomic64_add(rc,&mnt->buffered_bytes);}
    inode_unlock(inode);
    return rc>0?generic_write_sync(iocb,rc):rc;
refuse:
    rntfs_buffered_error_locked(mnt,inode->i_mapping,rc);
out:
    mutex_unlock(&mnt->write_lock);inode_unlock(inode);return rc;
}

/* Publish one immutable, fully reconstructed logical file. Prior selected
 * layout is still checked cold and on each admission in this experiment;
 * do not reuse any earlier physical-target redo plan. No allocation or
 * fallible parser construction AFTER the ACTIVE decision. */
static int typed_publish_locked(struct inode *inode,const u8 *input)
{
    struct super_block *sb=inode->i_sb;struct rntfs_sb *mnt=sb->s_fs_info;
    struct rntfs_file_data *data=inode->i_private;
    struct typed_active *a=NULL;struct typed_work *w=NULL;u8 *future=NULL;
    struct typed_choice selected={},s={};size_t mapsz=rntfs_file_state_size(),i;
    u64 epoch=mnt->typed_epoch,phys=0,span=0,plan[2]={},at;bool clean=false;int rc=-EUCLEAN;
    lockdep_assert_held(&mnt->write_lock);
    if(mnt->typed_pending||mnt->typed_pin!=inode||typed_map(inode,epoch)||!mapsz||mapsz>4096)return rc;
    a=kzalloc(sizeof(*a),GFP_NOFS);w=kvzalloc(sizeof(*w),GFP_NOFS);future=kvzalloc(mapsz,GFP_NOFS);
    if(!a||!w||!future){rc=-ENOMEM;goto out;}
    rc=fence(sb);if(rc)goto out;
    rc=select_marker(sb,w,&selected);if(rc)goto out;
    if(selected.state==GUARD||selected.state==ACTIVE||selected.attempt>=LIMIT_EPOCH||current_epoch(&selected)!=epoch){rc=-EUCLEAN;goto out;}
    rc=prepare_view(sb,w,&selected,&clean);if(rc)goto out;
    if(!clean){rc=-EUCLEAN;goto out;}
    rc=expected(mnt,w,epoch);if(rc)goto out;
    rc=rntfs_swap_build_groups(sb,mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
        SWAP_BYTES,plan,w->raw_plan,w->decoded);
    if(rc!=SWAP_GROUPS){if(rc>=0)rc=-EUCLEAN;goto out;}
    for(i=0;i<SWAP_GROUPS;i++)if(plan[i]!=swap_group_at[i]||memcmp(w->raw_plan+i*B,w->expected_new+i*B,B)){rc=-EUCLEAN;goto out;}
    rc=rntfs_cache_file_checked_record(mnt->parser,inode->i_generation,w->decoded,future,mapsz,w->a);
    if(rc){if(rc>0)rc=-EUCLEAN;goto out;}
    rc=rntfs_map_direct_span(mnt->parser,future,0,B,&phys,&span);
    if(rc!=1||phys!=swap_ranges[(epoch+1)%2]||span!=SWAP_BYTES){rc=-EUCLEAN;goto out;}
    rc=audit(sb,w,epoch+1,w->expected_new);if(rc)goto out;
    s=(struct typed_choice){.seq=selected.seq+1,.attempt=selected.attempt+1,.old_epoch=epoch,.state=GUARD};
    memset(w->desc,0,DES_BYTES);
    desc_header(w->desc,s.seq,s.attempt,epoch,typed_crc(input,SWAP_BYTES));
    memcpy(OLD(w),w->expected_old,2*B);memcpy(NEW(w),w->raw_plan,2*B);
    memcpy(MAIN_CLEAN(w),swap_guard_clean,B);memcpy(MIRROR_CLEAN(w),swap_guard_clean+B,B);
    memcpy(MAIN_DIRTY(w),w->dirty_guard,B);memcpy(MIRROR_DIRTY(w),w->dirty_guard+B,B);
    s.digest=typed_crc(w->desc,DES_BYTES);
    rc=stabilize(sb,w,&selected);if(rc)goto out;
    at=desc_at(s.attempt);
    for(i=0;i<DES_PAGES;i++){rc=rntfs_write_disk_raw(sb,at+i*B,w->desc+i*B,B);if(rc)goto out;if(!i)swap_pause(13);}
    rc=fence(sb);if(rc)goto out;
    rc=pair(sb,w,&s);if(rc)goto out;
    swap_pause(1);
    rc=guard_write(sb,w,true,true);if(rc)goto out;
    swap_pause(2);
    for(i=0;i<SWAP_BYTES;i+=B){rc=rntfs_write_disk_raw(sb,phys+i,input+i,B);if(rc)goto out;}
    rc=fence(sb);if(rc)goto out;
    swap_pause(3);
    s.state=ACTIVE;s.seq++;
    rc=pair(sb,w,&s);if(rc)goto out;
    swap_pause(4);
    /* No operation can fail between durable ACTIVE and parser publication.
     * Pagecache data stays logically attached to the same inode. A cold
     * folio read under write_lock now consults this exact new parser. */
    memcpy(data->parser,future,mapsz);
    data->typed_epoch=++mnt->typed_epoch;
    a->w=w;a->s=s;a->generation=mnt->typed_epoch;
    mnt->typed_pending=a;w=NULL;a=NULL;
    mod_delayed_work(system_dfl_wq,&mnt->typed_drain_work,msecs_to_jiffies(typed_delay_ms));
    pr_info("TYPED_BUFFERED_ACTIVE attempt=%llu epoch=%llu\n",s.attempt,mnt->typed_epoch);
    rc=0;
out:kvfree(future);kvfree(w);kfree(a);return rc;
}

/* Capture is by logical offset and stable owner identity, not stale LCN.
 * Full coverage directly borrows the immutable batch. A partial batch
 * overlays only captured folios onto the latest committed target bytes.
 * Uncaptured (possibly newer) dirty folios stay in the VM for a later WB.
 * Folio refs/writeback bits held by caller until outcome known. */
static int typed_buffered_commit(struct address_space *mapping,struct rntfs_buffered_batch *b)
{
    struct inode *inode=mapping->host;struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;struct rntfs_file_data *d=inode->i_private;
    size_t i,j,at=0;u64 end=0;u8 *snapshot=NULL;const u8 *input=b->data;
    int rc=-EUCLEAN;
    lockdep_assert_held(&mnt->buffered_wb_lock);
    mutex_lock(&mnt->write_lock);
    if(mnt->write_failed||mnt->redo_closing){rc=-EIO;goto out;}
    if(!mnt->typed_ready||mnt->typed_pin!=inode||!d||!d->write_verified||typed_map(inode,mnt->typed_epoch))goto out;
    if(!b->count||!b->nr||b->count>b->capacity||b->nr>b->member_capacity)goto out;
    for(i=0;i<b->nr;i++){
        const struct rntfs_epoch_member *m=&b->items[i];
        if(m->file_state!=d->parser||m->owner!=inode->i_ino||m->sequence!=inode->i_generation||
           !m->slots||m->slots>RNTFS_BUFFERED_MEMBER_PAGES||at>b->count||m->slots>b->count-at||
           m->len!=m->slots*B||!IS_ALIGNED(m->off,B)||m->off<end||m->off>SWAP_BYTES||m->len>SWAP_BYTES-m->off||
           m->input!=b->data+at*B||m->plan!=b->plan+at)goto out;
        for(j=0;j<m->slots;j++){
            struct folio *f=b->folios[at+j];
            if(!f||f->mapping!=mapping||folio_size(f)!=B||!folio_test_writeback(f)||folio_pos(f)!=m->off+j*B)goto out;
        }
        end=m->off+m->len;at+=m->slots;
    }
    if(at!=b->count)goto out;
    /* Only one ACTIVE epoch; prior HOME+CLEAN before old extent reuse. */
    rc=typed_drain_locked(mnt,"reuse");if(rc)goto out;
    if(b->count!=RNTFS_ARENA_WB_PAGES){
        snapshot=kvmalloc(SWAP_BYTES,GFP_NOFS);if(!snapshot){rc=-ENOMEM;goto out;}
        for(i=0;i<SWAP_BYTES;i+=B){rc=rntfs_read_disk(sb,swap_ranges[mnt->typed_epoch%2]+i,snapshot+i,B);if(rc)goto out;}
        for(i=0;i<b->nr;i++)memcpy(snapshot+b->items[i].off,b->items[i].input,b->items[i].len);
        input=snapshot;
    }
    rc=typed_publish_locked(inode,input);
    if(!rc){
        mnt->buffered_epochs++;mnt->buffered_pages+=b->count;mnt->buffered_members+=b->nr;
        mnt->buffered_max_pages=max_t(u64,mnt->buffered_max_pages,b->count);
        mnt->buffered_max_members=max_t(u64,mnt->buffered_max_members,b->nr);
        pr_info("TYPED_WB epoch=%llu pages=%zu members=%zu\n",mnt->typed_epoch,b->count,b->nr);
    }
out:
    if(rc)rntfs_buffered_error_locked(mnt,mapping,rc);
    mutex_unlock(&mnt->write_lock);kvfree(snapshot);rntfs_buffered_release_batch(b);return rc;
}
static void typed_shutdown(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct inode *pin;
    struct typed_active *a;
    int rc=0;
    if(!mnt->typed_ready)return;
    /* Pre-kill sync has full buffered admission; after its return never
     * schedule new work. VFS shutdown is already exclusive. */
    if(sb->s_root)rc=sync_filesystem(sb);
    mutex_lock(&mnt->write_lock);
    if(rc&&mnt->typed_pin)rntfs_buffered_error_locked(mnt,mnt->typed_pin->i_mapping,rc);
    if(rc)rntfs_latch_write_failed_locked(mnt);
    WRITE_ONCE(mnt->redo_closing,true);
    mutex_unlock(&mnt->write_lock);
    cancel_delayed_work_sync(&mnt->typed_drain_work);
    mutex_lock(&mnt->write_lock);
    if(!mnt->write_failed)rc=typed_drain_locked(mnt,"unmount");else rc=-EIO;
    if(rc)pr_err("TYPED_UNCLEAN_SHUTDOWN=%d\n",rc);
    a=mnt->typed_pending;mnt->typed_pending=NULL;pin=mnt->typed_pin;mnt->typed_pin=NULL;
    mnt->typed_ready=false;
    pr_info("TYPED_SHUTDOWN epoch=%llu wb_epochs=%llu pages=%llu members=%llu errors=%llu fill_reads=%lld\n",
        mnt->typed_epoch,mnt->buffered_epochs,mnt->buffered_pages,mnt->buffered_members,mnt->buffered_errors,
        atomic64_read(&mnt->buffered_fill_reads));
    mutex_unlock(&mnt->write_lock);
    if(a){kvfree(a->w);kfree(a);}if(pin)iput(pin);
}
