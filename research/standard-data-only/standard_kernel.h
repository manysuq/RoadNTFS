/* SPDX-License-Identifier: GPL-2.0-only
 * Explicit synthetic Standard DATA-only. No metadata or decision write.
 * This is not a native LogFile writer, atomic-write model, or recovery mode.
 */
static bool standard_data_only;
module_param(standard_data_only,bool,0400);

struct standard_work {
    struct typed_work work;
    struct ss_rec initial;
    u8 control[CTL_BYTES];
};

/* Initial control bytes are only ever read. The trusted external pin and
 * the native control binding establish the enrollment, not the DATA payload.
 * Refuse every noninitial decision, extra bank, payload, and padding byte.
 */
static int standard_controls(struct super_block *sb,struct standard_work *sw,bool initial)
{
    struct rntfs_sb *mnt=sb->s_fs_info;const struct en_state *enp=mnt->profile;
    struct typed_work *w=&sw->work;
    unsigned h,i;size_t p,slot=16*B;int rc;
    u8 digest[SHA256_DIGEST_SIZE];
    if(initial){
        for(h=0;h<3;h++){
            ss_wire(enp,w->b,h,&sw->initial);
            for(i=0;i<4;i++){
                p=ss_off(enp,h,i)-SWAP_CTL;
                rc=rntfs_read_disk(sb,SWAP_CTL+p,w->a,B);if(rc)return rc;
                if(i<2?memcmp(w->a,w->b,B):!!memchr_inv(w->a,0,B))return -EUCLEAN;
                memcpy(sw->control+p,w->a,B);
            }
        }
        for(i=12;i<JOINT_CONTROL_PAGES;i++){
            p=i*B;
            rc=rntfs_read_disk(sb,SWAP_CTL+p,w->a,B);if(rc)return rc;
            if((p<slot||p>=ALIGN(slot+EN_LEN,B))&&memchr_inv(w->a,0,B))return -EUCLEAN;
            memcpy(sw->control+p,w->a,B);
        }
        if(memchr_inv(sw->control+slot+EN_LEN,0,ALIGN(EN_LEN,B)-EN_LEN))return -EUCLEAN;
        sha256(sw->control+slot,EN_LEN,digest);
        /* en_native_bind already verified the same native FILE. Compare
         * against its exact selected trusted digest rather than a new pin. */
        if(memcmp(digest,mnt->standard_enrollment_pin,sizeof(digest)))return -EKEYREJECTED;
    }else{
        /* Reobserve all control pages, including enrollment and unused WAL. */
        for(p=0;p<CTL_BYTES;p+=B){
            rc=rntfs_read_disk(sb,SWAP_CTL+p,w->a,B);if(rc)return rc;
            if(memcmp(w->a,sw->control+p,B))return -EUCLEAN;
        }
    }
    return 0;
}
static int standard_home(struct super_block *sb,struct standard_work *sw)
{
    struct rntfs_sb *mnt=sb->s_fs_info;const struct en_state *enp=mnt->profile;
    struct typed_work *w=&sw->work;bool clean=false;int rc;
    rc=rntfs_read_disk(sb,0,w->a,sizeof(swap_boot));if(rc)return rc;
    if(memcmp(w->a,swap_boot,sizeof(swap_boot)))return -EUCLEAN;
    rc=rntfs_read_disk(sb,SWAP_CONTROL_GROUP,w->a,B);if(rc)return rc;
    if(memcmp(w->a,swap_control_group,B))return -EUCLEAN;
    rc=home_check(sb,w,swap_initial_groups,swap_initial_groups,false);if(rc)return rc;
    rc=guard_check(sb,w,false,true,&clean);
    return rc?rc:clean?0:-EUCLEAN;
}
/* Do not reset or replay a native log. Require the exact empty mkntfs
 * form; sparse/uninitialized DATA reads zero and cannot pass this check. */
static int standard_empty_log(struct super_block *sb,struct typed_work *w)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct rntfs_info info={};u64 at;int rc;
    rc=rntfs_info(sb,mnt->parser,2,w->a,B,&info);if(rc)return rc;
    if(info.directory||info.reserved[0]||info.size<B||info.size>(16ULL<<20)||info.size%B)return -EOPNOTSUPP;
    for(at=0;at<info.size;at+=B){
        rc=rntfs_file_read(sb,mnt->parser,2,info.sequence,at,w->b,B,w->a,B);
        if(rc!=B)return rc<0?rc:-EIO;
        if(memchr_inv(w->b,0xff,B))return -EOPNOTSUPP;
    }
    return 0;
}
static int standard_mount(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;const struct en_state *enp=mnt->profile;
    struct standard_work *sw;struct typed_work *w;int rc;
    if(!standard_data_only||ownership_cut||joint_s_layout!=2||census_mode!=2||
       !extent_submit||!borrow_folios||sb_rdonly(sb)||bdev_read_only(sb->s_bdev)||
       !mnt->experimental_overwrite||mnt->journal||mnt->redo||mnt->redo_async||
       sb->s_blocksize!=B||PAGE_SIZE!=B||mnt->profile->logical[0]%B||
       bdev_nr_bytes(sb->s_bdev)!=SWAP_VOLUME||
       bdev_logical_block_size(sb->s_bdev)!=512||bdev_physical_block_size(sb->s_bdev)!=B||
       strcmp(sb->s_bdev->bd_disk->disk_name,"vda")||
       !disk_to_dev(sb->s_bdev->bd_disk)->parent||
       strcmp(dev_driver_string(disk_to_dev(sb->s_bdev->bd_disk)->parent),"virtio_blk"))
        return -EOPNOTSUPP;
    sw=kvzalloc(sizeof(*sw),GFP_NOFS);if(!sw)return -ENOMEM;
    mnt->standard_work=sw;w=&sw->work;
    rc=standard_home(sb,sw);if(rc)return rc;
    if(rntfs_native_origin_size()!=sizeof(mnt->fragment))return -EUCLEAN;
    rc=rntfs_native_origin_derive(mnt->parser,SWAP_TARGET,SWAP_TARGET_SEQ,SWAP_RESERVED,SWAP_RESERVED_SEQ,
        swap_group_at,SWAP_GROUPS,swap_initial_groups,w->a,&mnt->fragment);if(rc)return rc;
    if(mnt->fragment.pages[0]!=PS_N||mnt->fragment.pages[1]!=PS_K||
       memcmp(mnt->fragment.logical,mnt->profile->logical,sizeof(mnt->fragment.logical)))return -EUCLEAN;
    rc=rntfs_typed_clean_volume(sb,mnt->parser,w->a);if(rc)return rc;
    rc=standard_empty_log(sb,w);if(rc)return rc;
    rc=standard_controls(sb,sw,true);if(rc)return rc;
    rc=origin_audit(sb,w);if(rc)return rc;
    if(mnt->census_valid!=1)return -EOPNOTSUPP;
    pr_info("STANDARD_MOUNT native_initial=1 log_empty=1 metadata_immutable=1\n");
    return 0;
}
static int standard_setup(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;size_t cap;
    if(!s_window_pages||s_window_pages>EN_MAX_RESERVE_PAGES||PS_K>RNTFS_ARENA_WB_PAGES||
       !mnt->standard_work||mnt->census_valid!=1)return -EOPNOTSUPP;
    cap=min_t(size_t,PS_K,s_window_pages);
    mnt->buffered_work=kvzalloc(struct_size(mnt->buffered_work,data,0),GFP_NOFS);
    mnt->redo_scratch=kmalloc(B,GFP_NOFS);
    mnt->extent_io=kvzalloc(sizeof(*mnt->extent_io),GFP_NOFS);
    if(!mnt->buffered_work||!mnt->redo_scratch||!mnt->extent_io)return -ENOMEM;
    mnt->buffered_work->borrowed=true;
    mnt->buffered_work->capacity=cap;
    mnt->buffered_work->member_capacity=RNTFS_ARENA_WB_MEMBERS;
    mnt->typed_ready=true;mnt->redo_buffered=true;mnt->redo_buffered_full_page=true;
    return 0;
}
static int standard_publish_locked(struct inode *inode,struct rntfs_buffered_batch *batch)
{
    struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct standard_work *sw=mnt->standard_work;
    struct rntfs_file_data *data=inode->i_private;
    struct typed_work *w;size_t i;int rc;
    lockdep_assert_held(&mnt->write_lock);
    if(!sw||!batch->borrowed||batch->tail_valid||mnt->typed_epoch||mnt->typed_pending||
       mnt->ss_serial||mnt->sc_epoch||mnt->sp_crc||mnt->standard_admitted||
       memchr_inv(mnt->range_side,0,RMASK)||mnt->census_valid!=1)return -EUCLEAN;
    w=&sw->work;
    rc=standard_home(sb,sw);if(rc)return rc;
    rc=standard_controls(sb,sw,false);if(rc)return rc;
    rc=origin_audit(sb,w);if(rc)return rc;
    for(i=0;i<batch->count;i++){
        u64 off=folio_pos(batch->folios[i]),p,live=0,left=0;
        if(off%B||off>=mnt->profile->logical[0])return -EUCLEAN;
        p=rphys(mnt,mnt->range_side,off/B);
        rc=rntfs_lab_cached_alloc_piece(mnt->parser,data->parser,off,mnt->profile->logical[0],&live,&left);
        if(rc!=1||p!=live||p==U64_MAX||p%B||p>SWAP_VOLUME-B||left<B)return -EUCLEAN;
        batch->plan[i]=p;
    }
    /* Every owner is unchanged and every output page independently resolved.
     * The only enabled block-write sink checks this exact locked plan. It
     * waits all ordinary completions; no atomic BIO, no private decisions. */
    mnt->standard_admitted=batch;
    rc=wf_data(sb,mnt->range_side,batch);
    mnt->standard_admitted=NULL;
    if(rc)return rc;
    rc=fence(sb);if(rc)return rc;
    return 0;
}
static void standard_shutdown(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct inode *pin;int rc=0;
    if(!mnt->typed_ready)return;
    if(sb->s_root)rc=sync_filesystem(sb);
    mutex_lock(&mnt->write_lock);
    if(rc&&mnt->typed_pin)rntfs_buffered_error_locked(mnt,mnt->typed_pin->i_mapping,rc);
    if(rc)rntfs_latch_write_failed_locked(mnt);
    WRITE_ONCE(mnt->redo_closing,true);
    if(mnt->write_failed)rc=-EIO;
    pin=mnt->typed_pin;mnt->typed_pin=NULL;mnt->typed_ready=false;
    pr_info("STANDARD_SUMMARY rc=%d batches=%llu pages=%llu members=%llu errors=%llu fill_reads=%lld\n",
        rc,mnt->buffered_epochs,mnt->buffered_pages,mnt->buffered_members,mnt->buffered_errors,
        atomic64_read(&mnt->buffered_fill_reads));
    mutex_unlock(&mnt->write_lock);
    if(pin)iput(pin);
}
