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
#include <linux/atomic.h>
#include <linux/xattr.h>
#include <linux/sched/signal.h>
#include <linux/resource.h>

#define RNTFS_NAME "rustntfs"
#define RNTFS_MAGIC 0x52544e46
#define RNTFS_SCRATCH 4096
#define RNTFS_BATCH (128 * 1024)
#define UPCASE_BYTES 131072
#define RNTFS_LARGE_MAP_BUDGET (32UL * 1024 * 1024)
#define RNTFS_MAP_SIZE_LIMIT (128UL * 1024)
struct rntfs_sb;
struct rntfs_file_data {
	struct rntfs_sb *mount;
	size_t parser_charge;
	void *parser;
	u8 *resident;
	size_t compression_unit;
	u8 *compression_scratch;
	u8 *compression_output;
	u64 compression_cached;
	struct mutex compression_lock;
	bool write_verified; /* protected by inode lock */
};
struct rntfs_sb {
	atomic_long_t large_maps;
	void *parser;
	u8 *upcase;
	bool experimental_overwrite;
	bool write_failed;
	void *journal;
	u64 journal_number;
	struct mutex write_lock;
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
extern u64 rntfs_record_count(const void *);
extern int rntfs_requires_ro(const void *);
extern int rntfs_info(void *, const void *, u64, u8 *, size_t, struct rntfs_info *);
extern int rntfs_readlink(void *, const void *, u64, u16, u8 *, u8 *);
extern size_t rntfs_stream_workspace_size(int);
extern size_t rntfs_stream_scratch_size(void);
extern int rntfs_stream_list(void *, const void *, u64, u16, u8 *, u8 *, size_t);
extern int rntfs_stream_get(void *, const void *, u64, u16, const u8 *, size_t, u8 *, u8 *, size_t, void *, size_t);
extern size_t rntfs_index_workspace_size(void);
extern int rntfs_index_iterate(void *, const void *, u64, u16, u64, u8 *, u8 *, void *);
extern int rntfs_index_lookup(void *, const void *, u64, u16, const u8 *, const u8 *,
			      size_t, u8 *, u8 *, u8 *, u64 *, struct rntfs_info *);
int rntfs_emit_index(void *ctx, u64 record, const u8 *name, size_t len, u8 directory);
extern int rntfs_file_read(void *, const void *, u64, u16, u64, u8 *, size_t,
			   u8 *, size_t);
extern size_t rntfs_file_state_size(void);
extern size_t rntfs_file_state_grow(size_t);
extern int rntfs_cache_file(void *, const void *, u64, u16, u8 *, void *, size_t, u8 *);
extern int rntfs_verify_overwrite(void *, const void *, const void *, u64, u16, u8 *, u8 *);
extern int rntfs_map_direct_read(const void *, const void *, u64, size_t, u64 *);
extern int rntfs_plan_overwrite(const void *, const void *, u64, u64, size_t, u64 *, size_t);
extern size_t rntfs_journal_state_size(void);
extern int rntfs_journal_reserved(void *, const void *, const u8 *, u8 *, u8 *, u8 *);
extern int rntfs_journal_attach(void *, const void *, const u8 *, u8 *, u8 *, u8 *, u8 *, u8 *, void *, u8, u64 *);
extern int rntfs_journal_transact(void *, const void *, const void *, void *, u64, u16, u64, size_t, const u64 *, size_t, const u8 *, u8 *);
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

static const struct inode_operations rntfs_dir_iops, rntfs_file_iops, rntfs_link_iops;
static const struct file_operations rntfs_dir_fops, rntfs_file_fops;
static const struct address_space_operations rntfs_aops;

static int rntfs_d_hash(const struct dentry *parent, struct qstr *name)
{
	const struct rntfs_sb *info = parent->d_sb->s_fs_info;
	u16 folded[255];
	int n = rntfs_fold_name(info->upcase, name->name, name->len, folded);
	if (n < 0)
		return n;
	name->hash = full_name_hash(parent, (const char *)folded, n * sizeof(u16));
	return 0;
}
static int rntfs_d_compare(const struct dentry *parent, unsigned int len,
			   const char *name, const struct qstr *target)
{
	const struct rntfs_sb *info = parent->d_sb->s_fs_info;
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
		kvfree(data->parser);
		if (data->parser_charge)
			atomic_long_sub(data->parser_charge, &data->mount->large_maps);
		kfree(data);
	}
}

static int rntfs_init_file(struct inode *inode, const struct rntfs_info *info)
{
	struct super_block *sb = inode->i_sb;
	struct rntfs_sb *mount = sb->s_fs_info;
	size_t size = rntfs_file_state_size(), small = size;
	struct rntfs_file_data *data = NULL;
	u8 *scratch = NULL;
	int rc = -ENOMEM;
	if (!size || size > 4096)
		return -EINVAL;
	data = kzalloc(sizeof(*data), GFP_NOFS);
	scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!data || !scratch)
		goto fail;
	data->mount = mount;
	data->resident = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!data->resident)
		goto fail;
	for (;;) {
		if (size > RNTFS_MAP_SIZE_LIMIT) { rc = -EOPNOTSUPP; goto fail; }
		if (size > small) {
			if (atomic_long_add_return(size, &mount->large_maps) > RNTFS_LARGE_MAP_BUDGET) {
				atomic_long_sub(size, &mount->large_maps);
				rc = -ENOMEM;
				goto fail;
			}
			data->parser_charge = size;
		}
		data->parser = kvzalloc(size, GFP_NOFS);
		if (!data->parser) { rc = -ENOMEM; goto fail; }
		rc = rntfs_cache_file(sb, mount->parser, inode->i_ino, info->sequence,
				      scratch, data->parser, size, data->resident);
		if (rc != -E2BIG)
			break;
		kvfree(data->parser);
		data->parser = NULL;
		if (data->parser_charge) {
			atomic_long_sub(data->parser_charge, &mount->large_maps);
			data->parser_charge = 0;
		}
		size = rntfs_file_state_grow(size);
		if (!size) { rc = -EOPNOTSUPP; goto fail; }
	}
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
	inode->i_private = data;
	kfree(scratch);
	return 0;
fail:
	rntfs_free_file(data);
	kfree(scratch);
	return rc;
}

static struct inode *rntfs_iget(struct super_block *sb, u64 number,
			       const struct rntfs_info *info)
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
			 info->reserved[0] ? S_IFLNK | 0777 : info->directory ? S_IFDIR | 0555 :
			 S_IFREG | (((struct rntfs_sb *)sb->s_fs_info)->experimental_overwrite ? 0644 : 0444));
	inode->i_generation = info->sequence;
	i_size_write(inode, info->size);
	inode->i_blocks = DIV_ROUND_UP_ULL(info->size, 512);
	simple_inode_init_ts(inode);
	if (info->reserved[0]) {
		set_nlink(inode, 1);
		inode->i_op = &rntfs_link_iops;
	} else if (info->directory) {
		set_nlink(inode, 2);
		inode->i_op = &rntfs_dir_iops;
		inode->i_fop = &rntfs_dir_fops;
	} else {
		int rc = rntfs_init_file(inode, info);
		if (rc) {
			iget_failed(inode);
			return ERR_PTR(rc);
		}
		set_nlink(inode, 1);
		inode->i_op = &rntfs_file_iops;
		inode->i_fop = &rntfs_file_fops;
		inode->i_mapping->a_ops = &rntfs_aops;
	}
	unlock_new_inode(inode);
	return inode;
}

static struct dentry *rntfs_lookup(struct inode *parent, struct dentry *dentry,
				  unsigned int flags)
{
	struct super_block *sb = parent->i_sb;
	const struct rntfs_sb *mount = sb->s_fs_info;
	u8 *dir_record = NULL, *file_record = NULL, *workspace = NULL;
	u64 selected = 0;
	struct inode *inode = NULL;
	struct rntfs_info selected_info = {};
	size_t work_size = rntfs_index_workspace_size();
	int rc = -ENOMEM;
	if (!dentry->d_name.len || dentry->d_name.len > 255)
		return ERR_PTR(-ENAMETOOLONG);
	if (work_size > 65536 || !work_size)
		return ERR_PTR(-EINVAL);
	dir_record = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	file_record = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	workspace = kvmalloc(work_size, GFP_NOFS);
	if (!dir_record || !file_record || !workspace)
		goto out;
	rc = rntfs_index_lookup(sb, mount->parser, parent->i_ino, parent->i_generation,
				mount->upcase, dentry->d_name.name, dentry->d_name.len,
				dir_record, file_record, workspace, &selected, &selected_info);
	if (rc == 1 && mount->journal_number != selected)
		inode = rntfs_iget(sb, selected, &selected_info);
out:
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
	if (!dir_emit(ctx, name, len, record, directory == 2 ? DT_UNKNOWN : directory ? DT_DIR : DT_REG))
		return 0;
	ctx->pos++;
	return 1;
}

static int rntfs_iterate(struct file *file, struct dir_context *ctx)
{
	struct inode *parent = file_inode(file);
	struct super_block *sb = parent->i_sb;
	const struct rntfs_sb *mount = sb->s_fs_info;
	u8 *dir_record, *workspace;
	size_t work_size = rntfs_index_workspace_size();
	struct rntfs_emit_context emit = { ctx, mount->journal_number };
	int rc = -ENOMEM;
	if (!dir_emit_dots(file, ctx))
		return 0;
	if (work_size > 65536 || !work_size || ctx->pos < 2)
		return -EINVAL;
	dir_record = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	workspace = kvmalloc(work_size, GFP_NOFS);
	if (dir_record && workspace)
		rc = rntfs_index_iterate(sb, mount->parser, parent->i_ino, parent->i_generation,
					 ctx->pos - 2, dir_record, workspace, &emit);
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
static void rntfs_finish_read(struct bio *bio, struct folio **folios, unsigned int n)
{
	int rc = submit_bio_wait(bio);
	unsigned int i;
	bio_put(bio);
	for (i = 0; i < n; i++) {
		if (!rc)
			folio_mark_uptodate(folios[i]);
		folio_unlock(folios[i]);
	}
}

static void rntfs_readahead(struct readahead_control *rac)
{
	struct super_block *sb = rac->mapping->host->i_sb;
	struct folio *folio, *pending[RNTFS_READ_VECS];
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
			rntfs_finish_read(bio, pending, n);
			bio = NULL;
			n = 0;
			bytes = 0;
		}
		if (direct) {
			if (!bio) {
				bio = bio_alloc(sb->s_bdev, RNTFS_READ_VECS, REQ_OP_READ, GFP_NOFS);
				if (bio)
					bio->bi_iter.bi_sector = phys >> 9;
			}
			if (bio && bio_add_folio(bio, folio, len, 0)) {
				pending[n++] = folio;
				prev_end = end;
				bytes += len;
				continue;
			}
			/* A queue limit can prevent adding another segment. Keep
			 * already queued folios, then fill this folio separately. */
			if (bio) {
				if (n)
					rntfs_finish_read(bio, pending, n);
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
		rntfs_finish_read(bio, pending, n);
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

	if (!mnt->experimental_overwrite || sb_rdonly(sb) || inode->i_ino == mnt->journal_number)
		return -EROFS;
	if (!count)
		return 0;
	if (iocb->ki_flags & (IOCB_DIRECT | IOCB_NOWAIT | IOCB_APPEND | IOCB_HIPRI))
		return -EOPNOTSUPP;
	if (pos < 0 || count > RNTFS_BATCH ||
	    check_add_overflow((u64)pos, (u64)count, &end) ||
	    check_add_overflow(end, (u64)RNTFS_SCRATCH - 1, &aligned_end))
		return -EINVAL;
	aligned_pos = round_down((u64)pos, (u64)RNTFS_SCRATCH);
	aligned_end = round_down(aligned_end, (u64)RNTFS_SCRATCH);
	if (aligned_end > MAX_LFS_FILESIZE || aligned_end < aligned_pos ||
	    aligned_end - aligned_pos > RNTFS_BATCH)
		return -EINVAL;
	plan_len = aligned_end - aligned_pos;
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
	/* Validate the full request, not just the first extent. Never grow the
	 * file or silently shorten an unsupported request. */
	if ((u64)pos > i_size_read(inode) ||
	    count > i_size_read(inode) - (u64)pos) {
		rc = -EOPNOTSUPP;
		goto unlock;
	}
	if ((u64)pos + count > rlimit(RLIMIT_FSIZE)) {
		rc = -EFBIG;
		goto unlock;
	}
	/* Rust validates the actual byte request and all rounded allocated
	 * blocks. A partial final block preserves raw slack via RMW. */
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
		/* Preserve unmodified bytes from each verified block. The mount
		 * writer mutex keeps the old contents stable until PREPARED. */
		for (i = 0; i < plan_len / RNTFS_SCRATCH; i++) {
			rc = rntfs_read_disk(sb, plan[i], new_blocks + i * RNTFS_SCRATCH,
					     RNTFS_SCRATCH);
			if (rc)
				goto unlock;
		}
		memcpy(new_blocks + (pos - aligned_pos), input, count);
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
		rc = rntfs_journal_transact(sb, mnt->parser, data->parser, mnt->journal,
					inode->i_ino, inode->i_generation, pos, count, plan,
					plan_len / RNTFS_SCRATCH, new_blocks, scratch);
		if (rc) {
			WRITE_ONCE(mnt->write_failed, true);
			mapping_set_error(mapping, rc);
		} else {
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

static const struct address_space_operations rntfs_aops = {
	.read_folio = rntfs_read_folio,
	.readahead = rntfs_readahead,
};

/* Read textual relative links, but never let untrusted on-disk targets
 * escape through another symlink, mount or special file via VFS traversal. */
static const char *rntfs_get_link(struct dentry *dentry, struct inode *inode,
                                struct delayed_call *done)
{
    return ERR_PTR(dentry ? -EOPNOTSUPP : -ECHILD);
}
static int rntfs_readlink_user(struct dentry *dentry, char __user *buffer, int count)
{
    struct inode *inode = d_inode(dentry);
    struct super_block *sb = inode->i_sb;
    const struct rntfs_sb *mount = sb->s_fs_info;
    u8 *scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
    u8 *out = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
    int rc = -ENOMEM;
    if (count < 0) { rc = -EINVAL; goto done; }
    if (!scratch || !out) goto done;
    rc = rntfs_readlink(sb, mount->parser, inode->i_ino, inode->i_generation, scratch, out);
    if (rc >= 0) {
        rc = min(rc, count);
        if (copy_to_user(buffer, out, rc)) rc = -EFAULT;
    }
done:
    kfree(scratch);
    kfree(out);
    return rc;
}
static const struct inode_operations rntfs_link_iops = {
    .get_link = rntfs_get_link,
    .readlink = rntfs_readlink_user,
};

/* Read-only named DATA stream interface, never aliases ordinary user,
 * security, ACL or NTFS EA attributes. Canonical hex suffix is parsed in Rust.
 * Do not expose on a mutable mount: metadata/stream consistency must remain
 * stable for the entire call, without requiring the writer's locks. */
static ssize_t rntfs_list_streams(struct dentry *dentry, char *out, size_t size)
{
    struct inode *inode = d_inode(dentry);
    struct super_block *sb = inode->i_sb;
    const struct rntfs_sb *mnt = sb->s_fs_info;
    u8 *record;
    int rc;
    if (!S_ISREG(inode->i_mode) || !sb_rdonly(sb))
        return -EOPNOTSUPP;
    if (size > XATTR_LIST_MAX)
        return -E2BIG;
    if (rntfs_stream_scratch_size() != 2 * RNTFS_SCRATCH)
        return -EIO;
    record = kmalloc(2 * RNTFS_SCRATCH, GFP_NOFS);
    if (!record)
        return -ENOMEM;
    rc = rntfs_stream_list(sb, mnt->parser, inode->i_ino, inode->i_generation,
        record, (u8 *)out, size);
    kfree(record);
    return rc;
}
static int rntfs_get_stream(const struct xattr_handler *handler,
    struct dentry *dentry, struct inode *inode, const char *name,
    void *out, size_t size)
{
    struct super_block *sb = inode->i_sb;
    const struct rntfs_sb *mnt = sb->s_fs_info;
    u8 *record;
    void *work;
    size_t name_len = strnlen(name, XATTR_NAME_MAX + 1), work_len;
    int rc, compressed = 0;
    if (!S_ISREG(inode->i_mode) || !sb_rdonly(sb))
        return -EOPNOTSUPP;
    if (size > XATTR_SIZE_MAX || !name_len || name_len > XATTR_NAME_MAX)
        return -EINVAL;
    if (rntfs_stream_scratch_size() != 2 * RNTFS_SCRATCH)
        return -EIO;
    record = kmalloc(2 * RNTFS_SCRATCH, GFP_NOFS);
    if (!record)
        return -ENOMEM;
    do {
        work_len = rntfs_stream_workspace_size(compressed);
        if (!work_len || work_len > 160 * 1024) { rc = -EIO; break; }
        work = kvzalloc(work_len, GFP_NOFS);
        if (!work) { rc = -ENOMEM; break; }
        rc = rntfs_stream_get(sb, mnt->parser, inode->i_ino, inode->i_generation,
            (const u8 *)name, name_len, record, out, size, work, work_len);
        kvfree(work);
        if (rc != -ENOBUFS || compressed)
            break;
        compressed = 1;
    } while (true);
    kfree(record);
    return rc;
}
static const struct xattr_handler rntfs_stream_handler = {
    .prefix = "user.ntfs.stream.",
    .get = rntfs_get_stream,
};
static const struct xattr_handler *const rntfs_xattr_handlers[] = {
    &rntfs_stream_handler,
    NULL,
};

static const struct inode_operations rntfs_dir_iops = {
	.lookup = rntfs_lookup,
	.setattr = rntfs_deny_setattr,
};
static const struct inode_operations rntfs_file_iops = {
	.listxattr = rntfs_list_streams,
	.setattr = rntfs_deny_setattr,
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
	rntfs_free_file(inode->i_private);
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
	size_t work_size = rntfs_index_workspace_size(), state_size = rntfs_journal_state_size();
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
	rc = rntfs_open(sb, state, bdev_nr_bytes(sb->s_bdev), scratch, RNTFS_SCRATCH);
	if (rc)
		goto fail;
	/* Listed MFT and non-512 logical NTFS geometry are RO-only.
	 * Metadata and experimental journal/recovery may not use them. */
	if (!sb_rdonly(sb) && rntfs_requires_ro(state)) {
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
	atomic_long_set(&mount->large_maps, 0);
	sb->s_magic = RNTFS_MAGIC;
	sb->s_time_gran = 1;
	sb->s_maxbytes = MAX_LFS_FILESIZE;
	sb->s_op = &rntfs_super_ops;
	sb->s_xattr = rntfs_xattr_handlers;
	sb->s_fs_info = mount;
	rc = rntfs_setup_journal(sb, mount, fc->fs_private);
	if (rc)
		goto fail;
	set_default_d_op(sb, &rntfs_dops);
	root = rntfs_iget(sb, 5, &root_info);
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
static void __exit rntfs_exit(void) { unregister_filesystem(&rntfs_type); }
module_init(rntfs_init);
module_exit(rntfs_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Experimental Rust NTFS reader and opt-in data overwrite prototype");
MODULE_ALIAS_FS(RNTFS_NAME);
