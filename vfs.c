// SPDX-License-Identifier: GPL-2.0-only
/* Minimal VFS bridge. RO by default; opt-in bounded data-only overwrite. */
#include <linux/module.h>
#include <linux/fs.h>
#include <linux/fs_context.h>
#include <linux/fs/super_types.h>
#include <linux/blkdev.h>
#include <linux/bio.h>
#include <linux/buffer_head.h>
#include <linux/slab.h>
#include <linux/uaccess.h>
#include <linux/overflow.h>
#include <linux/pagemap.h>
#include <linux/highmem.h>
#include <linux/stringhash.h>
#include <linux/uio.h>
#include <linux/mutex.h>
#include <linux/sched/signal.h>
#include <linux/resource.h>
#include <linux/timekeeping.h>
#include <linux/rcupdate.h>
#include <linux/unaligned.h>

#define RNTFS_NAME "rustntfs"
#define RNTFS_MAGIC 0x52544e46
#define RNTFS_SCRATCH 4096
#define RNTFS_BATCH (128 * 1024)
#define UPCASE_BYTES 131072
struct rntfs_file_data {
	void *parser;
	u8 *resident;
	size_t compression_unit;
	u8 *compression_scratch;
	u8 *compression_output;
	u64 compression_cached;
	struct mutex compression_lock;
	bool write_verified; /* protected by inode lock */
};
/* Snapshot ownership follows its directory inode (and thus VFS reclaim).
 * A mount-wide budget prevents adversarial directories consuming unbounded
 * memory. Never cache mutable namespaces: only immutable RO mounts.
 */
#define RNTFS_DIR_CACHE_BUDGET (4 * 1024 * 1024)
#define RNTFS_DIR_CACHE_LIMIT 512
struct rntfs_dir_data {
	struct mutex lock;
	void *entries;
	size_t bytes, count;
	bool disabled;
};
struct rntfs_sb {
	void *parser;
	u8 *upcase;
	bool experimental_overwrite;
	bool write_failed;
	void *journal;
	u64 journal_number;
	struct mutex write_lock;
	atomic_long_t dir_cache_bytes;
};
struct rntfs_context {
	bool experimental_overwrite;
	bool experimental_journal;
	bool initialize_journal;
};

struct rntfs_info {
	u64 size;
	u16 sequence;
	u8 directory;
	u8 reserved[5];
};
static_assert(sizeof(struct rntfs_info) == 16);
extern size_t rntfs_compression_unit(const void *);
extern int rntfs_read_compressed(void *, const void *, const void *, u64, u8 *, size_t, u8 *, u8 *, size_t, u64 *);
extern size_t rntfs_state_size(void);
extern int rntfs_open(void *, void *, u64, u8 *, size_t);
extern int rntfs_open_recovery(void *, void *, u64, u8 *, size_t);
extern u64 rntfs_record_count(const void *);
extern int rntfs_mft_listed(const void *);
extern int rntfs_info(void *, const void *, u64, u8 *, size_t, struct rntfs_info *);
extern size_t rntfs_index_workspace_size(void);
extern size_t rntfs_dir_cache_entry_size(void);
extern int rntfs_dir_cache_capacity(void *, const void *, u64, u16, u8 *, u8 *);
extern int rntfs_collect_dir_cache(void *, const void *, u64, u16,
				  const u8 *, u8 *, u8 *, void *, size_t);
extern int rntfs_cached_dir_lookup(void *, const void *, u64, u16,
				  const u8 *, const u8 *, size_t,
				  const void *, size_t, u8 *, u64 *, struct rntfs_info *);
extern int rntfs_cached_dir_iterate(const void *, size_t, u64, void *);

extern int rntfs_index_iterate(void *, const void *, u64, u16, u64, u8 *, u8 *, void *);
extern int rntfs_index_lookup(void *, const void *, u64, u16, const u8 *, const u8 *,
			      size_t, u8 *, u8 *, u8 *, u64 *, struct rntfs_info *);
int rntfs_emit_index(void *ctx, u64 record, const u8 *name, size_t len, u8 directory);
extern int rntfs_file_read(void *, const void *, u64, u16, u64, u8 *, size_t,
			   u8 *, size_t);
extern size_t rntfs_file_state_size(void);
extern int rntfs_cache_file(void *, const void *, u64, u16, u8 *, void *, u8 *);
extern int rntfs_cache_file_checked_record(const void *, u16, const u8 *, void *, u8 *);
extern int rntfs_verify_overwrite(void *, const void *, const void *, u64, u16, u8 *, u8 *);
extern int rntfs_map_direct_read(const void *, const void *, u64, size_t, u64 *);
extern int rntfs_plan_overwrite(const void *, const void *, u64, u64, size_t, u64 *, size_t);
extern size_t rntfs_journal_state_size(void);
extern int rntfs_journal_reserved(void *, const void *, const u8 *, u8 *, u8 *, u8 *);
extern int rntfs_journal_attach(void *, const void *, const u8 *, u8 *, u8 *, u8 *, u8 *, u8 *, void *, u8, u64 *);
extern int rntfs_journal_transact(void *, const void *, const void *, void *, u64, u16, u64, size_t, const u64 *, size_t, const u8 *, u8 *);
extern int rntfs_resident_prepare(void *, const void *, const void *, u64, u16, u64, size_t, const u8 *, u8 *, u64 *);
extern int rntfs_resident_commit(void *, const void *, void *, u64, u16, u64, size_t, const u8 *, const u64 *, u8 *);
extern int rntfs_create_prepare(void *, const void *, const void *, const u8 *, u64, u16, const u8 *, size_t, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_create_commit(void *, const void *, void *, u64, u16, u64, u16, const u8 *, const u64 *, u8 *);
extern int rntfs_resize_prepare(void *, const void *, const void *, u64, u16, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_resize_commit(void *, const void *, void *, u64, u16, u64, u16, u64, u64, size_t, const u8 *, const u64 *, u8 *);
extern int rntfs_resident_resize_cache(void *, u64);
extern size_t rntfs_journal_workspace_size(void);
extern int rntfs_file_allocated_blocks(const void *, u64 *);
extern int rntfs_alloc_prepare(void *, const void *, const void *, u64, u16, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_alloc_commit(void *, const void *, void *, u64, u16, u64, u16, u64, u64, size_t, const u8 *, const u64 *, u8 *);
extern int rntfs_alloc_refresh(void *, const void *, void *, u64, u16, u64, u64, u8 *, u8 *);
extern int rntfs_grow_prepare(void *, const void *, const void *, u64, u16, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_grow_commit(void *, const void *, void *, u64, u16, u64, u16, u64, u64, size_t, const u8 *, const u64 *, u8 *);
extern int rntfs_free_prepare(void *, const void *, const void *, u64, u16, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_free_commit(void *, const void *, void *, u64, u16, u64, u16, const u8 *, const u64 *, u8 *);
extern int rntfs_free_refresh(void *, const void *, void *, u64, u16, u8 *, u8 *);
extern int rntfs_two_prepare(void *, const void *, const void *, u64, u16, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_two_commit(void *, const void *, void *, u64, u16, u64, u16, u64, u64, size_t, const u8 *, const u64 *, u8 *);
extern int rntfs_two_refresh(void *, const void *, void *, u64, u16, u64, u64, u64, u8 *, u8 *);
extern int rntfs_mapped_prepare(void *, const void *, const void *, u64, u16, size_t, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_mapped_commit(void *, const void *, void *, u64, u16, u64, u16, size_t, u64, u64, size_t, const u8 *, const u64 *, u8 *);
extern int rntfs_mapped_refresh(void *, const void *, void *, u64, u16, size_t, u64, const u64 *, u8 *, u8 *);
extern int rntfs_many_prepare(void *, const void *, const void *, u64, u16, size_t, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_many_commit(void *, const void *, void *, u64, u16, u64, u16, size_t, u64, u64, size_t, const u8 *, const u64 *, u8 *);


int rntfs_write_disk_raw(void *, u64, const u8 *, size_t);
int rntfs_flush_disk(void *);
extern int rntfs_cached_read(void *, const void *, const void *, const u8 *, u64, u8 *, size_t);
extern void rntfs_cached_prefetch(void *, const void *, u64, size_t);
void rntfs_readahead_disk(void *, u64, size_t);
int rntfs_read_disk_bulk(void *, u64, u8 *, size_t);
extern int rntfs_validate_upcase(const u8 *, size_t);
extern int rntfs_fold_name(const u8 *, const u8 *, size_t, u16 *);
extern int rntfs_name_equal(const u8 *, const u8 *, size_t, const u8 *, size_t);
int rntfs_read_disk(void *ctx, u64 off, u8 *dst, size_t count);
int rntfs_read_disk_window(void *, u64, u8 *, size_t, size_t);

/* Called only by the synchronous parser in process context. No user pointer
 * crosses this interface. The block buffer always stays referenced during copy. */
int rntfs_read_disk(void *ctx, u64 off, u8 *dst, size_t count)
{
	struct super_block *sb = ctx;
	u64 end;
	u64 limit = bdev_nr_bytes(sb->s_bdev);
	if (check_add_overflow(off, (u64)count, &end) || end > limit)
		return -EIO;
	while (count) {
		sector_t block = off >> sb->s_blocksize_bits;
		size_t inner = off & (sb->s_blocksize - 1);
		size_t n = min_t(size_t, count, sb->s_blocksize - inner);
		struct buffer_head *bh = sb_bread(sb, block);
		if (!bh)
			return -EIO;
		memcpy(dst, bh->b_data + inner, n);
		brelse(bh);
		dst += n;
		count -= n;
		off += n;
	}
	return 0;
}

/*
 * MFT records are often clustered physically. When the requested record's
 * buffer is cold, queue a bounded adjacent window under a block plug, then
 * wait only for the requested block. A hot buffer performs no speculative
 * work. Rust proves a contiguous run and initialized-window bounds.
 */
int rntfs_read_disk_window(void *ctx, u64 off, u8 *dst, size_t count, size_t window)
{
	struct super_block *sb = ctx;
	u64 end;
	sector_t block, last;
	size_t inner;
	struct buffer_head *bh;
	struct blk_plug plug;
	int rc;

	if (!count || window < count || window > 32 * 1024 ||
	    check_add_overflow(off, (u64)window, &end) ||
	    end > bdev_nr_bytes(sb->s_bdev))
		return -EIO;
	inner = off & (sb->s_blocksize - 1);
	if (count > sb->s_blocksize - inner)
		return rntfs_read_disk(ctx, off, dst, count);
	block = off >> sb->s_blocksize_bits;
	bh = sb_getblk(sb, block);
	if (!bh)
		return -EIO;
	if (!buffer_uptodate(bh)) {
		last = (end - 1) >> sb->s_blocksize_bits;
		blk_start_plug(&plug);
		for (; block <= last; block++)
			sb_breadahead(sb, block);
		blk_finish_plug(&plug);
	}
	rc = bh_read(bh, 0);
	/* bh_read returns +1 for an already uptodate buffer. */
	if (rc >= 0)
		memcpy(dst, bh->b_data + inner, count);
	brelse(bh);
	return rc < 0 ? -EIO : 0;
}

/*
 * Large, naturally aligned file-data reads are into a contiguous C kmalloc
 * buffer. The kernel's bdev_rw_virt submits a batched READ bio, avoiding one
 * buffer-head wait per sector. Unaligned tails use the checked buffer path.
 * Only the file-data cache calls this entry point; never user pointers.
 */
int rntfs_read_disk_bulk(void *ctx, u64 off, u8 *dst, size_t count)
{
	struct super_block *sb = ctx;
	u64 end;
	unsigned int align = bdev_logical_block_size(sb->s_bdev);
	if (check_add_overflow(off, (u64)count, &end) ||
	    end > bdev_nr_bytes(sb->s_bdev))
		return -EIO;
	if (count < RNTFS_SCRATCH || count > RNTFS_BATCH ||
	    !IS_ALIGNED(off, align) || !IS_ALIGNED(count, align) ||
	    !IS_ALIGNED((unsigned long)dst, align) || is_vmalloc_addr(dst))
		return rntfs_read_disk(ctx, off, dst, count);
	return bdev_rw_virt(sb->s_bdev, off >> 9, dst, count, REQ_OP_READ);
}

/* Kick the block-buffer cache ahead of the synchronous folio fill. The
 * Rust extent mapper supplies only validated, physical, initialized ranges. */
void rntfs_readahead_disk(void *ctx, u64 off, size_t count)
{
	struct super_block *sb = ctx;
	u64 end;
	sector_t block, last;
	if (!count || check_add_overflow(off, (u64)count, &end) ||
	    end > bdev_nr_bytes(sb->s_bdev))
		return;
	block = off >> sb->s_blocksize_bits;
	last = (end - 1) >> sb->s_blocksize_bits;
	for (; block <= last; block++)
		sb_breadahead(sb, block);
}

static const struct inode_operations rntfs_dir_iops, rntfs_file_iops;
static const struct file_operations rntfs_dir_fops, rntfs_file_fops;
static const struct address_space_operations rntfs_aops;

static int rntfs_d_hash(const struct dentry *parent, struct qstr *name)
{
	const struct rntfs_sb *info = parent->d_sb->s_fs_info;
	u16 folded[255];
	unsigned int i;
	int n;

	/* All ASCII bytes are one UTF-16 word. Use the validated volume
	 * table and identical word representation as the Rust slow path. */
	if (name->len <= ARRAY_SIZE(folded)) {
		for (i = 0; i < name->len; i++) {
			u8 ch = name->name[i];
			if (ch >= 128)
				goto utf16;
			folded[i] = get_unaligned_le16(info->upcase + 2 * ch);
		}
		n = name->len;
		goto hash;
	}
utf16:
	n = rntfs_fold_name(info->upcase, name->name, name->len, folded);
	if (n < 0)
		return n;
hash:
	name->hash = full_name_hash(parent, (const char *)folded, n * sizeof(u16));
	return 0;
}
static int rntfs_d_compare(const struct dentry *parent, unsigned int len,
			   const char *name, const struct qstr *target)
{
	const struct rntfs_sb *info = parent->d_sb->s_fs_info;
	unsigned int i;

	/* Equal byte lengths permit the ASCII comparison. Non-ASCII names
	 * may have different UTF-8 byte lengths but the same folded words;
	 * always fall back rather than rejecting those based on byte length. */
	if (len == target->len) {
		for (i = 0; i < len; i++) {
			u8 a = name[i], b = target->name[i];
			if (a >= 128 || b >= 128)
				goto utf16;
			if (a != b &&
			    get_unaligned_le16(info->upcase + 2 * a) !=
			    get_unaligned_le16(info->upcase + 2 * b))
				return 1;
		}
		return 0;
	}
utf16:
	return rntfs_name_equal(info->upcase, (const u8 *)name, len,
				 target->name, target->len) == 1 ? 0 : 1;
}
static const struct dentry_operations rntfs_dops = {
	.d_hash = rntfs_d_hash,
	.d_compare = rntfs_d_compare,
};

static void rntfs_free_file(struct rntfs_file_data *data)
{
	if (data) {
		kvfree(data->compression_scratch);
		kvfree(data->compression_output);
		kfree(data->resident);
		kfree(data->parser);
		kfree(data);
	}
}

static int rntfs_init_file(struct inode *inode, const struct rntfs_info *info,
			   const u8 *checked_record)
{
	struct super_block *sb = inode->i_sb;
	const struct rntfs_sb *mount = sb->s_fs_info;
	size_t size = rntfs_file_state_size();
	struct rntfs_file_data *data = NULL;
	u8 *scratch = NULL;
	u64 blocks;
	int rc = -ENOMEM;
	if (!size || size > 4096)
		return -EINVAL;
	data = kzalloc(sizeof(*data), GFP_NOFS);
	if (!checked_record)
		scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!data || (!checked_record && !scratch))
		goto fail;
	data->parser = kzalloc(size, GFP_NOFS);
	data->resident = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!data->parser || !data->resident)
		goto fail;
	if (checked_record) {
		rc = rntfs_cache_file_checked_record(mount->parser, info->sequence,
						    checked_record, data->parser, data->resident);
		if (rc == -EOPNOTSUPP) {
			scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
			if (!scratch) { rc = -ENOMEM; goto fail; }
			rc = rntfs_cache_file(sb, mount->parser, inode->i_ino, info->sequence,
					      scratch, data->parser, data->resident);
		}
	} else
		rc = rntfs_cache_file(sb, mount->parser, inode->i_ino, info->sequence,
				      scratch, data->parser, data->resident);
	if (rc < 0)
		goto fail;
	if (!rc) {
		kfree(data->resident);
		data->resident = NULL;
	}
	data->compression_unit = rntfs_compression_unit(data->parser);
	if (data->compression_unit) {
		if (data->compression_unit > 65536) {
			rc = -EIO;
			goto fail;
		}
		data->compression_scratch = kvmalloc(data->compression_unit, GFP_NOFS);
		data->compression_output = kvmalloc(data->compression_unit, GFP_NOFS);
		if (!data->compression_scratch || !data->compression_output) {
			rc = -ENOMEM;
			goto fail;
		}
		data->compression_cached = U64_MAX;
		mutex_init(&data->compression_lock);
	}
	rc = rntfs_file_allocated_blocks(data->parser, &blocks);
	if (rc)
		goto fail;
	inode->i_blocks = blocks;
	inode->i_private = data;
	kfree(scratch);
	return 0;
fail:
	rntfs_free_file(data);
	kfree(scratch);
	return rc;
}

static struct inode *rntfs_iget(struct super_block *sb, u64 number,
			       const struct rntfs_info *info, const u8 *checked_record)
{
	struct inode *inode = iget_locked(sb, number);
	if (!inode)
		return ERR_PTR(-ENOMEM);
	if (!(inode_state_read_once(inode) & I_NEW)) {
		if (inode->i_generation != info->sequence) {
			iput(inode);
			return ERR_PTR(-ESTALE);
		}
		return inode;
	}
	inode_init_owner(&nop_mnt_idmap, inode, NULL,
			 info->directory ? S_IFDIR | (((struct rntfs_sb *)sb->s_fs_info)->journal ? 0755 : 0555) :
			 S_IFREG | (((struct rntfs_sb *)sb->s_fs_info)->experimental_overwrite ? 0644 : 0444));
	inode->i_generation = info->sequence;
	i_size_write(inode, info->size);
	inode->i_blocks = DIV_ROUND_UP_ULL(info->size, 512);
	simple_inode_init_ts(inode);
	if (info->directory) {
		struct rntfs_dir_data *data = NULL;
		if (sb_rdonly(sb))
			data = kzalloc(sizeof(*data), GFP_NOFS);
		if (data) {
			mutex_init(&data->lock);
			inode->i_private = data;
		}
		set_nlink(inode, 2);
		inode->i_op = &rntfs_dir_iops;
		inode->i_fop = &rntfs_dir_fops;
	} else {
		int rc = rntfs_init_file(inode, info, checked_record);
		if (rc) {
			iget_failed(inode);
			return ERR_PTR(rc);
		}
		set_nlink(inode, 1);
		inode->i_op = &rntfs_file_iops;
		inode->i_fop = &rntfs_file_fops;
		inode->i_mapping->a_ops = &rntfs_aops;
		/* Read-only data can use larger page-cache folios. The direct
		 * mapper and checked partial/sparse fallback already handle
		 * an arbitrary folio length; cap at 64 KiB on 4 KiB systems.
		 * Leave mutable data/mappings at order zero. */
		if (sb_rdonly(sb) && !((struct rntfs_file_data *)inode->i_private)->resident &&
		    !((struct rntfs_file_data *)inode->i_private)->compression_unit)
			mapping_set_folio_order_range(inode->i_mapping, 0,
						     min_t(unsigned int, MAX_PAGECACHE_ORDER, 4));
	}
	unlock_new_inode(inode);
	return inode;
}

/*
 * Lazy complete snapshot, no eager whole-tree crawl at mount. Cache failure
 * (OOM, unsupported/huge tree, malformed out-of-path node) falls back to the
 * original checked traversal, so it cannot make an invalid lookup valid.
 * Entry count/name bounds are checked in Rust; C owns publication and lifetime.
 */
static struct rntfs_dir_data *rntfs_get_dir_cache(struct inode *parent)
{
	struct super_block *sb = parent->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct rntfs_dir_data *data = parent->i_private;
	size_t entry_size = rntfs_dir_cache_entry_size();
	size_t work_size = rntfs_index_workspace_size(), bytes = 0;
	u8 *scratch = NULL, *work = NULL;
	void *entries = NULL;
	bool reserved = false;
	int capacity, count;

	if (!data || !sb_rdonly(sb) || mnt->experimental_overwrite)
		return NULL;
	if (smp_load_acquire(&data->entries))
		return data;
	if (READ_ONCE(data->disabled))
		return NULL;
	mutex_lock(&data->lock);
	if (data->entries || data->disabled)
		goto out;
	if (!entry_size || entry_size > 1024 || !work_size || work_size > 65536) {
		WRITE_ONCE(data->disabled, true);
		goto out;
	}
	scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	work = kvmalloc(work_size, GFP_NOFS);
	if (!scratch || !work)
		goto out;
	capacity = rntfs_dir_cache_capacity(sb, mnt->parser, parent->i_ino,
					   parent->i_generation, scratch, work);
	if (capacity <= 0 || capacity > RNTFS_DIR_CACHE_LIMIT ||
	    check_mul_overflow(entry_size, (size_t)capacity, &bytes)) {
		WRITE_ONCE(data->disabled, true);
		goto out;
	}
	if (atomic_long_add_return(bytes, &mnt->dir_cache_bytes) >
	    RNTFS_DIR_CACHE_BUDGET) {
		atomic_long_sub(bytes, &mnt->dir_cache_bytes);
		goto out;
	}
	reserved = true;
	entries = kvcalloc(capacity, entry_size, GFP_NOFS);
	if (!entries)
		goto out;
	count = rntfs_collect_dir_cache(sb, mnt->parser, parent->i_ino,
					parent->i_generation, mnt->upcase,
					scratch, work, entries, capacity);
	if (count < 0 || count > capacity) {
		WRITE_ONCE(data->disabled, true);
		goto out;
	}
	data->count = count;
	data->bytes = bytes;
	/* Immutable until evict_inode(); readers have an inode reference. */
	smp_store_release(&data->entries, entries);
	entries = NULL;
	reserved = false;
out:
	if (reserved)
		atomic_long_sub(bytes, &mnt->dir_cache_bytes);
	kvfree(entries);
	kvfree(work);
	kfree(scratch);
	mutex_unlock(&data->lock);
	return smp_load_acquire(&data->entries) ? data : NULL;
}

static struct dentry *rntfs_lookup(struct inode *parent, struct dentry *dentry,
				  unsigned int flags)
{
	struct super_block *sb = parent->i_sb;
	struct rntfs_sb *mount = sb->s_fs_info;
	u8 *dir_record = NULL, *file_record = NULL, *workspace = NULL;
	struct rntfs_dir_data *cached;
	u64 selected = 0;
	struct inode *inode = NULL;
	struct rntfs_info selected_info = {};
	size_t work_size = rntfs_index_workspace_size();
	int rc = -ENOMEM;
	bool locked = false;
	if (!dentry->d_name.len || dentry->d_name.len > 255)
		return ERR_PTR(-ENAMETOOLONG);
	if (work_size > 65536 || !work_size)
		return ERR_PTR(-EINVAL);
	file_record = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!file_record)
		goto out;
	if (mount->journal) {
		mutex_lock(&mount->write_lock);
		locked = true;
		if (mount->write_failed) { rc = -EIO; goto out; }
	}
	cached = rntfs_get_dir_cache(parent);
	if (cached) {
		rc = rntfs_cached_dir_lookup(sb, mount->parser, parent->i_ino,
					     parent->i_generation, mount->upcase,
					     dentry->d_name.name, dentry->d_name.len,
					     cached->entries, cached->count, file_record,
					     &selected, &selected_info);
		/* Listed data needs the full lookup resolver, not cached info(). */
		if (rc == -EOPNOTSUPP)
			cached = NULL;
	}
	if (!cached) {
		dir_record = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
		workspace = kvmalloc(work_size, GFP_NOFS);
		if (!dir_record || !workspace)
			goto out;
		rc = rntfs_index_lookup(sb, mount->parser, parent->i_ino,
					parent->i_generation, mount->upcase,
					dentry->d_name.name, dentry->d_name.len,
					dir_record, file_record, workspace,
					&selected, &selected_info);
	}
	if (rc == 1 && mount->journal_number != selected)
		inode = rntfs_iget(sb, selected, &selected_info,
				    sb_rdonly(sb) && !mount->experimental_overwrite ? file_record : NULL);
out:
	if (locked)
		mutex_unlock(&mount->write_lock);
	kvfree(workspace);
	kfree(dir_record);
	kfree(file_record);
	if (rc < 0)
		return ERR_PTR(rc);
	if (IS_ERR(inode))
		return ERR_CAST(inode);
	return d_splice_alias(inode, dentry);
}

/* Rust walks the checked B-tree, calling this with one validated UTF-8 name
 * at a time. A full getdents buffer is normal and retains its exact cookie. */
struct rntfs_emit_context { struct dir_context *ctx; u64 hidden; };
int rntfs_emit_index(void *context, u64 record, const u8 *name, size_t len, u8 directory)
{
	struct rntfs_emit_context *emit = context;
	struct dir_context *ctx = emit->ctx;
	if (record == emit->hidden) {
		ctx->pos++;
		return 1;
	}
	if (len > 255 || !len)
		return -EIO;
	if (!dir_emit(ctx, name, len, record, directory ? DT_DIR : DT_REG))
		return 0;
	ctx->pos++;
	return 1;
}

static int rntfs_iterate(struct file *file, struct dir_context *ctx)
{
	struct inode *parent = file_inode(file);
	struct super_block *sb = parent->i_sb;
	struct rntfs_sb *mount = sb->s_fs_info;
	u8 *dir_record, *workspace;
	struct rntfs_dir_data *cached;
	size_t work_size = rntfs_index_workspace_size();
	struct rntfs_emit_context emit = { ctx, mount->journal_number };
	int rc = -ENOMEM;
	if (!dir_emit_dots(file, ctx))
		return 0;
	if (work_size > 65536 || !work_size || ctx->pos < 2)
		return -EINVAL;
	cached = rntfs_get_dir_cache(parent);
	if (cached)
		return rntfs_cached_dir_iterate(cached->entries, cached->count,
						ctx->pos - 2, &emit);
	dir_record = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	workspace = kvmalloc(work_size, GFP_NOFS);
	if (dir_record && workspace) {
		if (mount->journal)
			mutex_lock(&mount->write_lock);
		if (mount->journal && mount->write_failed)
			rc = -EIO;
		else
			rc = rntfs_index_iterate(sb, mount->parser, parent->i_ino, parent->i_generation,
						 ctx->pos - 2, dir_record, workspace, &emit);
		if (mount->journal)
			mutex_unlock(&mount->write_lock);
	}
	kfree(dir_record);
	kvfree(workspace);
	return rc;
}

/*
 * The address-space entry points retain Linux's page cache. Each folio
 * receives synchronous checked reads via Rust, including zero tail at EOF.
 * We never hold a kmap_local mapping across block I/O: copy after it returns.
 */
static int rntfs_fill_folio(struct folio *folio, u8 *buffer)
{
	struct inode *inode = folio->mapping->host;
	struct super_block *sb = inode->i_sb;
	const struct rntfs_sb *mount = sb->s_fs_info;
	struct rntfs_file_data *data = inode->i_private;
	u64 base = folio_pos(folio);
	size_t offset = 0, size = folio_size(folio);
	int rc = 0;
	while (offset < size) {
		size_t n = min_t(size_t, size - offset, RNTFS_SCRATCH);
		u64 pos;
		if (check_add_overflow(base, (u64)offset, &pos)) {
			rc = -EIO;
			break;
		}
		if (data->compression_unit) {
			mutex_lock(&data->compression_lock);
			rc = rntfs_read_compressed(sb, mount->parser, data->parser,
					pos, buffer, n, data->compression_scratch,
					data->compression_output, data->compression_unit,
					&data->compression_cached);
			mutex_unlock(&data->compression_lock);
		} else {
			rc = rntfs_cached_read(sb, mount->parser, data->parser,
					data->resident, pos, buffer, n);
		}
		if (rc < 0)
			break;
		if (rc > n) {
			rc = -EIO;
			break;
		}
		memset(buffer + rc, 0, n - rc);
		memcpy_to_folio(folio, offset, buffer, n);
		offset += n;
		rc = 0;
	}
	if (!rc)
		folio_mark_uptodate(folio);
	folio_unlock(folio);
	return rc;
}

/*
 * Avoid copying allocated, initialized file data through an intermediate
 * kmalloc buffer when the Rust mapping proves a contiguous aligned span.
 * Read directly into locked pagecache folios; sparse/EOF/fragment boundaries
 * use the existing checked reader. BIO completion owns no Rust pointer.
 */
static bool rntfs_folio_phys(struct folio *folio, u64 *phys)
{
	struct inode *inode = folio->mapping->host;
	struct super_block *sb = inode->i_sb;
	const struct rntfs_sb *mnt = sb->s_fs_info;
	const struct rntfs_file_data *data = inode->i_private;
	size_t len = folio_size(folio);
	u64 end;
	unsigned int align = bdev_logical_block_size(sb->s_bdev);
	return rntfs_map_direct_read(mnt->parser, data->parser, folio_pos(folio), len, phys) == 1 &&
	       IS_ALIGNED(*phys, align) && IS_ALIGNED(len, align) &&
	       !check_add_overflow(*phys, (u64)len, &end) &&
	       end <= bdev_nr_bytes(sb->s_bdev);
}

static int rntfs_read_folio(struct file *file, struct folio *folio)
{
	struct super_block *sb = folio->mapping->host->i_sb;
	struct bio *bio;
	u64 phys;
	u8 *scratch;
	int rc;
	if (rntfs_folio_phys(folio, &phys)) {
		bio = bio_alloc(sb->s_bdev, folio_nr_pages(folio), REQ_OP_READ, GFP_NOFS);
		if (bio) {
			bio->bi_iter.bi_sector = phys >> 9;
			if (bio_add_folio(bio, folio, folio_size(folio), 0)) {
				rc = submit_bio_wait(bio);
				bio_put(bio);
				if (!rc)
					folio_mark_uptodate(folio);
				folio_unlock(folio);
				return rc;
			}
			bio_put(bio);
		}
	}
	scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!scratch) {
		folio_unlock(folio);
		return -ENOMEM;
	}
	rc = rntfs_fill_folio(folio, scratch);
	kfree(scratch);
	return rc;
}

#define RNTFS_READ_BATCH (512 * 1024)
#define RNTFS_READ_VECS (RNTFS_READ_BATCH / PAGE_SIZE)
static_assert(RNTFS_READ_VECS >= 1);
/*
 * Each bvec covers complete locked folios, never sub-folio writes. A
 * merged bvec can contain several folios; folio_iter visits all of them.
 * Page-cache teardown waits for locked folios; the completion doesn't
 * retain Rust/superblock/inode state. RCU drains the post-unlock tail
 * before module text is released at exit.
 */
static void rntfs_read_end_io(struct bio *bio)
{
	struct folio_iter fi;
	bool success = !bio->bi_status;

	rcu_read_lock();
	bio_for_each_folio_all(fi, bio)
		folio_end_read(fi.folio, success);
	bio_put(bio);
	rcu_read_unlock();
}

static void rntfs_finish_read(struct bio *bio)
{
	bio->bi_end_io = rntfs_read_end_io;
	submit_bio(bio);
}

static void rntfs_readahead(struct readahead_control *rac)
{
	struct super_block *sb = rac->mapping->host->i_sb;
	struct folio *folio;
	struct bio *bio = NULL;
	u8 *scratch = NULL;
	size_t bytes = 0;
	unsigned int n = 0;
	u64 prev_end = 0, phys, end;

	while ((folio = readahead_folio(rac)) != NULL) {
		size_t len = folio_size(folio);
		bool direct = rntfs_folio_phys(folio, &phys) &&
			!check_add_overflow(phys, (u64)len, &end);
		if (bio && (!direct || phys != prev_end || n == RNTFS_READ_VECS ||
			    len > RNTFS_READ_BATCH - bytes)) {
			rntfs_finish_read(bio);
			bio = NULL;
			n = 0;
			bytes = 0;
		}
		if (direct) {
			if (!bio) {
				bio = bio_alloc(sb->s_bdev, RNTFS_READ_VECS, REQ_OP_READ | REQ_RAHEAD, GFP_NOFS);
				if (bio)
					bio->bi_iter.bi_sector = phys >> 9;
			}
			if (bio && bio_add_folio(bio, folio, len, 0)) {
				n++;
				prev_end = end;
				bytes += len;
				continue;
			}
			/* A queue limit can prevent adding another segment. Keep
			 * already queued folios, then fill this folio separately. */
			if (bio) {
				if (n)
					rntfs_finish_read(bio);
				else
					bio_put(bio);
				bio = NULL;
				n = 0;
				bytes = 0;
			}
		}
		if (!scratch)
			scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
		if (scratch)
			rntfs_fill_folio(folio, scratch);
		else
			folio_unlock(folio);
	}
	if (bio)
		rntfs_finish_read(bio);
	kfree(scratch);
}

/*
 * Write-through, one verified allocated 4 KiB block at a time. Buffer heads
 * keep the block-device cache coherent with the unaligned reader. No NTFS
 * metadata, allocation, file size, timestamps or journal updates.
 *
 * The mount and inode locks serialize writers. Any device I/O failure latches
 * the mount into a no-more-writes state; users must unmount/inspect. A power
 * loss can tear a multi-block overwrite: this is NOT a transaction.
 */
static int rntfs_write_block(struct super_block *sb, u64 off, size_t inner,
			     const u8 *src, size_t count)
{
	struct buffer_head *bh;
	u64 end;
	int rc;
	if (!count || inner >= RNTFS_SCRATCH || count > RNTFS_SCRATCH - inner ||
	    sb_rdonly(sb) || bdev_read_only(sb->s_bdev) ||
	    sb->s_blocksize != RNTFS_SCRATCH || !IS_ALIGNED(off, RNTFS_SCRATCH) ||
	    check_add_overflow(off, (u64)RNTFS_SCRATCH, &end) ||
	    end > bdev_nr_bytes(sb->s_bdev))
		return -EIO;
	/* Partial updates preserve untouched bytes from the same verified block. */
	bh = count == RNTFS_SCRATCH ? sb_getblk(sb, off >> sb->s_blocksize_bits) :
					     sb_bread(sb, off >> sb->s_blocksize_bits);
	if (!bh)
		return -ENOMEM;
	lock_buffer(bh);
	if (buffer_dirty(bh) || (count != RNTFS_SCRATCH && !buffer_uptodate(bh))) {
		unlock_buffer(bh);
		brelse(bh);
		return -EIO;
	}
	memcpy(bh->b_data + inner, src, count);
	set_buffer_uptodate(bh);
	mark_buffer_dirty(bh);
	unlock_buffer(bh);
	rc = sync_dirty_buffer(bh);
	if (rc) {
		lock_buffer(bh);
		clear_buffer_uptodate(bh);
		unlock_buffer(bh);
	}
	brelse(bh);
	return rc;
}

int rntfs_write_disk_raw(void *ctx, u64 off, const u8 *src, size_t len)
{
	struct super_block *sb = ctx;
	const struct rntfs_sb *mnt = sb->s_fs_info;
	if (!mnt || !mnt->experimental_overwrite || len != RNTFS_SCRATCH)
		return -EROFS;
	return rntfs_write_block(sb, off, 0, src, len);
}

int rntfs_flush_disk(void *ctx)
{
	struct super_block *sb = ctx;
	if (sb_rdonly(sb))
		return -EROFS;
	return blkdev_issue_flush(sb->s_bdev);
}

#define RNTFS_MAX_RESIDENT_SIZE 512
#define RNTFS_MAX_ALLOCATION_SIZE 4096
#define RNTFS_ALLOCATION_BLOCKS 5
#define RNTFS_GROW_BLOCKS 4
#define RNTFS_FREE_BLOCKS 5
#define RNTFS_TWO_BLOCKS 6
#define RNTFS_MAX_TWO_SIZE 8192
#define RNTFS_MAX_MAPPED_SIZE 16384
#define RNTFS_MAX_MAPPED_CLUSTERS 4
#define RNTFS_MAX_MAPPED_BLOCKS 7
#define RNTFS_MAX_MANY_BLOCKS 8

static int rntfs_time100ns(u64 *out)
{
	struct timespec64 now;
	s64 seconds;
	ktime_get_real_ts64(&now);
	if (now.tv_sec < -11644473600LL ||
	    check_add_overflow((s64)now.tv_sec, 11644473600LL, &seconds) ||
	    check_mul_overflow((u64)seconds, 10000000ULL, out) ||
	    check_add_overflow(*out, (u64)now.tv_nsec / 100, out))
		return -EOVERFLOW;
	return 0;
}

/* One bounded new cluster. Both locks are
 * held, mmap/splice refused in journal mode. All scratch is allocated
 * before the durable transaction; refresh checked mapping without OOM or
 * publish until commit. On any ambiguous failure latch reads/writes off. */
static int rntfs_alloc_locked(struct inode *inode, u64 new_size, u64 off,
			     const u8 *input, size_t count)
{
	struct super_block *sb = inode->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct rntfs_file_data *data = inode->i_private;
	struct address_space *mapping = inode->i_mapping;
	u64 parent, plan[RNTFS_ALLOCATION_BLOCKS], time100ns;
	u16 parent_seq;
	u8 *blocks = NULL, *scratch = NULL;
	int rc;
	if (!mnt->journal || !data || !data->resident || data->compression_unit ||
	    i_size_read(inode) > RNTFS_MAX_RESIDENT_SIZE ||
	    new_size <= RNTFS_MAX_RESIDENT_SIZE || new_size > RNTFS_MAX_ALLOCATION_SIZE ||
	    off > new_size || count > new_size - off)
		return -EOPNOTSUPP;
	rc = rntfs_time100ns(&time100ns);
	if (rc)
		return rc;
	blocks = kvmalloc(RNTFS_ALLOCATION_BLOCKS * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!blocks || !scratch) { rc = -ENOMEM; goto out; }
	rc = rntfs_alloc_prepare(sb, mnt->parser, mnt->journal, inode->i_ino,
				 inode->i_generation, new_size, off, count, input,
				 time100ns, blocks, scratch, &parent, &parent_seq, plan);
	if (rc)
		goto out;
	filemap_invalidate_lock(mapping);
	rc = filemap_write_and_wait(mapping);
	if (!rc)
		rc = invalidate_inode_pages2(mapping);
	if (rc)
		goto cache_unlock;
	rc = rntfs_alloc_commit(sb, mnt->parser, mnt->journal, inode->i_ino,
				inode->i_generation, parent, parent_seq, new_size, off,
				count, blocks, plan, scratch);
	if (!rc)
		rc = rntfs_alloc_refresh(sb, mnt->parser, data->parser, inode->i_ino,
					 inode->i_generation, new_size, plan[1], scratch, data->resident);
	if (rc) {
		WRITE_ONCE(mnt->write_failed, true);
		mapping_set_error(mapping, rc);
		goto cache_unlock;
	}
	kfree(data->resident);
	data->resident = NULL;
	data->write_verified = false;
	i_size_write(inode, new_size);
	inode->i_blocks = RNTFS_SCRATCH / 512;
cache_unlock:
	filemap_invalidate_unlock(mapping);
out:
	kvfree(blocks);
	kfree(scratch);
	return rc;
}

/* Existing one-cluster resize, no new allocation/free; retain mapping
 * on positive-size shrink. Preallocate all buffers before commit. */
static int rntfs_grow_one_locked(struct inode *inode, u64 new_size, u64 off,
				const u8 *input, size_t count)
{
	struct super_block *sb = inode->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct rntfs_file_data *data = inode->i_private;
	struct address_space *mapping = inode->i_mapping;
	u64 parent, plan[RNTFS_GROW_BLOCKS], time100ns, old_size = i_size_read(inode);
	u16 parent_seq;
	u8 *blocks = NULL, *scratch = NULL, *inline_buf = NULL;
	int rc;
	if (!mnt->journal || !data || data->resident || data->compression_unit ||
	    !old_size || old_size > RNTFS_MAX_ALLOCATION_SIZE ||
	    !new_size || new_size > RNTFS_MAX_ALLOCATION_SIZE ||
	    off > new_size || count > new_size - off)
		return -EOPNOTSUPP;
	if (new_size == old_size && !count)
		return 0;
	rc = rntfs_time100ns(&time100ns);
	if (rc)
		return rc;
	blocks = kvmalloc(RNTFS_GROW_BLOCKS * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	inline_buf = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!blocks || !scratch || !inline_buf) { rc = -ENOMEM; goto out; }
	rc = rntfs_grow_prepare(sb, mnt->parser, mnt->journal, inode->i_ino,
				inode->i_generation, new_size, off, count, input,
				time100ns, blocks, scratch, &parent, &parent_seq, plan);
	if (rc)
		goto out;
	filemap_invalidate_lock(mapping);
	rc = filemap_write_and_wait(mapping);
	if (!rc)
		rc = invalidate_inode_pages2(mapping);
	if (rc)
		goto cache_unlock;
	rc = rntfs_grow_commit(sb, mnt->parser, mnt->journal, inode->i_ino,
			       inode->i_generation, parent, parent_seq, new_size, off,
			       count, blocks, plan, scratch);
	if (!rc)
		rc = rntfs_alloc_refresh(sb, mnt->parser, data->parser, inode->i_ino,
					 inode->i_generation, new_size, plan[1], scratch, inline_buf);
	if (rc) {
		WRITE_ONCE(mnt->write_failed, true);
		mapping_set_error(mapping, rc);
		goto cache_unlock;
	}
	data->write_verified = false;
	i_size_write(inode, new_size);
	inode->i_blocks = RNTFS_SCRATCH / 512;
cache_unlock:
	filemap_invalidate_unlock(mapping);
out:
	kvfree(blocks);
	kfree(scratch);
	kfree(inline_buf);
	return rc;
}

/* Grow one allocated cluster to two logical clusters. Existing data and
 * new allocation independently verified; both buffers logged before mapping. */
static int rntfs_grow_two_locked(struct inode *inode, u64 new_size, u64 off,
				const u8 *input, size_t count)
{
	struct super_block *sb = inode->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct rntfs_file_data *data = inode->i_private;
	struct address_space *mapping = inode->i_mapping;
	u64 parent, plan[RNTFS_TWO_BLOCKS], time100ns, old_size = i_size_read(inode);
	u16 parent_seq;
	u8 *blocks = NULL, *scratch = NULL, *inline_buf = NULL;
	int rc;
	if (!mnt->journal || !data || data->resident || data->compression_unit ||
	    !old_size || old_size > RNTFS_MAX_ALLOCATION_SIZE ||
	    new_size <= RNTFS_MAX_ALLOCATION_SIZE || new_size > RNTFS_MAX_TWO_SIZE ||
	    off > new_size || count > new_size - off)
		return -EOPNOTSUPP;
	if (new_size == old_size && !count)
		return 0;
	rc = rntfs_time100ns(&time100ns);
	if (rc)
		return rc;
	blocks = kvmalloc(RNTFS_TWO_BLOCKS * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	inline_buf = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!blocks || !scratch || !inline_buf) { rc = -ENOMEM; goto out; }
	rc = rntfs_two_prepare(sb, mnt->parser, mnt->journal, inode->i_ino,
				inode->i_generation, new_size, off, count, input,
				time100ns, blocks, scratch, &parent, &parent_seq, plan);
	if (rc)
		goto out;
	filemap_invalidate_lock(mapping);
	rc = filemap_write_and_wait(mapping);
	if (!rc)
		rc = invalidate_inode_pages2(mapping);
	if (rc)
		goto cache_unlock;
	rc = rntfs_two_commit(sb, mnt->parser, mnt->journal, inode->i_ino,
			       inode->i_generation, parent, parent_seq, new_size, off,
			       count, blocks, plan, scratch);
	if (!rc)
		rc = rntfs_two_refresh(sb, mnt->parser, data->parser, inode->i_ino,
					 inode->i_generation, new_size, plan[1], plan[2], scratch, inline_buf);
	if (rc) {
		WRITE_ONCE(mnt->write_failed, true);
		mapping_set_error(mapping, rc);
		goto cache_unlock;
	}
	data->write_verified = false;
	i_size_write(inode, new_size);
	inode->i_blocks = 2 * RNTFS_SCRATCH / 512;
cache_unlock:
	filemap_invalidate_unlock(mapping);
out:
	kvfree(blocks);
	kfree(scratch);
	kfree(inline_buf);
	return rc;
}

/* Retain 2–4 existing ordinary clusters; no allocation bitmap changes. */
static int rntfs_resize_mapped_locked(struct inode *inode, u64 new_size, u64 off,
				const u8 *input, size_t count)
{
	struct super_block *sb = inode->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct rntfs_file_data *data = inode->i_private;
	struct address_space *mapping = inode->i_mapping;
	u64 parent, plan[RNTFS_MAX_MAPPED_BLOCKS], time100ns, old_size = i_size_read(inode);
	u16 parent_seq;
	size_t n = inode->i_blocks / (RNTFS_SCRATCH / 512);
	u8 *blocks = NULL, *scratch = NULL, *inline_buf = NULL;
	int rc;
	if (!mnt->journal || !data || data->resident || data->compression_unit ||
	    n < 2 || n > RNTFS_MAX_MAPPED_CLUSTERS ||
	    inode->i_blocks != n * (RNTFS_SCRATCH / 512) ||
	    !old_size || old_size > n * RNTFS_SCRATCH ||
	    !new_size || new_size > n * RNTFS_SCRATCH ||
	    off > new_size || count > new_size - off)
		return -EOPNOTSUPP;
	if (new_size == old_size && !count)
		return 0;
	rc = rntfs_time100ns(&time100ns);
	if (rc)
		return rc;
	blocks = kvmalloc((n + 3) * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	inline_buf = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!blocks || !scratch || !inline_buf) { rc = -ENOMEM; goto out; }
	rc = rntfs_mapped_prepare(sb, mnt->parser, mnt->journal, inode->i_ino,
				inode->i_generation, n, new_size, off, count, input,
				time100ns, blocks, scratch, &parent, &parent_seq, plan);
	if (rc)
		goto out;
	filemap_invalidate_lock(mapping);
	rc = filemap_write_and_wait(mapping);
	if (!rc)
		rc = invalidate_inode_pages2(mapping);
	if (rc)
		goto cache_unlock;
	rc = rntfs_mapped_commit(sb, mnt->parser, mnt->journal, inode->i_ino,
			       inode->i_generation, parent, parent_seq, n, new_size, off,
			       count, blocks, plan, scratch);
	if (!rc)
		rc = rntfs_mapped_refresh(sb, mnt->parser, data->parser, inode->i_ino,
					 inode->i_generation, n, new_size, plan + 1, scratch, inline_buf);
	if (rc) {
		WRITE_ONCE(mnt->write_failed, true);
		mapping_set_error(mapping, rc);
		goto cache_unlock;
	}
	data->write_verified = false;
	i_size_write(inode, new_size);
	inode->i_blocks = n * RNTFS_SCRATCH / 512;
cache_unlock:
	filemap_invalidate_unlock(mapping);
out:
	kvfree(blocks);
	kfree(scratch);
	kfree(inline_buf);
	return rc;
}

/* Grow 2->3 or 3->4 allocated clusters, at most one new bitmap bit. */
static int rntfs_grow_many_locked(struct inode *inode, u64 new_size, u64 off,
				const u8 *input, size_t count)
{
	struct super_block *sb = inode->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct rntfs_file_data *data = inode->i_private;
	struct address_space *mapping = inode->i_mapping;
	u64 parent, plan[RNTFS_MAX_MANY_BLOCKS], time100ns, old_size = i_size_read(inode);
	u16 parent_seq;
	size_t n = inode->i_blocks / (RNTFS_SCRATCH / 512);
	u8 *blocks = NULL, *scratch = NULL, *inline_buf = NULL;
	int rc;
	if (!mnt->journal || !data || data->resident || data->compression_unit ||
	    n < 2 || n >= RNTFS_MAX_MAPPED_CLUSTERS ||
	    inode->i_blocks != n * (RNTFS_SCRATCH / 512) ||
	    !old_size || old_size > n * RNTFS_SCRATCH ||
	    new_size <= n * RNTFS_SCRATCH || new_size > (n + 1) * RNTFS_SCRATCH ||
	    off > new_size || count > new_size - off)
		return -EOPNOTSUPP;
	if (new_size == old_size && !count)
		return 0;
	rc = rntfs_time100ns(&time100ns);
	if (rc)
		return rc;
	blocks = kvmalloc((n + 5) * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	inline_buf = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!blocks || !scratch || !inline_buf) { rc = -ENOMEM; goto out; }
	rc = rntfs_many_prepare(sb, mnt->parser, mnt->journal, inode->i_ino,
				inode->i_generation, n, new_size, off, count, input,
				time100ns, blocks, scratch, &parent, &parent_seq, plan);
	if (rc)
		goto out;
	filemap_invalidate_lock(mapping);
	rc = filemap_write_and_wait(mapping);
	if (!rc)
		rc = invalidate_inode_pages2(mapping);
	if (rc)
		goto cache_unlock;
	rc = rntfs_many_commit(sb, mnt->parser, mnt->journal, inode->i_ino,
			       inode->i_generation, parent, parent_seq, n, new_size, off,
			       count, blocks, plan, scratch);
	if (!rc)
		rc = rntfs_mapped_refresh(sb, mnt->parser, data->parser, inode->i_ino,
					 inode->i_generation, n + 1, new_size, plan + 1, scratch, inline_buf);
	if (rc) {
		WRITE_ONCE(mnt->write_failed, true);
		mapping_set_error(mapping, rc);
		goto cache_unlock;
	}
	data->write_verified = false;
	i_size_write(inode, new_size);
	inode->i_blocks = (n + 1) * RNTFS_SCRATCH / 512;
cache_unlock:
	filemap_invalidate_unlock(mapping);
out:
	kvfree(blocks);
	kfree(scratch);
	kfree(inline_buf);
	return rc;
}

/* Truncate-to-zero only for the proven existing one cluster. All buffers
 * including new empty resident cache are allocated before journal commit. */
static int rntfs_free_one_locked(struct inode *inode)
{
	struct super_block *sb = inode->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct rntfs_file_data *data = inode->i_private;
	struct address_space *mapping = inode->i_mapping;
	u64 parent, plan[RNTFS_FREE_BLOCKS], time100ns, old_size = i_size_read(inode);
	u16 parent_seq;
	u8 *blocks = NULL, *scratch = NULL, *resident = NULL;
	int rc;
	if (!mnt->journal || !data || data->resident || data->compression_unit ||
	    !old_size || old_size > RNTFS_MAX_ALLOCATION_SIZE)
		return -EOPNOTSUPP;
	rc = rntfs_time100ns(&time100ns);
	if (rc)
		return rc;
	blocks = kvmalloc(RNTFS_FREE_BLOCKS * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	resident = kzalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!blocks || !scratch || !resident) { rc = -ENOMEM; goto out; }
	rc = rntfs_free_prepare(sb, mnt->parser, mnt->journal, inode->i_ino,
				inode->i_generation, time100ns, blocks, scratch,
				&parent, &parent_seq, plan);
	if (rc)
		goto out;
	filemap_invalidate_lock(mapping);
	rc = filemap_write_and_wait(mapping);
	if (!rc)
		rc = invalidate_inode_pages2(mapping);
	if (rc)
		goto cache_unlock;
	rc = rntfs_free_commit(sb, mnt->parser, mnt->journal, inode->i_ino,
			       inode->i_generation, parent, parent_seq, blocks, plan, scratch);
	if (!rc)
		rc = rntfs_free_refresh(sb, mnt->parser, data->parser, inode->i_ino,
					 inode->i_generation, scratch, resident);
	if (rc) {
		WRITE_ONCE(mnt->write_failed, true);
		mapping_set_error(mapping, rc);
		goto cache_unlock;
	}
	data->resident = resident;
	resident = NULL;
	data->write_verified = false;
	i_size_write(inode, 0);
	inode->i_blocks = 0;
cache_unlock:
	filemap_invalidate_unlock(mapping);
out:
	kvfree(blocks);
	kfree(scratch);
	kfree(resident);
	return rc;
}

/* Caller holds inode_lock and mount write_lock. No mmap/splice in journal
 * mode, reads use the same mount mutex. Invalidate all tiny resident
 * file folios before committing its data/FILENAME/parent-index size update. */
static int rntfs_resize_locked(struct inode *inode, u64 new_size, u64 off,
				const u8 *input, size_t count)
{
	struct super_block *sb = inode->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct rntfs_file_data *data = inode->i_private;
	struct address_space *mapping = inode->i_mapping;
	u64 old_size = i_size_read(inode), parent, plan[3], time100ns;
	u16 parent_seq;
	u8 *blocks = NULL, *scratch = NULL;
	int rc;
	if (data && !data->resident) {
		if (inode->i_blocks > RNTFS_SCRATCH / 512) {
			if (inode->i_blocks <= RNTFS_MAX_MAPPED_SIZE / 512 &&
			    new_size > (u64)inode->i_blocks * 512)
				return rntfs_grow_many_locked(inode, new_size, off, input, count);
			return rntfs_resize_mapped_locked(inode, new_size, off, input, count);
		}
		if (!new_size && !off && !count)
			return rntfs_free_one_locked(inode);
		if (new_size > RNTFS_MAX_ALLOCATION_SIZE)
			return rntfs_grow_two_locked(inode, new_size, off, input, count);
		return rntfs_grow_one_locked(inode, new_size, off, input, count);
	}
	if (new_size > RNTFS_MAX_RESIDENT_SIZE)
		return rntfs_alloc_locked(inode, new_size, off, input, count);
	if (!mnt->journal || !data || !data->resident ||
	    old_size > RNTFS_SCRATCH || off > new_size || count > new_size - off)
		return -EOPNOTSUPP;
	if (new_size == old_size && !count)
		return 0;
	rc = rntfs_time100ns(&time100ns);
	if (rc)
		return rc;
	blocks = kvmalloc(3 * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!blocks || !scratch) { rc = -ENOMEM; goto out; }
	rc = rntfs_resize_prepare(sb, mnt->parser, mnt->journal, inode->i_ino,
				    inode->i_generation, new_size, off, count, input,
				    time100ns, blocks, scratch, &parent, &parent_seq, plan);
	if (rc)
		goto out;
	filemap_invalidate_lock(mapping);
	rc = filemap_write_and_wait(mapping);
	if (!rc)
		rc = invalidate_inode_pages2(mapping);
	if (rc)
		goto cache_unlock;
	rc = rntfs_resize_commit(sb, mnt->parser, mnt->journal, inode->i_ino,
				   inode->i_generation, parent, parent_seq, new_size, off,
				   count, blocks, plan, scratch);
	if (rc) {
		mnt->write_failed = true;
		mapping_set_error(mapping, rc);
		goto cache_unlock;
	}
	/* Publish cache only after the disk transaction has committed. */
	rc = rntfs_resident_resize_cache(data->parser, new_size);
	if (rc) {
		mnt->write_failed = true;
		mapping_set_error(mapping, rc);
		goto cache_unlock;
	}
	if (new_size > old_size)
		memset(data->resident + old_size, 0, new_size - old_size);
	else
		memset(data->resident + new_size, 0, old_size - new_size);
	if (count)
		memcpy(data->resident + off, input, count);
	i_size_write(inode, new_size);
	inode->i_blocks = DIV_ROUND_UP_ULL(new_size, 512);
cache_unlock:
	filemap_invalidate_unlock(mapping);
out:
	kvfree(blocks);
	kfree(scratch);
	return rc;
}

static ssize_t rntfs_write_iter(struct kiocb *iocb, struct iov_iter *from)
{
	struct file *file = iocb->ki_filp;
	struct inode *inode = file_inode(file);
	struct super_block *sb = inode->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct rntfs_file_data *data = inode->i_private;
	struct address_space *mapping = inode->i_mapping;
	size_t count = iov_iter_count(from), done = 0;
	u64 plan[RNTFS_BATCH / RNTFS_SCRATCH];
	u8 *input = NULL, *scratch = NULL, *bitmap = NULL, *new_blocks = NULL;
	loff_t pos = iocb->ki_pos;
	u64 end, aligned_pos, aligned_end;
	size_t plan_len;
	pgoff_t first, last;
	ssize_t rc;
	bool consumed = false;
	bool resident;

	if (!mnt->experimental_overwrite || sb_rdonly(sb) || inode->i_ino == mnt->journal_number)
		return -EROFS;
	if (!count)
		return 0;
	if (iocb->ki_flags & (IOCB_DIRECT | IOCB_NOWAIT | IOCB_HIPRI))
		return -EOPNOTSUPP;
	if ((iocb->ki_flags & IOCB_APPEND) && !mnt->journal)
		return -EOPNOTSUPP;
	if (count > RNTFS_BATCH)
		return -EINVAL;
	/* Copy before locking the cache: source may be a mmap of this file. */
	input = kvmalloc(count, GFP_NOFS);
	if (!input)
		return -ENOMEM;
	if (!copy_from_iter_full(input, count, from)) {
		rc = -EFAULT;
		goto free;
	}
	consumed = true;
	inode_lock(inode);
	mutex_lock(&mnt->write_lock);
	if (mnt->write_failed || bdev_read_only(sb->s_bdev) || sb_rdonly(sb)) {
		rc = -EIO;
		goto unlock;
	}
	/* A concurrent resident conversion may precede this writer. Observe
	 * the current mapping only after both locks. */
	resident = mnt->journal && data->resident;
	/* Append position and all range checks use the current size while
	 * both locks are held. Concurrent appenders cannot choose the same EOF. */
	if (iocb->ki_flags & IOCB_APPEND)
		pos = i_size_read(inode);
	if (pos < 0 || check_add_overflow((u64)pos, (u64)count, &end) ||
	    check_add_overflow(end, (u64)RNTFS_SCRATCH - 1, &aligned_end)) {
		rc = -EINVAL;
		goto unlock;
	}
	aligned_pos = round_down((u64)pos, (u64)RNTFS_SCRATCH);
	aligned_end = round_down(aligned_end, (u64)RNTFS_SCRATCH);
	if (aligned_end > MAX_LFS_FILESIZE || aligned_end < aligned_pos ||
	    aligned_end - aligned_pos > RNTFS_BATCH) {
		rc = -EINVAL;
		goto unlock;
	}
	plan_len = aligned_end - aligned_pos;
	/* Only the bounded resident / already allocated cluster may extend. */
	if (end > rlimit(RLIMIT_FSIZE)) {
		rc = -EFBIG;
		goto unlock;
	}
	if ((u64)pos > i_size_read(inode) ||
	    count > i_size_read(inode) - (u64)pos) {
		rc = rntfs_resize_locked(inode, end, pos, input, count);
		if (!rc) {
			done = count;
			iocb->ki_pos = end;
			rc = count;
		}
		goto unlock;
	}
	if (resident) {
		/* Separate journal-protected resident MFT path. It prepares the
		 * dirty flag and one target block without touching storage. */
		scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
		new_blocks = kvmalloc(2 * RNTFS_SCRATCH, GFP_NOFS);
		if (!scratch || !new_blocks) {
			rc = -ENOMEM;
			goto unlock;
		}
		rc = rntfs_resident_prepare(sb, mnt->parser, mnt->journal, inode->i_ino,
					     inode->i_generation, pos, count, input, new_blocks, plan);
		if (rc)
			goto unlock;
	} else {
		/* Rust validates actual byte request and every rounded allocated
		 * block. Partial final block preserves raw slack via RMW. */
		rc = rntfs_plan_overwrite(mnt->parser, data->parser, inode->i_ino,
					  pos, count, plan, plan_len / RNTFS_SCRATCH);
		if (rc)
			goto unlock;
		if (!data->write_verified) {
			scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
			bitmap = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
			if (!scratch || !bitmap) {
				rc = -ENOMEM;
				goto unlock;
			}
			rc = rntfs_verify_overwrite(sb, mnt->parser, data->parser, inode->i_ino,
						  inode->i_generation, scratch, bitmap);
			if (rc)
				goto unlock;
			data->write_verified = true;
		}
		if (mnt->journal) {
			size_t i;
			if (!scratch)
				scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
			new_blocks = kvmalloc(plan_len, GFP_NOFS);
			if (!scratch || !new_blocks) {
				rc = -ENOMEM;
				goto unlock;
			}
			/* Mount writer mutex keeps old allocated data stable. */
			for (i = 0; i < plan_len / RNTFS_SCRATCH; i++) {
				rc = rntfs_read_disk(sb, plan[i], new_blocks + i * RNTFS_SCRATCH,
						     RNTFS_SCRATCH);
				if (rc)
					goto unlock;
			}
			memcpy(new_blocks + (pos - aligned_pos), input, count);
		}
	}
	/* No dirty file folios are generated by this implementation.
	 * Evict affected clean folios / unmap read mappings before block writes;
	 * faults/readahead for missing pages wait on invalidate_lock.
	 * A pinned folio that cannot be evicted is a pre-I/O refusal. */
	first = aligned_pos >> PAGE_SHIFT;
	last = (aligned_end - 1) >> PAGE_SHIFT;
	filemap_invalidate_lock(mapping);
	rc = filemap_write_and_wait_range(mapping, aligned_pos, aligned_end - 1);
	if (!rc)
		rc = invalidate_inode_pages2_range(mapping, first, last);
	if (rc)
		goto cache_unlock;
	if (mnt->journal) {
		if (resident)
			rc = rntfs_resident_commit(sb, mnt->parser, mnt->journal,
						    inode->i_ino, inode->i_generation, pos, count,
						    new_blocks, plan, scratch);
		else
			rc = rntfs_journal_transact(sb, mnt->parser, data->parser, mnt->journal,
						   inode->i_ino, inode->i_generation, pos, count, plan,
						   plan_len / RNTFS_SCRATCH, new_blocks, scratch);
		if (rc) {
			WRITE_ONCE(mnt->write_failed, true);
			mapping_set_error(mapping, rc);
		} else {
			/* No readers/mmap/splice and affected file folios invalidated:
			 * publish same-length resident data only after durable commit. */
			if (resident)
				memcpy(data->resident + pos, input, count);
			done = count;
			iocb->ki_pos = pos + count;
			rc = count;
		}
		goto cache_unlock;
	}
	while (done < count) {
		u64 rel = (u64)pos + done - aligned_pos;
		size_t inner = rel % RNTFS_SCRATCH;
		size_t n = min_t(size_t, count - done, RNTFS_SCRATCH - inner);
		rc = rntfs_write_block(sb, plan[rel / RNTFS_SCRATCH], inner,
				       input + done, n);
		if (rc) {
			mnt->write_failed = true;
			mapping_set_error(mapping, rc);
			break;
		}
		done += n;
	}
	/* Flush even on a short write. A flush failure means we cannot report
	 * any successful durable result, even if media contains new bytes. */
	{
		int flush = blkdev_issue_flush(sb->s_bdev);
		if (flush) {
			mnt->write_failed = true;
			mapping_set_error(mapping, flush);
			rc = flush;
			done = 0;
		} else if (done) {
			iocb->ki_pos = pos + done;
			rc = done;
		}
	}
cache_unlock:
	filemap_invalidate_unlock(mapping);
unlock:
	mutex_unlock(&mnt->write_lock);
	inode_unlock(inode);
free:
	if (consumed && done < count)
		iov_iter_revert(from, count - done);
	kfree(scratch);
	kfree(bitmap);
	kvfree(input);
	kvfree(new_blocks);
	return rc;
}

static int rntfs_fsync(struct file *file, loff_t start, loff_t end, int datasync)
{
	struct super_block *sb = file_inode(file)->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	int rc = 0;
	if (!mnt->experimental_overwrite || sb_rdonly(sb))
		return 0;
	mutex_lock(&mnt->write_lock);
	if (mnt->write_failed)
		rc = -EIO;
	else {
		rc = blkdev_issue_flush(sb->s_bdev);
		if (rc)
			mnt->write_failed = true;
	}
	mutex_unlock(&mnt->write_lock);
	return rc;
}

static int rntfs_deny_setattr(struct mnt_idmap *idmap, struct dentry *dentry,
			     struct iattr *attr)
{
	return -EOPNOTSUPP;
}

static int rntfs_file_setattr(struct mnt_idmap *idmap, struct dentry *dentry,
			     struct iattr *attr)
{
	struct inode *inode = d_inode(dentry);
	struct super_block *sb = inode->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	unsigned int permitted = ATTR_SIZE | ATTR_MTIME | ATTR_CTIME | ATTR_FILE |
				 ATTR_OPEN | ATTR_KILL_SUID | ATTR_KILL_SGID | ATTR_KILL_PRIV;
	int rc;
	if (!mnt->journal || sb_rdonly(sb) || !(attr->ia_valid & ATTR_SIZE) ||
	    (attr->ia_valid & ~permitted) || attr->ia_size < 0 ||
	    attr->ia_size > RNTFS_MAX_MAPPED_SIZE)
		return -EOPNOTSUPP;
	rc = setattr_prepare(idmap, dentry, attr);
	if (rc)
		return rc;
	mutex_lock(&mnt->write_lock);
	rc = mnt->write_failed ? -EIO : rntfs_resize_locked(inode, attr->ia_size, 0, NULL, 0);
	mutex_unlock(&mnt->write_lock);
	return rc;
}

static const struct address_space_operations rntfs_aops = {
	.read_folio = rntfs_read_folio,
	.readahead = rntfs_readahead,
};

/*
 * Bounded namespace create. VFS holds parent i_rwsem; the mount journal
 * mutex serializes bitmap selection, parent lookup and all metadata writes.
 * A file is created only in an existing resident leaf directory, reusing an
 * already initialized free MFT record. Synthetic 0644 mode only; never widen
 * a requested stricter mode. No index or MFT growth.
 */
static int rntfs_create(struct mnt_idmap *idmap, struct inode *parent,
			struct dentry *dentry, umode_t mode)
{
	struct super_block *sb = parent->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct rntfs_info info = {};
	struct inode *inode;
	u8 *blocks = NULL, *scratch = NULL;
	u64 plan[4], number, time100ns;
	u16 sequence;
	int rc = -ENOMEM;

	if (!mnt->journal || sb_rdonly(sb))
		return -EOPNOTSUPP;
	if ((mode & 0777) != 0644 || parent->i_ino < 16)
		return -EOPNOTSUPP;
	rc = rntfs_time100ns(&time100ns);
	if (rc)
		return rc;
	rc = -ENOMEM;
	blocks = kvmalloc(4 * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!blocks || !scratch)
		goto out;
	mutex_lock(&mnt->write_lock);
	if (mnt->write_failed) {
		rc = -EIO;
		goto unlock;
	}
	rc = rntfs_create_prepare(sb, mnt->parser, mnt->journal, mnt->upcase,
				    parent->i_ino, parent->i_generation,
				    dentry->d_name.name, dentry->d_name.len, time100ns,
				    blocks, scratch, &number, &sequence, plan);
	if (rc)
		goto unlock;
	rc = rntfs_create_commit(sb, mnt->parser, mnt->journal, parent->i_ino,
				   parent->i_generation, number, sequence, blocks, plan, scratch);
	if (rc) {
		mnt->write_failed = true;
		goto unlock;
	}
	/* Disk transaction is already committed. In the unlikely case of
	 * inode allocation failure, the file remains available on re-lookup. */
	rc = rntfs_info(sb, mnt->parser, number, scratch, RNTFS_SCRATCH, &info);
	if (rc || info.sequence != sequence || info.directory || info.size) {
		mnt->write_failed = true;
		rc = rc ? rc : -EIO;
		goto unlock;
	}
	inode = rntfs_iget(sb, number, &info, NULL);
	if (IS_ERR(inode)) {
		rc = PTR_ERR(inode);
		goto unlock;
	}
	d_instantiate(dentry, inode);
	rc = 0;
unlock:
	mutex_unlock(&mnt->write_lock);
out:
	kvfree(blocks);
	kfree(scratch);
	return rc;
}

static const struct inode_operations rntfs_dir_iops = {
	.lookup = rntfs_lookup,
	.create = rntfs_create,
	.setattr = rntfs_deny_setattr,
};
static const struct inode_operations rntfs_file_iops = {
	.setattr = rntfs_file_setattr,
};

static const struct file_operations rntfs_dir_fops = {
	.owner = THIS_MODULE,
	.llseek = generic_file_llseek,
	.read = generic_read_dir,
	.iterate_shared = rntfs_iterate,
};

static int rntfs_open_file(struct inode *inode, struct file *file)
{
	int rc = generic_file_open(inode, file);
	if (rc)
		return rc;
	/* Per-file sequential window only. No global BDI or host setting
	 * changes; the generic readahead algorithm still handles random reads. */
	if (file->f_ra.ra_pages)
		file->f_ra.ra_pages = max_t(unsigned int, file->f_ra.ra_pages,
					 RNTFS_READ_VECS);
	return 0;
}

static ssize_t rntfs_read_iter(struct kiocb *iocb, struct iov_iter *to)
{
	struct rntfs_sb *mnt = file_inode(iocb->ki_filp)->i_sb->s_fs_info;
	ssize_t rc;
	if (!mnt->journal)
		return generic_file_read_iter(iocb, to);
	/* Initial journal mode has no mmap or splice. Serial read/write
	 * visibility, including refusal after an unresolved journal failure. */
	if (iocb->ki_flags & IOCB_NOWAIT)
		return -EOPNOTSUPP;
	mutex_lock(&mnt->write_lock);
	rc = mnt->write_failed ? -EIO : generic_file_read_iter(iocb, to);
	mutex_unlock(&mnt->write_lock);
	return rc;
}

static ssize_t rntfs_splice_read(struct file *file, loff_t *ppos,
				struct pipe_inode_info *pipe, size_t len, unsigned int flags)
{
	const struct rntfs_sb *mnt = file_inode(file)->i_sb->s_fs_info;
	if (mnt->journal)
		return -EOPNOTSUPP;
	return filemap_splice_read(file, ppos, pipe, len, flags);
}

static int rntfs_mmap_prepare(struct vm_area_desc *desc)
{
	const struct rntfs_sb *mnt = file_inode(desc->file)->i_sb->s_fs_info;
	if (mnt->journal)
		return -EOPNOTSUPP;
	return generic_file_readonly_mmap_prepare(desc);
}

static const struct file_operations rntfs_file_fops = {
	.owner = THIS_MODULE,
	.open = rntfs_open_file,
	.llseek = generic_file_llseek,
	.read_iter = rntfs_read_iter,
	.splice_read = rntfs_splice_read,
	.mmap_prepare = rntfs_mmap_prepare,
	.write_iter = rntfs_write_iter,
	.fsync = rntfs_fsync,
	/* No creation, truncation, or metadata mutation. */
};

static void rntfs_put_super(struct super_block *sb)
{
	struct rntfs_sb *mount = sb->s_fs_info;
	if (mount) {
		kvfree(mount->upcase);
		kfree(mount->journal);
		kfree(mount->parser);
		kfree(mount);
	}
	sb->s_fs_info = NULL;
}
static void rntfs_evict_inode(struct inode *inode)
{
	truncate_inode_pages_final(&inode->i_data);
	clear_inode(inode);
	if (S_ISDIR(inode->i_mode)) {
		struct rntfs_dir_data *data = inode->i_private;
		if (data) {
			struct rntfs_sb *mount = inode->i_sb->s_fs_info;
			kvfree(data->entries);
			atomic_long_sub(data->bytes, &mount->dir_cache_bytes);
			kfree(data);
		}
	} else {
		rntfs_free_file(inode->i_private);
	}
	inode->i_private = NULL;
}
static const struct super_operations rntfs_super_ops = {
	.evict_inode = rntfs_evict_inode,
	.put_super = rntfs_put_super,
	.statfs = simple_statfs,
};

static int rntfs_setup_journal(struct super_block *sb, struct rntfs_sb *mnt,
			       const struct rntfs_context *opt)
{
	u8 *dir = NULL, *file = NULL, *work = NULL, *aux = NULL, *block = NULL;
	size_t work_size = rntfs_journal_workspace_size(), state_size = rntfs_journal_state_size();
	int rc = -ENOMEM;
	if (!mnt->experimental_overwrite && opt->experimental_journal)
		return -EROFS;
	if (!work_size || work_size > 65536 || !state_size || state_size > 4096)
		return -EINVAL;
	dir = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	file = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	work = kvmalloc(work_size, GFP_NOFS);
	if (!dir || !file || !work)
		goto out;
	if (!opt->experimental_journal) {
		/* Prevent bypassing custom recovery through either older mount path. */
		rc = rntfs_journal_reserved(sb, mnt->parser, mnt->upcase, dir, file, work);
		if (rc > 0)
			rc = -EOPNOTSUPP;
		goto out;
	}
	aux = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	block = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	mnt->journal = kzalloc(state_size, GFP_NOFS);
	if (!aux || !block || !mnt->journal)
		goto out;
	rc = rntfs_journal_attach(sb, mnt->parser, mnt->upcase, dir, file, work,
				  aux, block, mnt->journal, opt->initialize_journal, &mnt->journal_number);
out:
	if (rc) {
		kfree(mnt->journal);
		mnt->journal = NULL;
	}
	kfree(dir);
	kfree(file);
	kvfree(work);
	kfree(aux);
	kfree(block);
	return rc;
}

static int rntfs_fill_super(struct super_block *sb, struct fs_context *fc)
{
	struct rntfs_info root_info = {}, case_info = {};
	struct inode *root;
	u8 *scratch = NULL;
	struct rntfs_sb *mount = NULL;
	void *state = NULL;
	u8 *table = NULL;
	int rc;
	size_t off, state_size = rntfs_state_size();
	if (!sb_rdonly(sb) && !((struct rntfs_context *)fc->fs_private)->experimental_overwrite)
		return -EROFS;
	if (!sb_min_blocksize(sb, 4096))
		return -EINVAL;
	if (!state_size || state_size > 8192)
		return -EINVAL;
	mount = kzalloc(sizeof(*mount), GFP_KERNEL);
	state = kzalloc(state_size, GFP_KERNEL);
	table = kvzalloc(UPCASE_BYTES, GFP_KERNEL);
	scratch = kmalloc(RNTFS_SCRATCH, GFP_KERNEL);
	if (!mount || !state || !scratch || !table) {
		rc = -ENOMEM;
		goto fail;
	}
	if (((struct rntfs_context *)fc->fs_private)->experimental_journal)
		rc = rntfs_open_recovery(sb, state, bdev_nr_bytes(sb->s_bdev), scratch, RNTFS_SCRATCH);
	else
		rc = rntfs_open(sb, state, bdev_nr_bytes(sb->s_bdev), scratch, RNTFS_SCRATCH);
	if (rc)
		goto fail;
	/* MFT extent bootstrap is strictly read-only; metadata writers
	 * and experimental journal/recovery must never use it. */
	if (!sb_rdonly(sb) && rntfs_mft_listed(state)) {
		rc = -EOPNOTSUPP;
		goto fail;
	}
	rc = rntfs_info(sb, state, 5, scratch, RNTFS_SCRATCH, &root_info);
	if (rc)
		goto fail;
	if (!root_info.directory) {
		rc = -EIO;
		goto fail;
	}
	rc = rntfs_info(sb, state, 10, scratch, RNTFS_SCRATCH, &case_info);
	if (rc)
		goto fail;
	if (case_info.directory || case_info.size != UPCASE_BYTES) {
		rc = -EIO;
		goto fail;
	}
	for (off = 0; off < UPCASE_BYTES; off += RNTFS_SCRATCH) {
		rc = rntfs_file_read(sb, state, 10, case_info.sequence, off, table + off,
				     RNTFS_SCRATCH, scratch, RNTFS_SCRATCH);
		if (rc != RNTFS_SCRATCH) {
			rc = rc < 0 ? rc : -EIO;
			goto fail;
		}
	}
	rc = rntfs_validate_upcase(table, UPCASE_BYTES);
	if (rc)
		goto fail;
	mount->parser = state;
	mount->upcase = table;
	mount->experimental_overwrite = !sb_rdonly(sb);
	mutex_init(&mount->write_lock);
	atomic_long_set(&mount->dir_cache_bytes, 0);
	sb->s_magic = RNTFS_MAGIC;
	sb->s_time_gran = 1;
	sb->s_maxbytes = MAX_LFS_FILESIZE;
	sb->s_op = &rntfs_super_ops;
	sb->s_fs_info = mount;
	rc = rntfs_setup_journal(sb, mount, fc->fs_private);
	if (rc)
		goto fail;
	set_default_d_op(sb, &rntfs_dops);
	root = rntfs_iget(sb, 5, &root_info, NULL);
	if (IS_ERR(root)) {
		rc = PTR_ERR(root);
		goto fail;
	}
	sb->s_root = d_make_root(root);
	if (!sb->s_root) {
		rc = -ENOMEM;
		goto fail;
	}
	kfree(scratch);
	pr_info("rustntfs: mounted %s, %llu MFT records\n",
		mount->journal ? "EXPERIMENTAL undo-journal overwrite" :
		mount->experimental_overwrite ? "EXPERIMENTAL overwrite-only" : "read-only",
		(unsigned long long)rntfs_record_count(state));
	return 0;
fail:
	pr_info("rustntfs: mount refused (%d)\n", rc);
	sb->s_fs_info = NULL;
	kfree(scratch);
	kfree(state);
	kvfree(table);
	if (mount)
		kfree(mount->journal);
	kfree(mount);
	return rc;
}

static int rntfs_get_tree(struct fs_context *fc)
{
	if (!(fc->sb_flags & SB_RDONLY) && !((struct rntfs_context *)fc->fs_private)->experimental_overwrite)
		return -EROFS;
	return get_tree_bdev(fc, rntfs_fill_super);
}

static int rntfs_reconfigure(struct fs_context *fc)
{
	/* Never switch a live filesystem between RO and experimental RW. */
	if ((fc->sb_flags_mask & SB_RDONLY) &&
	    ((fc->sb_flags ^ fc->root->d_sb->s_flags) & SB_RDONLY))
		return -EROFS;
	if (((struct rntfs_context *)fc->fs_private)->experimental_overwrite)
		return -EOPNOTSUPP;
	return 0;
}

static int rntfs_parse_param(struct fs_context *fc, struct fs_parameter *p)
{
	struct rntfs_context *opt = fc->fs_private;
	if (strcmp(p->key, "experimental_overwrite") &&
	    strcmp(p->key, "experimental_journal") &&
	    strcmp(p->key, "experimental_journal_init"))
		return -ENOPARAM;
	if (p->type != fs_value_is_flag)
		return -EINVAL;
	opt->experimental_overwrite = true;
	if (strcmp(p->key, "experimental_overwrite"))
		opt->experimental_journal = true;
	if (!strcmp(p->key, "experimental_journal_init"))
		opt->initialize_journal = true;
	return 0;
}

static void rntfs_free_context(struct fs_context *fc)
{
	kfree(fc->fs_private);
}

static const struct fs_context_operations rntfs_context_ops = {
	.free = rntfs_free_context,
	.parse_param = rntfs_parse_param,
	.get_tree = rntfs_get_tree,
	.reconfigure = rntfs_reconfigure,
};

static int rntfs_init_context(struct fs_context *fc)
{
	fc->fs_private = kzalloc(sizeof(struct rntfs_context), GFP_KERNEL);
	if (!fc->fs_private)
		return -ENOMEM;
	fc->ops = &rntfs_context_ops;
	return 0;
}

static struct file_system_type rntfs_type = {
	.owner = THIS_MODULE,
	.name = RNTFS_NAME,
	.init_fs_context = rntfs_init_context,
	.kill_sb = kill_block_super,
	.fs_flags = FS_REQUIRES_DEV,
};

static int __init rntfs_init(void) { return register_filesystem(&rntfs_type); }
static void __exit rntfs_exit(void)
{
	unregister_filesystem(&rntfs_type);
	/* All mounts gone: their page-cache teardown awaited every folio.
	 * Drain a completion that unlocked its final folio but hasn't yet
	 * returned from the end-io callback. */
	synchronize_rcu();
	/* Preemptible process-context completion could have been preempted
	 * just after rcu_read_unlock() in its return epilogue. Tasks RCU also
	 * drains that execution before module text is reclaimed. */
	synchronize_rcu_tasks();
}
module_init(rntfs_init);
module_exit(rntfs_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Experimental Rust NTFS reader and opt-in data overwrite prototype");
MODULE_ALIAS_FS(RNTFS_NAME);
