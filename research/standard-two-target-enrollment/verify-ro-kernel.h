// SPDX-License-Identifier: GPL-2.0-only
/* Internal report-only callback. No mount option, caller is not wired up.
 * The old direct_lab_rw gate and its capture callback remain unchanged. */
int rntfs_st2_ro_context(void *ctx);
int rntfs_st2_ro_compare(void *ctx,u64 off,const u8 *expected,size_t count);
int rntfs_st2_ro_context(void *ctx)
{
    struct super_block *sb=ctx;
    struct rntfs_sb *mnt;
    if(!sb||!sb->s_bdev||!sb->s_fs_info)
        return 0;
    mnt=sb->s_fs_info;
    lockdep_assert_held(&mnt->write_lock);
    return sb_rdonly(sb)&&bdev_read_only(sb->s_bdev)&&PAGE_SIZE==B&&
        sb->s_blocksize==B&&bdev_nr_bytes(sb->s_bdev)==SWAP_VOLUME&&
        bdev_logical_block_size(sb->s_bdev)==512&&bdev_physical_block_size(sb->s_bdev)==B&&
        !strcmp(sb->s_bdev->bd_disk->disk_name,"vda")&&
        disk_to_dev(sb->s_bdev->bd_disk)->parent&&
        !strcmp(dev_driver_string(disk_to_dev(sb->s_bdev->bd_disk)->parent),"virtio_blk");
}
int rntfs_st2_ro_compare(void *ctx,u64 off,const u8 *expected,size_t count)
{
    if(rntfs_st2_ro_context(ctx)!=1||count!=B)
        return -EUCLEAN;
    return rntfs_compare_native_block(ctx,off,expected,count);
}
