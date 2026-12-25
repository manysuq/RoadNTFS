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
#include <linux/statfs.h>
#include <linux/sched/signal.h>
#include <linux/resource.h>
#include <linux/timekeeping.h>
#include <linux/math64.h>
#include <linux/rcupdate.h>
#include <linux/unaligned.h>
#include <linux/delayed_call.h>
#include <linux/capability.h>

#define RNTFS_NAME "rustntfs"
#define RNTFS_MAGIC 0x52544e46
#define RNTFS_SCRATCH 4096
#define RNTFS_BATCH (128 * 1024)
#define UPCASE_BYTES 131072
#define RNTFS_RETIRED_BYTES 8192
#define RNTFS_LARGE_MAP_BUDGET (32UL * 1024 * 1024)
#define RNTFS_MAP_SIZE_LIMIT (128UL * 1024)
#define RNTFS_NT_EPOCH 11644473600LL
#define RNTFS_TICK_HZ 10000000ULL
struct rntfs_sb;
struct rntfs_inode_times {
	struct timespec64 birth;
	u8 valid_mask;
};
struct rntfs_file_data {
	struct rntfs_inode_times times;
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
	atomic_t opens; /* journal-only open handles */
};
/* Snapshot ownership follows its directory inode (and thus VFS reclaim).
 * A mount-wide budget prevents adversarial directories consuming unbounded
 * memory. Never cache mutable namespaces: only immutable RO mounts.
 */
#define RNTFS_DIR_CACHE_BUDGET (4 * 1024 * 1024)
#define RNTFS_LARGE_INDEX_BUDGET (16UL * 1024 * 1024)
#define RNTFS_LARGE_INDEX_LIMIT (544UL * 1024)
#define RNTFS_DIR_CACHE_LIMIT 4096
#define RNTFS_DIR_PREFIX_WORDS 32
#define RNTFS_DIR_CACHE_NAMES (1024 * 1024)
struct rntfs_dir_data {
	struct rntfs_inode_times times;
	struct mutex lock;
	void *entries;
	u8 *names;
	size_t bytes, count, name_capacity;
	u16 folded_prefix[RNTFS_DIR_PREFIX_WORDS];
	size_t folded_prefix_len;
	bool disabled;
	atomic_t opens;
};
struct rntfs_fs_stats {
    u64 cluster_size, clusters, free_clusters, records, free_records, serial;
};
static_assert(sizeof(struct rntfs_fs_stats) == 48);
/* Opt-in buffered journal data mode. One logical full-block window per
 * mount, with two bounded heap buffers (active image and merge/undo work).
 * The inode reference and every pending field are protected by write_lock.
 * No pending data is represented by dirty VFS folios. */
#define RNTFS_RAW_DEFAULT_SLOTS (RNTFS_BATCH / RNTFS_SCRATCH)
#define RNTFS_RAW_MAX_SLOTS 128
static_assert(RNTFS_RAW_MAX_SLOTS <= U8_MAX);
/* Large physical batches use a mount-preallocated workspace, not a huge
 * kernel stack array or a post-accept allocation that may fail. */
struct rntfs_raw_batch {
    struct buffer_head *bhs[RNTFS_RAW_MAX_SLOTS];
    u64 offsets[RNTFS_RAW_MAX_SLOTS];
    u8 order[RNTFS_RAW_MAX_SLOTS];
};
struct rntfs_raw_slot {
    u64 logical, physical;
    u16 lo, hi; /* exact requested coverage for Rust revalidation */
};
struct rntfs_raw_pending {
    size_t capacity;
    struct rntfs_raw_batch *large_batch;
    struct rntfs_raw_slot slots[];
};
struct rntfs_pending {
    struct inode *inode;
    u64 start, end, aligned;
    size_t blocks;
    /* Strict undo-journal stays at the original 32 contiguous blocks. */
    u64 plan[RNTFS_BATCH / RNTFS_SCRATCH];
    struct rntfs_raw_pending *raw;
    u8 *bytes, *work, *header;
};

struct rntfs_sb {
	struct rntfs_fs_stats ro_stats;
	bool ro_stats_valid;
	atomic_long_t large_maps;
	void *parser;
	u8 *upcase;
	bool experimental_overwrite;
    bool deferred_data;
    bool buffered_data;
    bool buffered_dirty; /* complete/partial submitted raw writes need flush */
	bool write_failed;
	void *journal;
	u64 journal_number;
	u8 *retired; /* freed MFT slots not reused until remount */
	struct mutex write_lock;
    struct rntfs_pending pending;
	atomic_long_t dir_cache_bytes;
	atomic_long_t large_index_bytes;
	/* Advisory readonly MFT prefetch history. Races only alter window size;
	 * every chosen range is independently bounded by Rust and checked here. */
	u64 mft_window_last;
	u8 mft_window_streak;
};
struct rntfs_context {
	bool filled_super; /* this fs_context initialized a new superblock */
	bool experimental_overwrite;
	bool experimental_journal;
	bool initialize_journal;
    bool deferred_data;
    bool buffered_data;
    unsigned int buffered_slots; /* 0 requests the stable default */
	bool initialize_mft_spare;
};

struct rntfs_info {
	u64 size;
	u16 sequence;
	u8 directory;
	u8 reserved[3]; /* [0] reparse; [1] SI time-valid bits */
	u16 nlink; /* checked non-DOS FILE_NAME count for regular/link inodes */
	u64 times[4]; /* creation, data change, MFT change, access */
};
static_assert(sizeof(struct rntfs_info) == 48);
extern size_t rntfs_compression_unit(const void *);
extern int rntfs_read_compressed(void *, const void *, const void *, u64, u8 *, size_t, u8 *, u8 *, size_t, u64 *);
extern size_t rntfs_state_size(void);
extern int rntfs_open(void *, void *, u64, u8 *, size_t);
extern int rntfs_open_recovery(void *, void *, u64, u8 *, size_t);
extern u64 rntfs_record_count(const void *);
extern int rntfs_requires_ro(const void *);
extern size_t rntfs_statfs_workspace_size(void);
extern int rntfs_statfs_values(void *, const void *, u8 *, size_t, u8 *, size_t, int, struct rntfs_fs_stats *);
extern int rntfs_info(void *, const void *, u64, u8 *, size_t, struct rntfs_info *);
extern int rntfs_readlink(void *, const void *, u64, u16, u8 *, u8 *);
extern size_t rntfs_stream_workspace_size(int);
extern size_t rntfs_stream_scratch_size(void);
extern size_t rntfs_security_workspace_size(void);
extern int rntfs_security_get(void *, const void *, u64, u16, u32, u8 *, u8 *, size_t, u8 *, size_t);
extern int rntfs_stream_list(void *, const void *, u64, u16, u8 *, u8 *, size_t);
extern int rntfs_stream_get(void *, const void *, u64, u16, const u8 *, size_t, u8 *, u8 *, size_t, void *, size_t);
extern size_t rntfs_index_workspace_size(void);
extern size_t rntfs_index_next_workspace_size(size_t);
extern size_t rntfs_dir_cache_entry_size(void);
extern int rntfs_dir_cache_capacity(void *, const void *, u64, u16, u8 *, u8 *, size_t *);
extern int rntfs_collect_dir_cache(void *, const void *, u64, u16,
				  const u8 *, u8 *, u8 *, size_t, void *, size_t, u8 *, size_t, u16 *, size_t, size_t *);
extern int rntfs_cached_dir_lookup(void *, const void *, u64, u16,
				  const u8 *, const u8 *, size_t,
				  const void *, size_t, const u8 *, size_t, const u16 *, size_t, u8 *, u64 *, struct rntfs_info *);
extern int rntfs_cached_dir_iterate(const void *, size_t, const u8 *, size_t, u64, void *);

extern int rntfs_index_iterate(void *, const void *, u64, u16, u64, u8 *, u8 *, size_t, void *);
extern int rntfs_index_lookup(void *, const void *, u64, u16, const u8 *, const u8 *,
			      size_t, u8 *, u8 *, u8 *, size_t, u64 *, struct rntfs_info *);
int rntfs_emit_index(void *ctx, u64 record, const u8 *name, size_t len, u8 directory);
extern int rntfs_file_read(void *, const void *, u64, u16, u64, u8 *, size_t,
			   u8 *, size_t);
extern size_t rntfs_file_state_size(void);
extern size_t rntfs_file_state_grow(size_t);
extern int rntfs_cache_file(void *, const void *, u64, u16, u8 *, void *, size_t, u8 *);
extern size_t rntfs_file_state_ro_size(void);
extern int rntfs_cache_file_checked_record(const void *, u16, const u8 *, void *, size_t, u8 *, size_t);
extern int rntfs_verify_overwrite(void *, const void *, const void *, u64, u16, u8 *, u8 *);
extern int rntfs_map_direct_read(const void *, const void *, u64, size_t, u64 *);
extern int rntfs_map_direct_span(const void *, const void *, u64, size_t, u64 *, u64 *);
extern int rntfs_map_direct_tail(const void *, const void *, u64, size_t, size_t, u64 *, size_t *, size_t *);
extern u32 rntfs_preferred_folio_order(const void *, size_t, u32);
extern int rntfs_plan_overwrite(const void *, const void *, u64, u64, size_t, u64 *, size_t);
extern size_t rntfs_journal_state_size(void);
extern size_t rntfs_metadata_workspace_size(size_t);
extern int rntfs_journal_reserved(void *, const void *, const u8 *, u8 *, u8 *, u8 *);
extern int rntfs_journal_attach(void *, void *, const u8 *, u8 *, u8 *, u8 *, u8 *, u8 *, void *, u8, u8, u64 *);
extern int rntfs_journal_transact(void *, const void *, const void *, void *, u64, u16, u64, size_t, const u64 *, size_t, const u8 *, u8 *, u8 *);
extern int rntfs_resident_prepare(void *, const void *, const void *, u64, u16, u64, size_t, const u8 *, u8 *, u64 *);
extern int rntfs_resident_commit(void *, const void *, void *, u64, u16, u64, size_t, const u8 *, const u64 *, u8 *);
extern int rntfs_create_prepare(void *, const void *, const void *, const u8 *, u64, u16, const u8 *, size_t, u64, const u8 *, u8, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_create_commit(void *, const void *, void *, u64, u16, u64, u16, u8, const u8 *, const u64 *, u8 *);
extern size_t rntfs_index_create_workspace_size(void);
extern int rntfs_index_root_promote(void *, const void *, void *, const u8 *, u64, u16, const u8 *, size_t, const u8 *, u8 *, u8 *, u8 *, u8 *);
extern int rntfs_index_deep_split(void *, const void *, void *, const u8 *, u64, u16, const u8 *, size_t, const u8 *, u8 *, u8 *, u8 *, u8 *);
extern int rntfs_index_split(void *, const void *, void *, const u8 *, u64, u16, const u8 *, size_t, const u8 *, u8 *, u8 *, u8 *, u8 *);
extern int rntfs_index_promote(void *, const void *, void *, const u8 *, u64, u16, const u8 *, size_t, const u8 *, u8 *, u8 *, u8 *, u8 *);
extern int rntfs_index_separator_unlink(void *, const void *, void *, const u8 *, u64, u16, u64, u16, u8 *, u8 *, u8 *, u8 *);
extern int rntfs_index_allocated_separator_rename(void *, const void *, void *, const u8 *, u64, u16, u64, u16, const u8 *, size_t, u64, u8 *, u8 *, u8 *, u8 *);
extern int rntfs_index_allocated_separator_resize(void *, const void *, void *, const u8 *, u64, u16, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u8 *, u8 *);
extern int rntfs_index_separator_rename(void *, const void *, void *, const u8 *, u64, u16, u64, u16, const u8 *, size_t, u64, u8 *, u8 *, u8 *, u8 *);
extern int rntfs_index_separator_resize(void *, const void *, void *, const u8 *, u64, u16, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u8 *, u8 *);
extern int rntfs_index_crossleaf_rename(void *, const void *, void *, const u8 *, u64, u16, u64, u16, const u8 *, size_t, u64, u8 *, u8 *, u8 *, u8 *);
extern int rntfs_index_name_edit(void *, const void *, void *, const u8 *, u64, u16, u64, u16, const u8 *, size_t, u64, u8, u8, u8 *, u8 *, u8 *, u8 *);
extern int rntfs_index_resize(void *, const void *, void *, const u8 *, u64, u16, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u8 *, u8 *);
extern int rntfs_index_create(void *, const void *, void *, const u8 *, u64, u16, const u8 *, size_t, u64, const u8 *, u8, u8 *, u8 *, u8 *, u64 *, u16 *, u8 *);
extern int rntfs_resize_prepare(void *, const void *, const void *, u64, u16, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_resize_commit(void *, const void *, void *, u64, u16, u64, u16, u64, u64, size_t, const u8 *, const u64 *, u8 *);
extern int rntfs_resident_resize_cache(void *, u64);
extern int rntfs_namespace_change(void *, const void *, void *, const u8 *, u64, u16, u64, u16, const u8 *, size_t, u64, u8, u8 *, u8 *, u8 *);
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
extern int rntfs_times_change(void *, const void *, void *, u64, u16, u64, u64, u64, u64, u8 *, u8 *, u8 *);
extern int rntfs_two_prepare(void *, const void *, const void *, u64, u16, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_two_commit(void *, const void *, void *, u64, u16, u64, u16, u64, u64, size_t, const u8 *, const u64 *, u8 *);
extern int rntfs_two_refresh(void *, const void *, void *, u64, u16, u64, u64, u64, u8 *, u8 *);
extern int rntfs_mapped_prepare(void *, const void *, const void *, u64, u16, size_t, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_mapped_commit(void *, const void *, void *, u64, u16, u64, u16, size_t, u64, u64, size_t, const u8 *, const u64 *, u8 *);
extern int rntfs_mapped_refresh(void *, const void *, void *, u64, u16, size_t, size_t, u64, const u64 *, u8 *, u8 *);
extern int rntfs_bulk_prepare(void *, const void *, const void *, const void *, u64, u16, size_t, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_bulk_commit(void *, const void *, void *, u64, u16, u64, u16, size_t, u64, u64, size_t, const u8 *, const u64 *, u8 *, u8 *);
extern int rntfs_bulk_refresh(void *, const void *, void *, u64, u16, size_t, size_t, u64, const u64 *, u8 *, u8 *);
extern int rntfs_many_prepare(void *, const void *, const void *, u64, u16, size_t, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_many_commit(void *, const void *, void *, u64, u16, u64, u16, size_t, u64, u64, size_t, const u8 *, const u64 *, u8 *);
extern int rntfs_free_many_prepare(void *, const void *, const void *, u64, u16, size_t, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_free_many_commit(void *, const void *, void *, u64, u16, u64, u16, size_t, const u8 *, const u64 *, u8 *);
extern int rntfs_free_many_refresh(void *, const void *, void *, u64, u16, size_t, const u64 *, u8 *, u8 *);
extern int rntfs_tail_prepare(void *, const void *, const void *, u64, u16, size_t, u64, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_tail_commit(void *, const void *, void *, u64, u16, u64, u16, size_t, u64, const u8 *, const u64 *, u8 *);
extern int rntfs_tail_refresh(void *, const void *, void *, u64, u16, size_t, u64, const u64 *, u8 *, u8 *);
extern int rntfs_unlink_many(void *, const void *, void *, const u8 *, void *, u64, u16, u64, u16, size_t, u8 *, u8 *, u8 *);
extern int rntfs_index_nr_unlink(void *, const void *, void *, const u8 *, void *, u64, u16, u64, u16, size_t, u8 *, u8 *, u8 *, u8 *);


extern int rntfs_hardlink_change(void *, const void *, void *, const u8 *, u64, u16, u64, u16, const u8 *, size_t, u64, u8, u8 *, u8 *, u8 *, u8);
extern int rntfs_namespace_move(void *, const void *, void *, const u8 *, u64, u16, u64, u16, u64, u16, const u8 *, size_t, u64, u8 *, u8 *, u8 *, u8);
int rntfs_write_disk_raw(void *, u64, const u8 *, size_t);
int rntfs_write_disk_run(void *, u64, const u8 *, size_t);
int rntfs_write_disk_blocks(void *, const u64 *, size_t, const u8 *);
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

/* Batch only actual requested contiguous metadata reads on immutable RO
 * mounts. Unlike speculative readahead, all buffer heads stay referenced
 * until every submitted read has completed and each requested block is checked.
 * Do not retry a failed block via sb_bread and accidentally hide that error. */
#define RNTFS_META_READ_BHS 32
static int rntfs_read_disk_batches(struct super_block *sb, u64 off, u8 *dst,
                                  size_t count)
{
    struct buffer_head *bhs[RNTFS_META_READ_BHS];

    while (count) {
        size_t inner = off & (sb->s_blocksize - 1);
        size_t span = min_t(size_t, count,
                            RNTFS_META_READ_BHS * (size_t)sb->s_blocksize - inner);
        unsigned int nr = DIV_ROUND_UP(inner + span, sb->s_blocksize);
        sector_t first = off >> sb->s_blocksize_bits;
        unsigned int acquired = 0, i;
        size_t copied = 0;
        int rc = -EIO;

        for (; acquired < nr; acquired++) {
            bhs[acquired] = sb_getblk(sb, first + acquired);
            if (!bhs[acquired])
                goto release;
        }
        bh_read_batch(nr, bhs);
        /* The kernel batch API force-locks and queues all buffers, but
         * does not wait for completion. Drain every held reference even
         * if an earlier read failed, then check the completed results. */
        for (i = 0; i < nr; i++)
            wait_on_buffer(bhs[i]);
        for (i = 0; i < nr; i++)
            if (!buffer_uptodate(bhs[i]))
                goto release;
        for (i = 0; i < nr; i++) {
            size_t n = min_t(size_t, span - copied, sb->s_blocksize - inner);
            memcpy(dst + copied, bhs[i]->b_data + inner, n);
            copied += n;
            inner = 0;
        }
        rc = 0;
release:
        for (i = 0; i < acquired; i++)
            brelse(bhs[i]);
        if (rc)
            return rc;
        off += span;
        dst += span;
        count -= span;
    }
    return 0;
}

/* Called only by the synchronous parser in process context. No user pointer
 * crosses this interface. The block buffer always stays referenced during copy. */
int rntfs_read_disk(void *ctx, u64 off, u8 *dst, size_t count)
{
	struct super_block *sb = ctx;
	u64 end;
	u64 limit = bdev_nr_bytes(sb->s_bdev);
	if (check_add_overflow(off, (u64)count, &end) || end > limit)
		return -EIO;
	if (sb_rdonly(sb) && count > sb->s_blocksize - (off & (sb->s_blocksize - 1)))
		return rntfs_read_disk_batches(sb, off, dst, count);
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
	struct rntfs_sb *mnt = sb->s_fs_info;
	u64 end, prev;
	u8 streak;
	sector_t block, last;
	size_t inner;
	struct buffer_head *bh;
	struct blk_plug plug;
	int rc;

	if (!count || count > RNTFS_SCRATCH || window < count || window > 128 * 1024 ||
	    check_add_overflow(off, (u64)window, &end) ||
	    end > bdev_nr_bytes(sb->s_bdev))
		return -EIO;
	/* Keep the prior 32KiB for random access. Widen only after two
	 * nearby forward requests; also observe cache hits so sequential
	 * stat/read traffic establishes its history before the next miss.
	 * The lockless hint is intentionally approximate under concurrency. */
	if (mnt && sb_rdonly(sb)) {
		prev = READ_ONCE(mnt->mft_window_last);
		streak = READ_ONCE(mnt->mft_window_streak);
		if (prev && off > prev && off - prev <= 4 * (u64)count)
			streak = min_t(unsigned int, (unsigned int)streak + 1, 2);
		else if (off != prev)
			streak = 0;
		WRITE_ONCE(mnt->mft_window_last, off);
		WRITE_ONCE(mnt->mft_window_streak, streak);
	} else {
		streak = 0;
	}
	if (streak < 2) {
		window = min_t(size_t, window, 32 * 1024);
		/* The originally checked end was at least this large. */
		end = off + window;
	}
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

static const struct inode_operations rntfs_dir_iops, rntfs_file_iops, rntfs_link_iops;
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
		/* Four known-ASCII bytes per validation branch. Fold every byte
		 * through the actual volume table (never ASCII-only case rules).
		 * get_unaligned_le32 is bounded by the remaining name length. */
		for (i = 0; name->len - i >= sizeof(u32); i += sizeof(u32)) {
			u32 word = get_unaligned_le32(name->name + i);
			if (word & 0x80808080U)
				goto utf16;
			folded[i] = get_unaligned_le16(info->upcase + 2 * (u8)word);
			folded[i + 1] = get_unaligned_le16(info->upcase + 2 * (u8)(word >> 8));
			folded[i + 2] = get_unaligned_le16(info->upcase + 2 * (u8)(word >> 16));
			folded[i + 3] = get_unaligned_le16(info->upcase + 2 * (u8)(word >> 24));
		}
		for (; i < name->len; i++) {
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
		/* Most warm path components are byte-identical ASCII. Skip
		 * only complete equal ASCII words; a differing byte or any
		 * high bit falls back to the original checked comparison.
		 * Never read beyond either qstr, and never bypass UTF-8 checks. */
		for (i = 0; len - i >= sizeof(u64); i += sizeof(u64)) {
			u64 a = get_unaligned((const u64 *)(name + i));
			u64 b = get_unaligned((const u64 *)(target->name + i));
			if ((a ^ b) || (a & 0x8080808080808080ULL))
				break;
		}
		for (; i < len; i++) {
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
		kvfree(data->parser);
		if (data->parser_charge)
			atomic_long_sub(data->parser_charge, &data->mount->large_maps);
		kfree(data);
	}
}

/* Divide the nonnegative NTFS tick count before subtracting the epoch.
 * This preserves a normalized positive nanosecond remainder for pre-1970
 * dates and avoids underflow/overflow even at the signed NTFS time limit. */
static struct timespec64 rntfs_ntfs_timestamp(u64 ticks)
{
	u32 remainder;
	u64 seconds = div_u64_rem(ticks, RNTFS_TICK_HZ, &remainder);

	return (struct timespec64) {
		.tv_sec = (s64)seconds - RNTFS_NT_EPOCH,
		.tv_nsec = (long)remainder * 100,
	};
}
static bool rntfs_time_valid(const struct rntfs_info *info, unsigned int i)
{
	return i < ARRAY_SIZE(info->times) && (info->reserved[1] & BIT(i)) &&
	       info->times[i] <= S64_MAX;
}
static struct timespec64 rntfs_time_or_unknown(const struct rntfs_info *info,
					     unsigned int i)
{
	if (!rntfs_time_valid(info, i))
		return (struct timespec64) {};
	return rntfs_ntfs_timestamp(info->times[i]);
}
static void rntfs_init_inode_times(struct inode *inode, const struct rntfs_info *info)
{
	inode_set_atime_to_ts(inode, rntfs_time_or_unknown(info, 3));
	inode_set_mtime_to_ts(inode, rntfs_time_or_unknown(info, 1));
	inode_set_ctime_to_ts(inode, rntfs_time_or_unknown(info, 2));
}
static void rntfs_save_birth(struct rntfs_inode_times *times, const struct rntfs_info *info)
{
	unsigned int i;

	times->valid_mask = 0;
	for (i = 0; i < ARRAY_SIZE(info->times); i++)
		if (rntfs_time_valid(info, i))
			times->valid_mask |= BIT(i);
	times->birth = rntfs_time_or_unknown(info, 0);
}
/* Birth time is immutable and stored in existing private inode state; statx
 * never issues a disk read or allocates metadata scratch. POSIX stat receives
 * epoch zero for unknown times, while statx marks known-invalid fields absent. */
static int rntfs_getattr(struct mnt_idmap *idmap, const struct path *path,
			struct kstat *stat, u32 request_mask, unsigned int flags)
{
	struct inode *inode = d_inode(path->dentry);
	const struct rntfs_inode_times *times = NULL;

	generic_fillattr(idmap, request_mask, inode, stat);
	if (inode->i_private) {
		if (S_ISREG(inode->i_mode))
			times = &((struct rntfs_file_data *)inode->i_private)->times;
		else if (S_ISDIR(inode->i_mode))
			times = &((struct rntfs_dir_data *)inode->i_private)->times;
		else if (S_ISLNK(inode->i_mode))
			times = inode->i_private;
	}
	stat->result_mask &= ~STATX_BTIME;
	if (times) {
		if (!(times->valid_mask & BIT(1)))
			stat->result_mask &= ~STATX_MTIME;
		if (!(times->valid_mask & BIT(2)))
			stat->result_mask &= ~STATX_CTIME;
		if (!(times->valid_mask & BIT(3)))
			stat->result_mask &= ~STATX_ATIME;
		if ((request_mask & STATX_BTIME) && (times->valid_mask & BIT(0))) {
			stat->btime = times->birth;
			stat->result_mask |= STATX_BTIME;
		}
	}
	return 0;
}

static int rntfs_init_file(struct inode *inode, const struct rntfs_info *info,
			   const u8 *checked_record)
{
	struct super_block *sb = inode->i_sb;
	struct rntfs_sb *mount = sb->s_fs_info;
	size_t small = rntfs_file_state_size();
	size_t size = checked_record ? rntfs_file_state_ro_size() : small;
	size_t resident_capacity = RNTFS_SCRATCH;
	struct rntfs_file_data *data = NULL;
	u8 *scratch = NULL;
	u64 blocks;
	int rc = -ENOMEM;
	/* Compact storage must never enter a mutable inode, even if a future
	 * caller mistakenly supplies a checked record in that mode. */
	if (checked_record && (!sb_rdonly(sb) || mount->experimental_overwrite))
		return -EOPNOTSUPP;
	if (!size || size > 4096)
		return -EINVAL;
	data = kzalloc(sizeof(*data), GFP_NOFS);
	if (!checked_record)
		scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!data || (!checked_record && !scratch))
		goto fail;
	data->mount = mount;
	rntfs_save_birth(&data->times, info);
	/* A checked record is supplied only by immutable read-only lookup.
	 * Resident DATA cannot exceed one record. Nonresident data needs no
	 * inline bytes; a one-byte allocation preserves a nonnull pointer for
	 * the checked parser without guessing its mapping type from size. */
	if (checked_record)
		resident_capacity = info->size <= RNTFS_SCRATCH ?
			max_t(size_t, 1, (size_t)info->size) : 1;
	data->resident = kmalloc(resident_capacity, GFP_NOFS);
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
		if (checked_record) {
            rc = rntfs_cache_file_checked_record(mount->parser, info->sequence, checked_record,
                                                  data->parser, size, data->resident,
                                                  resident_capacity);
            if (rc == -EOPNOTSUPP) {
                /* Listed mappings need independent full-record scratch for
                 * extension resolution; never pass a compact buffer there. */
                checked_record = NULL;
                scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
                if (!scratch) { rc = -ENOMEM; goto fail; }
                if (resident_capacity != RNTFS_SCRATCH) {
                    u8 *full = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
                    if (!full) { rc = -ENOMEM; goto fail; }
                    kfree(data->resident);
                    data->resident = full;
                    resident_capacity = RNTFS_SCRATCH;
                }
            }
        }
        if (!checked_record)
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
	atomic_set(&data->opens, 0);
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
	struct inode *inode;
	if (!info->directory && !info->nlink)
		return ERR_PTR(-EIO);
	inode = iget_locked(sb, number);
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
			 info->reserved[0] ? S_IFLNK | 0777 : info->directory ? S_IFDIR | (((struct rntfs_sb *)sb->s_fs_info)->journal ? 0755 : 0555) :
			 S_IFREG | (((struct rntfs_sb *)sb->s_fs_info)->experimental_overwrite ? 0644 : 0444));
	inode->i_generation = info->sequence;
	i_size_write(inode, info->size);
	inode->i_blocks = DIV_ROUND_UP_ULL(info->size, 512);
	rntfs_init_inode_times(inode, info);
	if (info->reserved[0]) {
		struct rntfs_inode_times *times;
		if (!sb_rdonly(sb)) { iget_failed(inode); return ERR_PTR(-EOPNOTSUPP); }
		times = kzalloc(sizeof(*times), GFP_NOFS);
		if (times) {
			rntfs_save_birth(times, info);
			inode->i_private = times;
		}
		set_nlink(inode, info->nlink);
		inode->i_op = &rntfs_link_iops;
	} else if (info->directory) {
		struct rntfs_dir_data *data = NULL;
		if (sb_rdonly(sb) || ((struct rntfs_sb *)sb->s_fs_info)->journal)
			data = kzalloc(sizeof(*data), GFP_NOFS);
		if (!data && ((struct rntfs_sb *)sb->s_fs_info)->journal) {
			iget_failed(inode);
			return ERR_PTR(-ENOMEM);
		}
		if (data) {
			rntfs_save_birth(&data->times, info);
			atomic_set(&data->opens, 0);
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
		set_nlink(inode, info->nlink);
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
						     rntfs_preferred_folio_order(((struct rntfs_file_data *)inode->i_private)->parser, PAGE_SIZE, min_t(unsigned int, MAX_PAGECACHE_ORDER, 4)));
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
/* Common 4K scratch stays unchanged; only a validated larger I30 root
 * requests graduated heap workspace. Charge expanded transient buffers to
 * a per-mount budget so parallel lookup cannot allocate without a bound. */
static void rntfs_free_index_work(struct rntfs_sb *mnt, u8 *work, size_t size)
{
    if (!work) return;
    kvfree(work);
    if (size > rntfs_index_workspace_size()) atomic_long_sub(size,&mnt->large_index_bytes);
}
static int rntfs_grow_index_work(struct super_block *sb, u8 **work, size_t *size)
{
    struct rntfs_sb *mnt = sb->s_fs_info;
    size_t next = rntfs_index_next_workspace_size(*size);
    u8 *fresh;
    if (!sb_rdonly(sb) || !next || next > RNTFS_LARGE_INDEX_LIMIT || next <= *size)
        return -EOPNOTSUPP;
    if (atomic_long_add_return(next,&mnt->large_index_bytes) > RNTFS_LARGE_INDEX_BUDGET) {
        atomic_long_sub(next,&mnt->large_index_bytes);
        return -ENOMEM;
    }
    fresh = kvmalloc(next,GFP_NOFS);
    if (!fresh) { atomic_long_sub(next,&mnt->large_index_bytes); return -ENOMEM; }
    rntfs_free_index_work(mnt,*work,*size);
    *work = fresh;
    *size = next;
    return 0;
}

static struct rntfs_dir_data *rntfs_get_dir_cache(struct inode *parent)
{
	struct super_block *sb = parent->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct rntfs_dir_data *data = parent->i_private;
	size_t entry_size = rntfs_dir_cache_entry_size();
	size_t work_size = rntfs_index_workspace_size(), bytes = 0, name_capacity = 0;
	u8 *scratch = NULL, *work = NULL, *names = NULL;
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
					   parent->i_generation, scratch, work, &name_capacity);
	if (capacity <= 0 || capacity > RNTFS_DIR_CACHE_LIMIT ||
	    !name_capacity || name_capacity > RNTFS_DIR_CACHE_NAMES ||
	    check_mul_overflow(entry_size, (size_t)capacity, &bytes) ||
	    check_add_overflow(bytes, name_capacity, &bytes)) {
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
	names = kvzalloc(name_capacity, GFP_NOFS);
	if (!entries || !names)
		goto out;
    do {
        count = rntfs_collect_dir_cache(sb, mnt->parser, parent->i_ino,
            parent->i_generation, mnt->upcase,scratch, work,work_size,
            entries, capacity, names, name_capacity, data->folded_prefix,
            ARRAY_SIZE(data->folded_prefix), &data->folded_prefix_len);
        if (count != -ENOBUFS) break;
        count = rntfs_grow_index_work(sb,&work,&work_size);
        if (count) break;
    } while (true);
	if (count < 0 || count > capacity ||
	    data->folded_prefix_len > ARRAY_SIZE(data->folded_prefix)) {
		WRITE_ONCE(data->disabled, true);
		goto out;
	}
	data->count = count;
	data->bytes = bytes;
	data->names = names;
	data->name_capacity = name_capacity;
	names = NULL;
	/* Immutable until evict_inode(); readers have an inode reference. */
	smp_store_release(&data->entries, entries);
	entries = NULL;
	reserved = false;
out:
	if (reserved)
		atomic_long_sub(bytes, &mnt->dir_cache_bytes);
	kvfree(entries);
	kvfree(names);
	rntfs_free_index_work(mnt,work,work_size);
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
		if (!parent->i_nlink) { rc = -ESTALE; goto out; }
	}
	cached = rntfs_get_dir_cache(parent);
	if (cached) {
		rc = rntfs_cached_dir_lookup(sb, mount->parser, parent->i_ino,
					     parent->i_generation, mount->upcase,
					     dentry->d_name.name, dentry->d_name.len,
					     cached->entries, cached->count,
					     cached->names, cached->name_capacity,
					     cached->folded_prefix, cached->folded_prefix_len, file_record,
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
        do {
            rc = rntfs_index_lookup(sb, mount->parser, parent->i_ino,
                parent->i_generation, mount->upcase,dentry->d_name.name,
                dentry->d_name.len,dir_record,file_record,workspace,work_size,
                &selected,&selected_info);
            if (rc != -ENOBUFS) break;
            rc = rntfs_grow_index_work(sb,&workspace,&work_size);
            if (rc) break;
        } while (true);
	}
	if (rc == 1 && mount->journal_number != selected)
		inode = rntfs_iget(sb, selected, &selected_info,
				    sb_rdonly(sb) && !mount->experimental_overwrite ? file_record : NULL);
out:
	if (locked)
		mutex_unlock(&mount->write_lock);
	rntfs_free_index_work(mount,workspace,work_size);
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
						cached->names, cached->name_capacity,
						ctx->pos - 2, &emit);
	dir_record = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	workspace = kvmalloc(work_size, GFP_NOFS);
	if (dir_record && workspace) {
		if (mount->journal)
			mutex_lock(&mount->write_lock);
		if (mount->journal && mount->write_failed)
			rc = -EIO;
		else if (mount->journal && !parent->i_nlink)
			rc = -ESTALE;
        else {
            loff_t start = ctx->pos;
            do {
                rc = rntfs_index_iterate(sb,mount->parser,parent->i_ino,
                    parent->i_generation,ctx->pos-2,dir_record,workspace,work_size,&emit);
                if (rc != -ENOBUFS) break;
                if (ctx->pos != start) { rc = -EIO; break; }
                rc = rntfs_grow_index_work(sb,&workspace,&work_size);
                if (rc) break;
            } while (true);
        }
		if (mount->journal)
			mutex_unlock(&mount->write_lock);
	}
	kfree(dir_record);
	rntfs_free_index_work(mount,workspace,work_size);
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
static bool rntfs_folio_phys(struct folio *folio, u64 *phys, u64 *span)
{
	struct inode *inode = folio->mapping->host;
	struct super_block *sb = inode->i_sb;
	const struct rntfs_sb *mnt = sb->s_fs_info;
	const struct rntfs_file_data *data = inode->i_private;
	size_t len = folio_size(folio);
	u64 end;
	unsigned int align = bdev_logical_block_size(sb->s_bdev);
	return rntfs_map_direct_span(mnt->parser, data->parser, folio_pos(folio), len, phys, span) == 1 &&
	       *span >= len &&
	       IS_ALIGNED(*phys, align) && IS_ALIGNED(len, align) &&
	       !check_add_overflow(*phys, (u64)len, &end) &&
	       end <= bdev_nr_bytes(sb->s_bdev);
}

/* A few misaligned logical run boundaries need not turn a large RO
 * folio into several synchronous copies. Preallocate every BIO, prove
 * every sub-range and then submit; a shared completion counter unlocks
 * the folio exactly once (and marks it uptodate only if ALL reads succeed).
 * Sparse, compressed, EOF/unaligned or overly fragmented cases retain
 * the checked synchronous reader. No mutable mapping in this path.
 */
#define RNTFS_MULTI_SPANS 16
struct rntfs_multi_read {
    struct folio *folio;
    atomic_t pending;
    atomic_t failed;
};
static void rntfs_multi_done(struct rntfs_multi_read *state)
{
    if (atomic_dec_and_test(&state->pending)) {
        struct folio *folio = state->folio;
        bool success = !atomic_read(&state->failed);
        kfree(state);
        folio_end_read(folio, success);
    }
}
static void rntfs_multi_end_io(struct bio *bio)
{
    struct rntfs_multi_read *state = bio->bi_private;
    rcu_read_lock();
    if (bio->bi_status)
        atomic_set(&state->failed, 1);
    bio_put(bio);
    rntfs_multi_done(state);
    rcu_read_unlock();
}
static bool rntfs_try_folio_multi(struct folio *folio, blk_opf_t opf)
{
    struct inode *inode = folio->mapping->host;
    struct super_block *sb = inode->i_sb;
    struct rntfs_sb *mnt = sb->s_fs_info;
    struct rntfs_file_data *data = inode->i_private;
    struct rntfs_multi_read *state;
    struct bio *bios[RNTFS_MULTI_SPANS];
    size_t done=0,len=folio_size(folio);
    unsigned int n=0,i,align=bdev_logical_block_size(sb->s_bdev);
    u64 phys,span,end,off;

    if (!sb_rdonly(sb) || !data || data->resident || data->compression_unit ||
        !align || !IS_ALIGNED(len,align) || len>64*1024)
        return false;
    while (done<len) {
        size_t chunk,vecs;
        struct bio *bio;
        if (n==RNTFS_MULTI_SPANS || check_add_overflow((u64)folio_pos(folio),(u64)done,&off) ||
            !IS_ALIGNED(off,align) ||
            rntfs_map_direct_span(mnt->parser,data->parser,off,align,&phys,&span)!=1)
            goto fail;
        chunk=min_t(u64,span,len-done);
        if (!chunk || !IS_ALIGNED(chunk,align) || !IS_ALIGNED(phys,align) ||
            check_add_overflow(phys,(u64)chunk,&end) || end>bdev_nr_bytes(sb->s_bdev))
            goto fail;
        vecs=DIV_ROUND_UP((done%PAGE_SIZE)+chunk,PAGE_SIZE);
        bio=bio_alloc(sb->s_bdev,vecs,opf,GFP_NOWAIT | __GFP_NOWARN);
        if (!bio)
            goto fail;
        bio->bi_iter.bi_sector=phys>>9;
        if (!bio_add_folio(bio,folio,chunk,done)) {
            bio_put(bio);
            goto fail;
        }
        bios[n++]=bio;
        done+=chunk;
    }
    state=kmalloc(sizeof(*state),GFP_NOWAIT | __GFP_NOWARN);
    if (!state)
        goto fail;
    state->folio=folio;
    atomic_set(&state->failed,0);
    // A caller-owned sentinel protects state until every BIO is submitted,
    // including completions which run synchronously inside submit_bio.
    atomic_set(&state->pending,n+1);
    pr_debug("rustntfs: multi-folio submitted pos=%lld bytes=%zu spans=%u\n",
             (long long)folio_pos(folio), len, n);
    for (i=0;i<n;i++) {
        bios[i]->bi_private=state;
        bios[i]->bi_end_io=rntfs_multi_end_io;
        submit_bio(bios[i]);
    }
    rntfs_multi_done(state);
    return true;
fail:
    while (n)
        bio_put(bios[--n]);
    return false;
}

/*
 * A readonly partial EOF folio can be read directly through the last
 * allocated logical block, with the entire invalid tail cleared while
 * it is still locked and not uptodate. No mutable mapping, uninitialized
 * extent, sparse run, or compression here. The completion owns no
 * inode/parser/superblock pointer. Failed BIOs never publish the folio.
 */
struct rntfs_tail_read {
    struct folio *folio;
    size_t valid;
};
static void rntfs_tail_end_io(struct bio *bio)
{
    struct rntfs_tail_read *state = bio->bi_private;
    struct folio *folio = state->folio;
    bool success = !bio->bi_status;
    rcu_read_lock();
    // Includes both bytes received beyond EOF in the last sector and
    // folio bytes not covered by the BIO.
    folio_zero_segment(folio, state->valid, folio_size(folio));
    bio_put(bio);
    kfree(state);
    folio_end_read(folio, success);
    rcu_read_unlock();
}
static bool rntfs_try_folio_tail(struct folio *folio, blk_opf_t opf)
{
    struct inode *inode = folio->mapping->host;
    struct super_block *sb = inode->i_sb;
    struct rntfs_sb *mnt = sb->s_fs_info;
    struct rntfs_file_data *data = inode->i_private;
    struct rntfs_tail_read *state;
    struct bio *bio;
    size_t size = folio_size(folio), transfer, valid;
    u64 phys, end, pos = folio_pos(folio);
    loff_t eof = i_size_read(inode);
    unsigned int align = bdev_logical_block_size(sb->s_bdev);
    if (!sb_rdonly(sb) || !data || data->resident || data->compression_unit ||
        !align || eof <= 0 || pos >= eof || eof - pos >= size ||
        rntfs_map_direct_tail(mnt->parser, data->parser, pos, size, align,
                              &phys, &transfer, &valid) != 1 ||
        valid != eof - pos || !valid || valid >= size ||
        transfer < valid || transfer > size ||
        !IS_ALIGNED(phys, align) || !IS_ALIGNED(transfer, align) ||
        check_add_overflow(phys, (u64)transfer, &end) ||
        end > bdev_nr_bytes(sb->s_bdev))
        return false;
    state = kmalloc(sizeof(*state), GFP_NOWAIT | __GFP_NOWARN);
    if (!state)
        return false;
    bio = bio_alloc(sb->s_bdev, DIV_ROUND_UP(transfer, PAGE_SIZE),
                    opf, GFP_NOWAIT | __GFP_NOWARN);
    if (!bio)
        goto free_state;
    bio->bi_iter.bi_sector = phys >> 9;
    if (!bio_add_folio(bio, folio, transfer, 0)) {
        bio_put(bio);
        goto free_state;
    }
    state->folio = folio;
    state->valid = valid;
    bio->bi_private = state;
    bio->bi_end_io = rntfs_tail_end_io;
    submit_bio(bio);
    return true;
free_state:
    kfree(state);
    return false;
}

static int rntfs_read_folio(struct file *file, struct folio *folio)
{
	struct super_block *sb = folio->mapping->host->i_sb;
	struct bio *bio;
	u64 phys, span;
	u8 *scratch;
	int rc;
	if (rntfs_folio_phys(folio, &phys, &span)) {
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
	if (rntfs_try_folio_tail(folio, REQ_OP_READ) ||
	    rntfs_try_folio_multi(folio, REQ_OP_READ))
		return 0;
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
	struct blk_plug plug;
	bool plugging = false;
	u8 *scratch = NULL;
	size_t bytes = 0;
	unsigned int n = 0;
	u64 prev_end = 0, phys, end, span;

	while ((folio = readahead_folio(rac)) != NULL) {
		size_t len = folio_size(folio);
		bool direct = rntfs_folio_phys(folio, &phys, &span) &&
			!check_add_overflow(phys, (u64)len, &end);
		if (bio && (!direct || phys != prev_end || n == RNTFS_READ_VECS ||
					len > RNTFS_READ_BATCH - bytes)) {
			rntfs_finish_read(bio);
			bio = NULL; n = 0; bytes = 0;
		}
		if (direct) {
			if (!plugging) { blk_start_plug(&plug); plugging = true; }
			// Try extending current physical BIO, then start a correctly
			// sized BIO for this run. Discontinuous 4K spans no longer
			// reserve 128 bvecs or synchronously copy an oversized folio.
			if (bio && bio_add_folio(bio, folio, len, 0)) {
				n++; prev_end = end; bytes += len; continue;
			}
			if (bio) { rntfs_finish_read(bio); bio = NULL; n = 0; bytes = 0; }
			span = min_t(u64, span, RNTFS_READ_BATCH);
			bio = bio_alloc(sb->s_bdev, DIV_ROUND_UP(span, PAGE_SIZE), REQ_OP_READ | REQ_RAHEAD, GFP_NOFS);
			if (bio) {
				bio->bi_iter.bi_sector = phys >> 9;
				if (bio_add_folio(bio, folio, len, 0)) {
					n = 1; prev_end = end; bytes = len; continue;
				}
				bio_put(bio); bio = NULL;
			}
		}
		if (!direct) {
			if (!plugging) { blk_start_plug(&plug); plugging = true; }
			if (rntfs_try_folio_tail(folio, REQ_OP_READ | REQ_RAHEAD) ||
			    rntfs_try_folio_multi(folio, REQ_OP_READ | REQ_RAHEAD))
				continue;
		}
		// Synchronous sparse/partial/compressed fallback must not wait
		// behind our own queued plug. Dispatch previous async work first.
		if (plugging) { blk_finish_plug(&plug); plugging = false; }
		if (!scratch) scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
		if (scratch) rntfs_fill_folio(folio, scratch);
		else folio_unlock(folio);
	}
	if (bio) rntfs_finish_read(bio);
	if (plugging) blk_finish_plug(&plug);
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

/* Journal or explicitly non-atomic raw-buffered batch write. A complete block buffer remains coherent with
 * metadata reads through the buffer-head cache. All refs and dirty-state
 * checks precede mutation; submit all under a plug, then wait EVERY buffer
 * (including failures) before returning. PREPARED covers arbitrary partial
 * completion; do not use this path for ordinary short-write semantics. */
static int rntfs_write_disk_batch_work(void *ctx, u64 base, const u64 *plan,
                                  size_t n, const u8 *src,
                                  struct buffer_head **bhs, u64 *offsets,
                                  u8 *order, size_t capacity)
{
    struct super_block *sb = ctx;
    const struct rntfs_sb *mnt = sb->s_fs_info;
    struct blk_plug plug;
    size_t i, j, refs = 0, locked = 0;
    u64 end;
    int rc = -EIO;
    if (!mnt || !mnt->experimental_overwrite ||
        (!mnt->journal && !mnt->buffered_data) || sb_rdonly(sb) ||
        bdev_read_only(sb->s_bdev) || sb->s_blocksize != RNTFS_SCRATCH ||
        !src || !n || n > capacity)
        return -EIO;
    /* Validate every physical target and sort lock order first. Plan order
     * is preserved for source bytes, never used as a durability promise. */
    for (i = 0; i < n; i++) {
        if (plan)
            offsets[i] = plan[i];
        else if (check_add_overflow(base, (u64)i * RNTFS_SCRATCH, &offsets[i]))
            return -EIO;
        if (!IS_ALIGNED(offsets[i], RNTFS_SCRATCH) ||
            check_add_overflow(offsets[i], (u64)RNTFS_SCRATCH, &end) ||
            end > bdev_nr_bytes(sb->s_bdev))
            return -EIO;
        j = i;
        while (j && offsets[order[j - 1]] > offsets[i]) {
            order[j] = order[j - 1];
            j--;
        }
        if (j && offsets[order[j - 1]] == offsets[i])
            return -EIO;
        order[j] = i;
    }
    if (n == 1)
        return rntfs_write_disk_raw(ctx, offsets[0], src, RNTFS_SCRATCH);
    for (i = 0; i < n; i++) {
        bhs[i] = sb_getblk(sb, offsets[i] >> sb->s_blocksize_bits);
        if (!bhs[i]) { rc = -ENOMEM; goto out; }
        refs++;
    }
    for (i = 0; i < n; i++) {
        struct buffer_head *bh = bhs[order[i]];
        lock_buffer(bh);
        locked++;
        if (buffer_dirty(bh))
            goto out;
    }
    for (i = 0; i < n; i++) {
        memcpy(bhs[i]->b_data, src + i * RNTFS_SCRATCH, RNTFS_SCRATCH);
        clear_buffer_write_io_error(bhs[i]);
        set_buffer_uptodate(bhs[i]);
        mark_buffer_dirty(bhs[i]);
    }
    while (locked)
        unlock_buffer(bhs[order[--locked]]);
    blk_start_plug(&plug);
    for (i = 0; i < n; i++) {
        /* Marker-free raw data has no write-order promise inside an
         * undurable batch. Submit adjacent physical targets consecutively
         * to let the block layer merge them; source bytes remain indexed
         * by their original plan. Journal batches keep their old order. */
        size_t at = mnt->buffered_data && !mnt->journal ? order[i] : i;
        write_dirty_buffer(bhs[at], REQ_SYNC);
    }
    blk_finish_plug(&plug);
    rc = 0;
    for (i = 0; i < n; i++) {
        wait_on_buffer(bhs[i]);
        if (!buffer_uptodate(bhs[i]) || buffer_write_io_error(bhs[i]) ||
            buffer_dirty(bhs[i])) {
            lock_buffer(bhs[i]);
            clear_buffer_uptodate(bhs[i]);
            unlock_buffer(bhs[i]);
            rc = -EIO;
        }
    }
out:
    while (locked)
        unlock_buffer(bhs[order[--locked]]);
    while (refs)
        brelse(bhs[--refs]);
    return rc;
}

static int rntfs_write_disk_batch(void *ctx, u64 base, const u64 *plan,
                                  size_t n, const u8 *src)
{
    struct super_block *sb = ctx;
    struct rntfs_sb *mnt = sb->s_fs_info;
    struct buffer_head *bhs[RNTFS_BATCH / RNTFS_SCRATCH];
    u64 offsets[RNTFS_BATCH / RNTFS_SCRATCH];
    u8 order[RNTFS_BATCH / RNTFS_SCRATCH];

    if (n <= ARRAY_SIZE(bhs))
        return rntfs_write_disk_batch_work(ctx,base,plan,n,src,bhs,offsets,
                                          order,ARRAY_SIZE(bhs));
    /* Only marker-free RAW buffered mode can exceed the existing journal
     * transaction limit. Every submitted buffer is still waited upon. */
    if (!mnt || !mnt->buffered_data || mnt->journal || !mnt->pending.raw ||
        !mnt->pending.raw->large_batch || n > mnt->pending.raw->capacity ||
        n > RNTFS_RAW_MAX_SLOTS || !plan)
        return -EINVAL;
    lockdep_assert_held(&mnt->write_lock);
    return rntfs_write_disk_batch_work(ctx,base,plan,n,src,
               mnt->pending.raw->large_batch->bhs,
               mnt->pending.raw->large_batch->offsets,
               mnt->pending.raw->large_batch->order,
               mnt->pending.raw->capacity);
}

int rntfs_write_disk_run(void *ctx, u64 off, const u8 *src, size_t len)
{
    if (!len || len > RNTFS_BATCH || !IS_ALIGNED(len, RNTFS_SCRATCH))
        return -EIO;
    return rntfs_write_disk_batch(ctx, off, NULL, len / RNTFS_SCRATCH, src);
}

int rntfs_write_disk_blocks(void *ctx, const u64 *plan, size_t count,
                            const u8 *src)
{
    if (!plan)
        return -EINVAL;
    return rntfs_write_disk_batch(ctx, 0, plan, count, src);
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
#define RNTFS_MAX_BULK_CLUSTERS 12
#define RNTFS_MAX_BULK_SIZE (RNTFS_MAX_BULK_CLUSTERS * RNTFS_SCRATCH)
#define RNTFS_MAX_BULK_BLOCKS (RNTFS_MAX_BULK_CLUSTERS + 4)
#define RNTFS_MAX_MAPPED_BLOCKS 7
#define RNTFS_MAX_MANY_BLOCKS 8

static int rntfs_ticks(struct timespec64 time, u64 *out)
{
    s64 seconds;
    if (time.tv_sec < -RNTFS_NT_EPOCH || time.tv_nsec < 0 ||
        time.tv_nsec >= NSEC_PER_SEC ||
        check_add_overflow((s64)time.tv_sec, (s64)RNTFS_NT_EPOCH, &seconds) ||
        check_mul_overflow((u64)seconds, (u64)RNTFS_TICK_HZ, out) ||
        check_add_overflow(*out, (u64)time.tv_nsec / 100, out) ||
        *out > S64_MAX)
        return -EOVERFLOW;
    return 0;
}
static int rntfs_time100ns(u64 *out)
{
    struct timespec64 now;
    ktime_get_real_ts64(&now);
    return rntfs_ticks(now, out);
}

static bool rntfs_staging_enabled(const struct rntfs_sb *mnt)
{
    return mnt->deferred_data || mnt->buffered_data;
}

/* Marker-free raw mode has no contiguous logical journal record to
 * maintain. Validate each independently covered logical block, invalidate
 * only the affected cache runs, and submit one arbitrary physical batch.
 * No hardware flush here, even if all submitted blocks complete. */
static int rntfs_drain_raw_locked(struct rntfs_sb *mnt, struct inode *inode,
                                   struct rntfs_file_data *data,
                                   struct address_space *mapping)
{
    struct rntfs_pending *p = &mnt->pending;
    struct rntfs_raw_pending *raw = p->raw;
    struct super_block *sb = inode->i_sb;
    u64 plan[RNTFS_RAW_MAX_SLOTS];
    u8 order[RNTFS_RAW_MAX_SLOTS];
    size_t i, j;
    u64 size = i_size_read(inode);
    int rc;

    if (!raw || !p->blocks || p->blocks > raw->capacity ||
        p->blocks > ARRAY_SIZE(order))
        return -EINVAL;
    for (i = 0; i < p->blocks; i++) {
        const struct rntfs_raw_slot *slot = &raw->slots[i];
        u64 first, stop, checked;
        if (!IS_ALIGNED(slot->logical, RNTFS_SCRATCH) ||
            slot->lo >= slot->hi || slot->hi > RNTFS_SCRATCH ||
            check_add_overflow(slot->logical, (u64)slot->lo, &first) ||
            check_add_overflow(slot->logical, (u64)slot->hi, &stop) ||
            stop > size)
            return -EUCLEAN;
        rc = rntfs_plan_overwrite(mnt->parser, data->parser, inode->i_ino,
                                  first, stop - first, &checked, 1);
        if (rc)
            return rc;
        if (checked != slot->physical)
            return -EUCLEAN;
        plan[i] = checked;
        for (j = 0; j < i; j++)
            if (plan[j] == checked || raw->slots[j].logical == slot->logical)
                return -EUCLEAN;
        j = i;
        while (j && raw->slots[order[j - 1]].logical > slot->logical) {
            order[j] = order[j - 1];
            j--;
        }
        order[j] = i;
    }
    filemap_invalidate_lock(mapping);
    i = 0;
    rc = 0;
    while (i < p->blocks) {
        u64 start = raw->slots[order[i]].logical, end;
        if (check_add_overflow(start, (u64)RNTFS_SCRATCH, &end)) {
            rc = -EOVERFLOW;
            break;
        }
        i++;
        while (i < p->blocks && raw->slots[order[i]].logical == end) {
            if (check_add_overflow(end, (u64)RNTFS_SCRATCH, &end)) {
                rc = -EOVERFLOW;
                break;
            }
            i++;
        }
        if (rc)
            break;
        rc = filemap_write_and_wait_range(mapping, start, end - 1);
        if (!rc)
            rc = invalidate_inode_pages2_range(mapping, start >> PAGE_SHIFT,
                                               (end - 1) >> PAGE_SHIFT);
        if (rc)
            break;
    }
    if (!rc) {
        mnt->buffered_dirty = true;
        rc = rntfs_write_disk_blocks(sb, plan, p->blocks, p->bytes);
    }
    filemap_invalidate_unlock(mapping);
    return rc;
}

/* Caller holds the mount writer mutex, but NEVER reacquires the pending
 * inode's i_rwsem. Every mapping/namespace mutation drains before changing
 * state, and igrab keeps i_private/i_mapping alive. Return the detached
 * reference for iput after releasing write_lock; no reference cycle with a
 * file or mount. This is the single drain API for new mutation paths. */
static int rntfs_drain_locked(struct rntfs_sb *mnt, struct inode **released)
{
    struct rntfs_pending *p = &mnt->pending;
    struct inode *inode = p->inode;
    struct super_block *sb;
    struct rntfs_file_data *data;
    struct address_space *mapping;
    u64 aligned_end;
    int rc = -EIO;

    lockdep_assert_held(&mnt->write_lock);
    if (!inode)
        return mnt->write_failed ? -EIO : 0;
    if (*released)
        return -EINVAL; /* caller must release at most one prior window */
    sb = inode->i_sb;
    data = inode->i_private;
    mapping = inode->i_mapping;
    if (mnt->write_failed || !rntfs_staging_enabled(mnt) ||
        (mnt->deferred_data && !mnt->journal) ||
        (mnt->buffered_data && mnt->journal) ||
        sb_rdonly(sb) || bdev_read_only(sb->s_bdev) || !data ||
        data->resident || !p->blocks ||
        (mnt->buffered_data ? (!p->raw || p->blocks > p->raw->capacity) :
                            p->blocks > ARRAY_SIZE(p->plan)))
        goto detach;
    if (mnt->buffered_data) {
        rc = rntfs_drain_raw_locked(mnt, inode, data, mapping);
        goto detach;
    }
    if (p->start >= p->end ||
        p->end > i_size_read(inode) ||
        p->aligned != round_down(p->start, (u64)RNTFS_SCRATCH) ||
        check_add_overflow(p->aligned,
                           (u64)p->blocks * RNTFS_SCRATCH, &aligned_end) ||
        p->end > aligned_end ||
        aligned_end - p->end >= RNTFS_SCRATCH)
        goto detach;

    /* Reads and all metadata writes serialize on write_lock. Mmap and
     * splice are forbidden in journal mode. Invalidate any previous cached
     * file contents immediately before submitting raw blocks or committing
     * the journal transaction. */
    filemap_invalidate_lock(mapping);
    rc = filemap_write_and_wait_range(mapping, p->aligned, aligned_end - 1);
    if (!rc)
        rc = invalidate_inode_pages2_range(mapping, p->aligned >> PAGE_SHIFT,
                                           (aligned_end - 1) >> PAGE_SHIFT);
    if (!rc)
        rc = rntfs_journal_transact(sb, mnt->parser, data->parser,
                  mnt->journal, inode->i_ino, inode->i_generation,
                  p->start, p->end - p->start, p->plan, p->blocks,
                  p->bytes, p->work, p->header);
    filemap_invalidate_unlock(mapping);
detach:
    if (rc) {
        /* Earlier buffered writes succeeded, but durable commit did not.
         * Surface the error through fsync/syncfs and latch all subsequent
         * staged access. A journal PREPARED state is recovered on next
         * mount. Raw buffered mode has no undo guarantee. */
        WRITE_ONCE(mnt->write_failed, true);
        mapping_set_error(mapping, rc);
    }
    p->inode = NULL;
    p->blocks = 0;
    p->start = p->end = p->aligned = 0;
    *released = inode;
    return rc;
}

static void rntfs_release_pending_ref(struct inode *inode)
{
    if (inode)
        iput(inode);
}

/* Raw-only scatter window: bounded arbitrary logical slots in one inode.
 * Tentative new slots use inactive metadata and data tail storage directly,
 * without copying or mutating the active slot table on each syscall. Only
 * after every new-slot RMW read succeeds are existing slots updated and
 * the enlarged count published. The incoming syscall stays <=128 KiB. */
static int rntfs_stage_raw_locked(struct inode *inode, u64 pos, size_t count,
                const u8 *input, const u64 *request_plan, size_t request_blocks,
                struct inode **released)
{
    struct super_block *sb = inode->i_sb;
    struct rntfs_sb *mnt = sb->s_fs_info;
    struct rntfs_pending *p = &mnt->pending;
    struct rntfs_raw_pending *raw = p->raw;
    u8 slots[RNTFS_BATCH / RNTFS_SCRATCH];
    u64 end, aligned, rounded;
    size_t old_count, n, i, j;
    int rc;

    if (!raw || raw->capacity < ARRAY_SIZE(slots) ||
        raw->capacity > RNTFS_RAW_MAX_SLOTS || !count || !request_blocks ||
        request_blocks > ARRAY_SIZE(slots) ||
        check_add_overflow(pos, (u64)count, &end) ||
        check_add_overflow(end, (u64)RNTFS_SCRATCH - 1, &rounded))
        return -EINVAL;
    aligned = round_down(pos, (u64)RNTFS_SCRATCH);
    rounded = round_down(rounded, (u64)RNTFS_SCRATCH);
    if (rounded < aligned || (rounded - aligned) / RNTFS_SCRATCH != request_blocks)
        return -EINVAL;
retry:
    if (p->inode && p->inode != inode) {
        rc = rntfs_drain_locked(mnt, released);
        if (rc)
            return rc;
    }
    old_count = p->inode ? p->blocks : 0;
    if (old_count > raw->capacity || (p->inode && !old_count))
        return -EUCLEAN;
    n = old_count;

    /* Active metadata is read-only until this entire request succeeds.
     * A rejected request leaves any tentative tail inaccessible. */
    for (i = 0; i < request_blocks; i++) {
        u64 at = aligned + i * RNTFS_SCRATCH;
        u64 first = max(pos, at), stop = min(end, at + RNTFS_SCRATCH);
        if (first < at || stop < at || stop <= first ||
            stop - at > RNTFS_SCRATCH)
            return -EUCLEAN;
        j = 0;
        while (j < n && raw->slots[j].logical != at)
            j++;
        if (j < n) {
            if (raw->slots[j].physical != request_plan[i])
                return -EUCLEAN;
        } else {
            if (n == raw->capacity) {
                if (!p->inode)
                    return -EINVAL;
                rc = rntfs_drain_locked(mnt, released);
                if (rc)
                    return rc;
                goto retry;
            }
            for (j = 0; j < n; j++)
                if (raw->slots[j].physical == request_plan[i])
                    return -EUCLEAN;
            j = n++;
            raw->slots[j].logical = at;
            raw->slots[j].physical = request_plan[i];
            raw->slots[j].lo = first - at;
            raw->slots[j].hi = stop - at;
        }
        slots[i] = j;
    }

    /* Only new partial slots require read/modify/write. The unused tail
     * may be touched without ever exposing it after a failed read. */
    for (i = 0; i < request_blocks; i++) {
        j = slots[i];
        if (j >= old_count && (raw->slots[j].lo != 0 || raw->slots[j].hi != RNTFS_SCRATCH)) {
            rc = rntfs_read_disk(sb, raw->slots[j].physical,
                                 p->bytes + j * RNTFS_SCRATCH, RNTFS_SCRATCH);
            if (rc)
                return rc;
        }
    }
    if (!p->inode) {
        p->inode = igrab(inode);
        if (!p->inode)
            return -EIO;
    }
    for (i = 0; i < request_blocks; i++) {
        struct rntfs_raw_slot *slot = &raw->slots[slots[i]];
        u64 at = aligned + i * RNTFS_SCRATCH;
        u64 first = max(pos, at), stop = min(end, at + RNTFS_SCRATCH);
        memcpy(p->bytes + slots[i] * RNTFS_SCRATCH + first - at,
               input + first - pos, stop - first);
        slot->lo = min_t(u16, slot->lo, first - at);
        slot->hi = max_t(u16, slot->hi, stop - at);
    }
    p->blocks = n;
    return 0;
}

/* Caller already verified the requested allocated range/ownership under
 * its inode lock and write_lock. Revalidate the union of this request and
 * the pending window. New bytes are not visible/accepted until every
 * required old block is read into the separate work buffer. */
static int rntfs_stage_locked(struct inode *inode, u64 pos, size_t count,
                const u8 *input, const u64 *request_plan, size_t request_blocks,
                struct inode **released)
{
    struct super_block *sb = inode->i_sb;
    struct rntfs_sb *mnt = sb->s_fs_info;
    struct rntfs_file_data *data = inode->i_private;
    struct rntfs_pending *p = &mnt->pending;
    u64 plan[RNTFS_BATCH / RNTFS_SCRATCH];
    u64 end, start, stop, aligned, aligned_end, old_end = 0;
    size_t blocks, i;
    int rc;

    lockdep_assert_held(&mnt->write_lock);
    if (!rntfs_staging_enabled(mnt) ||
        (mnt->deferred_data && !mnt->journal) ||
        (mnt->buffered_data && mnt->journal) || !p->bytes ||
        (mnt->deferred_data && (!p->work || !p->header)) || !count || !request_blocks ||
        request_blocks > ARRAY_SIZE(plan) ||
        check_add_overflow(pos, (u64)count, &end))
        return -EINVAL;
    if (mnt->buffered_data)
        return rntfs_stage_raw_locked(inode, pos, count, input,
                                      request_plan, request_blocks, released);
retry:
    if (p->inode && p->inode != inode) {
        rc = rntfs_drain_locked(mnt, released);
        if (rc)
            return rc;
    }
    start = p->inode ? min(pos, p->start) : pos;
    stop = p->inode ? max(end, p->end) : end;
    aligned = round_down(start, (u64)RNTFS_SCRATCH);
    if (check_add_overflow(stop, (u64)RNTFS_SCRATCH - 1, &aligned_end))
        return -EOVERFLOW;
    aligned_end = round_down(aligned_end, (u64)RNTFS_SCRATCH);
    if (aligned_end < aligned || aligned_end - aligned > RNTFS_BATCH) {
        if (!p->inode)
            return -EINVAL;
        rc = rntfs_drain_locked(mnt, released);
        if (rc)
            return rc;
        goto retry;
    }
    blocks = (aligned_end - aligned) / RNTFS_SCRATCH;
    if (!blocks || blocks > ARRAY_SIZE(plan))
        return -EINVAL;
    if (p->inode) {
        rc = rntfs_plan_overwrite(mnt->parser, data->parser, inode->i_ino,
                                  start, stop - start, plan, blocks);
        if (rc) {
            /* The individual request is valid, but the union may cross an
             * unsupported sparse hole. Commit the previous window first. */
            rc = rntfs_drain_locked(mnt, released);
            if (rc)
                return rc;
            goto retry;
        }
        if (!p->blocks || p->blocks > ARRAY_SIZE(p->plan) ||
            p->aligned < aligned ||
            check_add_overflow(p->aligned,
                               (u64)p->blocks * RNTFS_SCRATCH, &old_end) ||
            old_end > aligned_end)
            return -EUCLEAN;
        for (i = 0; i < p->blocks; i++) {
            size_t at = (p->aligned - aligned) / RNTFS_SCRATCH + i;
            if (at >= blocks || plan[at] != p->plan[i])
                return -EUCLEAN;
        }
        for (i = 0; i < request_blocks; i++) {
            size_t at = (round_down(pos, (u64)RNTFS_SCRATCH) - aligned) /
                        RNTFS_SCRATCH + i;
            if (at >= blocks || plan[at] != request_plan[i])
                return -EUCLEAN;
        }
        /* Fast path: union only expands byte coverage inside the same
         * fully initialized blocks. No new storage read or allocation. */
        if (aligned == p->aligned && blocks == p->blocks) {
            memcpy(p->bytes + pos - aligned, input, count);
            p->start = start;
            p->end = stop;
            return 0;
        }
    } else {
        if (blocks != request_blocks)
            return -EINVAL;
        memcpy(plan, request_plan, blocks * sizeof(*plan));
    }
    for (i = 0; i < blocks; i++) {
        u64 logical = aligned + i * RNTFS_SCRATCH;
        u8 *dst = p->work + i * RNTFS_SCRATCH;
        if (p->inode && logical >= p->aligned && logical < old_end) {
            memcpy(dst, p->bytes + logical - p->aligned, RNTFS_SCRATCH);
        } else if (logical < pos || logical + RNTFS_SCRATCH > end) {
            /* Preserve previously unstaged edge blocks and any gap. */
            rc = rntfs_read_disk(sb, plan[i], dst, RNTFS_SCRATCH);
            if (rc)
                return rc; /* previous pending window remains unchanged */
        }
    }
    memcpy(p->work + pos - aligned, input, count);
    if (!p->inode) {
        p->inode = igrab(inode);
        if (!p->inode)
            return -EIO;
    }
    swap(p->bytes, p->work);
    memcpy(p->plan, plan, blocks * sizeof(*plan));
    p->start = start;
    p->end = stop;
    p->aligned = aligned;
    p->blocks = blocks;
    return 0;
}

/* One bounded new cluster. Both locks are
 * held, mmap/splice refused in journal mode. All scratch is allocated
 * before the durable transaction; refresh checked mapping without OOM or
 * publish until commit. On any ambiguous failure latch reads/writes off. */
static int rntfs_alloc_locked(struct inode *inode, u64 new_size, u64 off,
			     const u8 *input, size_t count, struct inode **released)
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
	rc = rntfs_drain_locked(mnt, released);
	if (rc)
		goto out;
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
	inode_set_mtime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
	inode_set_ctime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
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
				const u8 *input, size_t count, struct inode **released)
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
	rc = rntfs_drain_locked(mnt, released);
	if (rc)
		goto out;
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
	inode_set_mtime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
	inode_set_ctime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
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
				const u8 *input, size_t count, struct inode **released)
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
	rc = rntfs_drain_locked(mnt, released);
	if (rc)
		goto out;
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
	inode_set_mtime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
	inode_set_ctime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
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
				const u8 *input, size_t count, struct inode **released)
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
	rc = rntfs_drain_locked(mnt, released);
	if (rc)
		goto out;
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
					 inode->i_generation, n, n, new_size, plan + 1, scratch, inline_buf);
	if (rc) {
		WRITE_ONCE(mnt->write_failed, true);
		mapping_set_error(mapping, rc);
		goto cache_unlock;
	}
	data->write_verified = false;
	i_size_write(inode, new_size);
	inode_set_mtime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
	inode_set_ctime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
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
				const u8 *input, size_t count, struct inode **released)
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
	rc = rntfs_drain_locked(mnt, released);
	if (rc)
		goto out;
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
					 inode->i_generation, n, n + 1, new_size, plan + 1, scratch, inline_buf);
	if (rc) {
		WRITE_ONCE(mnt->write_failed, true);
		mapping_set_error(mapping, rc);
		goto cache_unlock;
	}
	data->write_verified = false;
	i_size_write(inode, new_size);
	inode_set_mtime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
	inode_set_ctime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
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
static int rntfs_free_one_locked(struct inode *inode, struct inode **released)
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
	rc = rntfs_drain_locked(mnt, released);
	if (rc)
		goto out;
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
	inode_set_mtime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
	inode_set_ctime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
	inode->i_blocks = 0;
cache_unlock:
	filemap_invalidate_unlock(mapping);
out:
	kvfree(blocks);
	kfree(scratch);
	kfree(resident);
	return rc;
}

/* Bounded multi-cluster truncate-to-zero, one native bitmap block. */
static int rntfs_free_many_locked(struct inode *inode, struct inode **released)
{
	struct super_block *sb = inode->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct rntfs_file_data *data = inode->i_private;
	struct address_space *mapping = inode->i_mapping;
	u64 parent, plan[RNTFS_MAX_MANY_BLOCKS], time100ns, old_size = i_size_read(inode);
	u16 parent_seq;
	size_t n = inode->i_blocks / (RNTFS_SCRATCH / 512);
	u8 *blocks = NULL, *scratch = NULL, *resident = NULL;
	int rc;
	if (!mnt->journal || !data || data->resident || data->compression_unit ||
	    n < 2 || n > RNTFS_MAX_MAPPED_CLUSTERS ||
	    inode->i_blocks != n * (RNTFS_SCRATCH / 512) ||
	    !old_size || old_size > n * RNTFS_SCRATCH)
		return -EOPNOTSUPP;
	rc = rntfs_time100ns(&time100ns);
	if (rc)
		return rc;
	blocks = kvmalloc((n + 4) * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	resident = kzalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!blocks || !scratch || !resident) { rc = -ENOMEM; goto out; }
	rc = rntfs_drain_locked(mnt, released);
	if (rc)
		goto out;
	rc = rntfs_free_many_prepare(sb, mnt->parser, mnt->journal, inode->i_ino,
				inode->i_generation, n, time100ns, blocks, scratch,
				&parent, &parent_seq, plan);
	if (rc)
		goto out;
	filemap_invalidate_lock(mapping);
	rc = filemap_write_and_wait(mapping);
	if (!rc)
		rc = invalidate_inode_pages2(mapping);
	if (rc)
		goto cache_unlock;
	rc = rntfs_free_many_commit(sb, mnt->parser, mnt->journal, inode->i_ino,
			       inode->i_generation, parent, parent_seq, n, blocks, plan, scratch);
	if (!rc)
		rc = rntfs_free_many_refresh(sb, mnt->parser, data->parser, inode->i_ino,
					 inode->i_generation, n, plan + 4, scratch, resident);
	if (rc) {
		WRITE_ONCE(mnt->write_failed, true);
		mapping_set_error(mapping, rc);
		goto cache_unlock;
	}
	data->resident = resident;
	resident = NULL;
	data->write_verified = false;
	i_size_write(inode, 0);
	inode_set_mtime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
	inode_set_ctime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
	inode->i_blocks = 0;
cache_unlock:
	filemap_invalidate_unlock(mapping);
out:
	kvfree(blocks);
	kfree(scratch);
	kfree(resident);
	return rc;
}

/* Positive truncate releasing trailing allocation. */
static int rntfs_tail_locked(struct inode *inode, u64 new_size, struct inode **released)
{
	struct super_block *sb = inode->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct rntfs_file_data *data = inode->i_private;
	struct address_space *mapping = inode->i_mapping;
	u64 parent, plan[RNTFS_MAX_MANY_BLOCKS], time100ns, old_size = i_size_read(inode);
	u16 parent_seq;
	size_t n = inode->i_blocks / (RNTFS_SCRATCH / 512);
	size_t keep = DIV_ROUND_UP_ULL(new_size, RNTFS_SCRATCH);
	u8 *blocks = NULL, *scratch = NULL, *inline_buf = NULL;
	int rc;
	if (!mnt->journal || !data || data->resident || data->compression_unit ||
	    n < 2 || n > RNTFS_MAX_MAPPED_CLUSTERS ||
	    inode->i_blocks != n * (RNTFS_SCRATCH / 512) ||
	    !old_size || old_size > n * RNTFS_SCRATCH ||
	    !new_size || new_size >= old_size || !keep || keep >= n)
		return -EOPNOTSUPP;
	rc = rntfs_time100ns(&time100ns);
	if (rc)
		return rc;
	blocks = kvmalloc((n + 4) * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	inline_buf = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!blocks || !scratch || !inline_buf) { rc = -ENOMEM; goto out; }
	rc = rntfs_drain_locked(mnt, released);
	if (rc)
		goto out;
	rc = rntfs_tail_prepare(sb, mnt->parser, mnt->journal, inode->i_ino,
				inode->i_generation, n, new_size,
				time100ns, blocks, scratch, &parent, &parent_seq, plan);
	if (rc)
		goto out;
	filemap_invalidate_lock(mapping);
	rc = filemap_write_and_wait(mapping);
	if (!rc)
		rc = invalidate_inode_pages2(mapping);
	if (rc)
		goto cache_unlock;
	rc = rntfs_tail_commit(sb, mnt->parser, mnt->journal, inode->i_ino,
			       inode->i_generation, parent, parent_seq, n, new_size, blocks, plan, scratch);
	if (!rc)
		rc = rntfs_tail_refresh(sb, mnt->parser, data->parser, inode->i_ino,
					 inode->i_generation, n, new_size, plan + 1, scratch, inline_buf);
	if (rc) {
		WRITE_ONCE(mnt->write_failed, true);
		mapping_set_error(mapping, rc);
		goto cache_unlock;
	}
	data->write_verified = false;
	i_size_write(inode, new_size);
	inode_set_mtime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
	inode_set_ctime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
	inode->i_blocks = keep * RNTFS_SCRATCH / 512;
cache_unlock:
	filemap_invalidate_unlock(mapping);
out:
	kvfree(blocks);
	kfree(scratch);
	kfree(inline_buf);
	return rc;
}

/* Caller holds inode_lock and mount write_lock. No mmap/splice in journal
 * mode, reads use the same mount mutex. Invalidate all tiny resident
 * file folios before committing its data/FILENAME/parent-index size update. */
/* One atomic bounded expansion into a new 5..12-cluster mapping. All
 * buffers, including the fresh cache parsing areas, are allocated first. */
static int rntfs_bulk_locked(struct inode *inode, u64 new_size, u64 off,
                             const u8 *input, size_t count, struct inode **released)
{
    struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct rntfs_file_data *data=inode->i_private;
    struct address_space *mapping=inode->i_mapping;
    size_t old_n=inode->i_blocks/(RNTFS_SCRATCH/512);
    size_t n=DIV_ROUND_UP_ULL(new_size,RNTFS_SCRATCH);
    u64 old_size=i_size_read(inode),parent,plan[RNTFS_MAX_BULK_BLOCKS],time100ns;
    u16 parent_seq;
    u8 *blocks=NULL,*scratch=NULL,*inline_buf=NULL,attempted=0;
    int rc;
    if (!mnt->journal || !data || data->resident || data->compression_unit ||
        !old_n || old_n>RNTFS_MAX_MAPPED_CLUSTERS || inode->i_blocks!=old_n*(RNTFS_SCRATCH/512) ||
        !old_size || old_size>old_n*RNTFS_SCRATCH || n<5 || n>RNTFS_MAX_BULK_CLUSTERS ||
        new_size<=old_n*RNTFS_SCRATCH || new_size>RNTFS_MAX_BULK_SIZE || off>new_size || count>new_size-off)
        return -EOPNOTSUPP;
    rc=rntfs_time100ns(&time100ns);if(rc)return rc;
    blocks=kvmalloc((n+4)*RNTFS_SCRATCH,GFP_NOFS);
    scratch=kmalloc(RNTFS_SCRATCH,GFP_NOFS);inline_buf=kmalloc(RNTFS_SCRATCH,GFP_NOFS);
    if(!blocks||!scratch||!inline_buf){rc=-ENOMEM;goto out;}
    rc=rntfs_drain_locked(mnt,released);if(rc)goto out;
    rc=rntfs_bulk_prepare(sb,mnt->parser,mnt->journal,data->parser,inode->i_ino,inode->i_generation,
        old_n,new_size,off,count,input,time100ns,blocks,scratch,&parent,&parent_seq,plan);
    if(rc)goto out;
    filemap_invalidate_lock(mapping);
    rc=filemap_write_and_wait(mapping);if(!rc)rc=invalidate_inode_pages2(mapping);
    if(rc)goto cache_unlock;
    rc=rntfs_bulk_commit(sb,mnt->parser,mnt->journal,inode->i_ino,inode->i_generation,
        parent,parent_seq,old_n,new_size,off,count,blocks,plan,scratch,&attempted);
    if(!rc)rc=rntfs_bulk_refresh(sb,mnt->parser,data->parser,inode->i_ino,inode->i_generation,
        old_n,n,new_size,plan+1,scratch,inline_buf);
    if(rc){if(attempted){WRITE_ONCE(mnt->write_failed,true);mapping_set_error(mapping,rc);}goto cache_unlock;}
    data->write_verified=false;i_size_write(inode,new_size);
    inode_set_mtime_to_ts(inode,rntfs_ntfs_timestamp(time100ns));inode_set_ctime_to_ts(inode,rntfs_ntfs_timestamp(time100ns));
    inode->i_blocks=n*RNTFS_SCRATCH/512;
cache_unlock:
    filemap_invalidate_unlock(mapping);
out:
    kvfree(blocks);kfree(scratch);kfree(inline_buf);return rc;
}

static int rntfs_resize_locked(struct inode *inode, u64 new_size, u64 off,
				const u8 *input, size_t count, struct inode **released)
{
	struct super_block *sb = inode->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct rntfs_file_data *data = inode->i_private;
	struct address_space *mapping = inode->i_mapping;
	u64 old_size = i_size_read(inode), parent, plan[3], time100ns;
	u16 parent_seq;
	u8 *blocks = NULL, *scratch = NULL, *index_work = NULL, attempted = 0;
    bool indexed = false;
	int rc;
	if (new_size == old_size && !count)
		return 0;
	/* Every supported size-changing transaction has exactly one FILE_NAME
	 * and updates its owning I30 key. Reject unsupported hardlinked size
	 * changes before any helper drains pending data; same-size writes use
	 * the ordinary data or resident path instead. */
	if (inode->i_nlink != 1)
		return -EOPNOTSUPP;
	if (data && !data->resident) {
        if (new_size>RNTFS_MAX_MAPPED_SIZE && new_size>old_size)
            return rntfs_bulk_locked(inode,new_size,off,input,count,released);
		if (inode->i_blocks > RNTFS_SCRATCH / 512) {
			if (!new_size && !off && !count)
				return rntfs_free_many_locked(inode, released);
			if (new_size && new_size < old_size && !off && !count &&
			    DIV_ROUND_UP_ULL(new_size, RNTFS_SCRATCH) <
			    inode->i_blocks / (RNTFS_SCRATCH / 512))
				return rntfs_tail_locked(inode, new_size, released);
			if (inode->i_blocks <= RNTFS_MAX_MAPPED_SIZE / 512 &&
			    new_size > (u64)inode->i_blocks * 512)
				return rntfs_grow_many_locked(inode, new_size, off, input, count, released);
			return rntfs_resize_mapped_locked(inode, new_size, off, input, count, released);
		}
		if (!new_size && !off && !count)
			return rntfs_free_one_locked(inode, released);
		if (new_size > RNTFS_MAX_ALLOCATION_SIZE)
			return rntfs_grow_two_locked(inode, new_size, off, input, count, released);
		return rntfs_grow_one_locked(inode, new_size, off, input, count, released);
	}
	if (new_size > RNTFS_MAX_RESIDENT_SIZE)
		return rntfs_alloc_locked(inode, new_size, off, input, count, released);
	if (!mnt->journal || !data || !data->resident ||
	    old_size > RNTFS_SCRATCH || off > new_size || count > new_size - off)
		return -EOPNOTSUPP;
	if (new_size == old_size && !count)
		return 0;
	rc = rntfs_time100ns(&time100ns);
	if (rc)
		return rc;
	blocks = kvmalloc(3 * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kvmalloc(rntfs_metadata_workspace_size(3), GFP_NOFS);
	if (!blocks || !scratch) { rc = -ENOMEM; goto out; }
	rc = rntfs_drain_locked(mnt, released);
	if (rc)
		goto out;
	rc = rntfs_resize_prepare(sb, mnt->parser, mnt->journal, inode->i_ino,
				    inode->i_generation, new_size, off, count, input,
				    time100ns, blocks, scratch, &parent, &parent_seq, plan);
	if (rc == -EOPNOTSUPP || rc == -ENOSPC) {
        size_t workspace = rntfs_index_create_workspace_size();
        if (!workspace || workspace>16384) { rc=-EIO; goto out; }
        index_work=kvmalloc(workspace,GFP_NOFS);
        if (!index_work) { rc=-ENOMEM; goto out; }
        indexed=true;
    } else if (rc) goto out;
	filemap_invalidate_lock(mapping);
	rc = filemap_write_and_wait(mapping);
	if (!rc)
		rc = invalidate_inode_pages2(mapping);
	if (rc)
		goto cache_unlock;
	if (indexed) {
		rc = rntfs_index_resize(sb, mnt->parser, mnt->journal, mnt->upcase,
			inode->i_ino, inode->i_generation, new_size, off, count, input, time100ns,
			blocks, scratch, index_work, &attempted);
        if (!attempted && (rc == -EOPNOTSUPP || rc == -ENOSPC)) {
            rc=rntfs_index_separator_resize(sb,mnt->parser,mnt->journal,mnt->upcase,
                inode->i_ino,inode->i_generation,new_size,off,count,input,time100ns,
                blocks,scratch,index_work,&attempted);
        }
        if (!attempted && (rc == -EOPNOTSUPP || rc == -ENOSPC)) {
            rc=rntfs_index_allocated_separator_resize(sb,mnt->parser,mnt->journal,mnt->upcase,
                inode->i_ino,inode->i_generation,new_size,off,count,input,time100ns,
                blocks,scratch,index_work,&attempted);
        }
	} else {
		rc = rntfs_resize_commit(sb, mnt->parser, mnt->journal, inode->i_ino,
			inode->i_generation, parent, parent_seq, new_size, off, count, blocks, plan, scratch);
	}
	if (rc) {
		if (!indexed || attempted) {
			mnt->write_failed = true;
			mapping_set_error(mapping, rc);
		}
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
	inode_set_mtime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
	inode_set_ctime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
	inode->i_blocks = 0; /* resident DATA still owns no separate clusters */
cache_unlock:
	filemap_invalidate_unlock(mapping);
out:
	kvfree(blocks);
	kvfree(index_work);
	kvfree(scratch);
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
    struct inode *released = NULL;
	size_t count = iov_iter_count(from), done = 0;
	u64 plan[RNTFS_BATCH / RNTFS_SCRATCH];
	u8 *input = NULL, *scratch = NULL, *bitmap = NULL, *new_blocks = NULL, *old_blocks = NULL;
	loff_t pos = iocb->ki_pos;
	u64 end, aligned_pos, aligned_end;
	size_t plan_len;
	pgoff_t first, last;
	ssize_t rc;
	bool consumed = false;
	bool resident, stage;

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
    stage = rntfs_staging_enabled(mnt) && !resident &&
            !iocb_is_dsync(iocb) && !(iocb->ki_flags & IOCB_SYNC);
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
		rc = rntfs_resize_locked(inode, end, pos, input, count, &released);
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
		scratch = kvmalloc(rntfs_metadata_workspace_size(2), GFP_NOFS);
		new_blocks = kvmalloc(2 * RNTFS_SCRATCH, GFP_NOFS);
		if (!scratch || !new_blocks) {
			rc = -ENOMEM;
			goto unlock;
		}
        rc = rntfs_drain_locked(mnt, &released);
        if (rc)
            goto unlock;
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
        if (stage) {
            rc = rntfs_stage_locked(inode, pos, count, input, plan,
                                     plan_len / RNTFS_SCRATCH, &released);
            if (!rc) {
                done = count;
                iocb->ki_pos = end;
                rc = count;
            }
            goto unlock;
        }
        /* An explicit synchronous write must see all prior pending bytes
         * before doing its own partial block RMW. */
        if (rntfs_staging_enabled(mnt)) {
            rc = rntfs_drain_locked(mnt, &released);
            if (rc)
                goto unlock;
        }
		if (mnt->journal) {
			size_t i;
			if (!scratch)
				scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
			new_blocks = kvmalloc(plan_len, GFP_NOFS);
            old_blocks = kvmalloc(plan_len, GFP_NOFS);
			if (!scratch || !new_blocks || !old_blocks) {
				rc = -ENOMEM;
				goto unlock;
			}
			/* Mount writer mutex keeps old allocated data stable. */
			for (i = 0; i < plan_len / RNTFS_SCRATCH; i++) {
                /* Fully overwritten blocks need no preliminary RMW read;
                 * Rust captures the old transaction data separately. */
                u64 logical = aligned_pos + i * RNTFS_SCRATCH;
                if (logical >= (u64)pos && logical + RNTFS_SCRATCH <= end)
                    continue;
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
						   plan_len / RNTFS_SCRATCH, new_blocks, old_blocks, scratch);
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
		} else {
            if (mnt->buffered_data)
                mnt->buffered_dirty = false;
            if (done) {
                iocb->ki_pos = pos + done;
                rc = done;
            }
        }
	}
cache_unlock:
	filemap_invalidate_unlock(mapping);
unlock:
	mutex_unlock(&mnt->write_lock);
	inode_unlock(inode);
    rntfs_release_pending_ref(released);
free:
	if (consumed && done < count)
		iov_iter_revert(from, count - done);
	kvfree(scratch);
	kfree(bitmap);
	kvfree(input);
	kvfree(new_blocks);
	kvfree(old_blocks);
	return rc;
}

/* Only explicit durability events call this in raw buffered mode.
 * Window crossing and reads submit/wait writes, but intentionally do not
 * flush the device's volatile cache. */
static int rntfs_buffered_flush_locked(struct super_block *sb)
{
    struct rntfs_sb *mnt = sb->s_fs_info;
    int rc;
    lockdep_assert_held(&mnt->write_lock);
    if (mnt->write_failed)
        return -EIO;
    if (!mnt->buffered_dirty)
        return 0;
    rc = blkdev_issue_flush(sb->s_bdev);
    if (rc)
        WRITE_ONCE(mnt->write_failed, true);
    else
        mnt->buffered_dirty = false;
    return rc;
}

static int rntfs_fsync(struct file *file, loff_t start, loff_t end, int datasync)
{
	struct super_block *sb = file_inode(file)->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct inode *released = NULL;
	int rc = 0;
	if (!mnt->experimental_overwrite || sb_rdonly(sb))
		return 0;
	mutex_lock(&mnt->write_lock);
    if (mnt->buffered_data) {
        rc = rntfs_drain_locked(mnt, &released);
        if (!rc)
            rc = rntfs_buffered_flush_locked(sb);
        if (rc)
            mapping_set_error(file->f_mapping, rc);
    } else if (mnt->deferred_data && mnt->pending.inode)
        rc = rntfs_drain_locked(mnt, &released);
    else if (mnt->write_failed)
        rc = -EIO;
    else {
		rc = blkdev_issue_flush(sb->s_bdev);
		if (rc)
			mnt->write_failed = true;
	}
	mutex_unlock(&mnt->write_lock);
    rntfs_release_pending_ref(released);
	return rc;
}

/* Explicit timestamp transactions update SI atime/mtime and ctime only;
 * filename/index duplicate timestamps are intentionally unchanged. Caller
 * holds i_rwsem and mount write_lock, no permission widening or ACL writes. */
static int rntfs_set_times_locked(struct inode *inode, const struct iattr *attr,
                                  struct inode **released)
{
    struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct timespec64 now;
    u64 mask=0, atime=0, mtime=0, ctime;
    u8 *blocks=NULL,*work=NULL,attempted=0;
    int rc;
    ktime_get_real_ts64(&now);
    rc=rntfs_ticks(now,&ctime);
    if(rc) return rc;
    if(attr->ia_valid&ATTR_ATIME){
        mask|=1;
        rc=rntfs_ticks((attr->ia_valid&ATTR_ATIME_SET)?attr->ia_atime:now,&atime);
        if(rc)return rc;
    }
    if(attr->ia_valid&ATTR_MTIME){
        mask|=2;
        rc=rntfs_ticks((attr->ia_valid&ATTR_MTIME_SET)?attr->ia_mtime:now,&mtime);
        if(rc)return rc;
    }
    if(!mask)return -EOPNOTSUPP;
    blocks=kvmalloc(2*RNTFS_SCRATCH,GFP_NOFS);
    work=kvmalloc(rntfs_metadata_workspace_size(2),GFP_NOFS);
    if(!blocks||!work){rc=-ENOMEM;goto out;}
    rc=rntfs_drain_locked(mnt,released);
    if(rc)goto out;
    rc=rntfs_times_change(sb,mnt->parser,mnt->journal,inode->i_ino,
        inode->i_generation,mask,atime,mtime,ctime,blocks,work,&attempted);
    if(rc){
        if(attempted)WRITE_ONCE(mnt->write_failed,true);
        goto out;
    }
    if(mask&1)inode_set_atime_to_ts(inode,rntfs_ntfs_timestamp(atime));
    if(mask&2)inode_set_mtime_to_ts(inode,rntfs_ntfs_timestamp(mtime));
    inode_set_ctime_to_ts(inode,rntfs_ntfs_timestamp(ctime));
out:
    kvfree(blocks);kvfree(work);return rc;
}
static int rntfs_file_setattr(struct mnt_idmap *idmap, struct dentry *dentry,
                             struct iattr *attr)
{
    struct inode *inode = d_inode(dentry);
    struct super_block *sb = inode->i_sb;
    struct rntfs_sb *mnt = sb->s_fs_info;
    unsigned int permitted_size = ATTR_SIZE | ATTR_MTIME | ATTR_CTIME | ATTR_FILE |
                         ATTR_OPEN | ATTR_KILL_SUID | ATTR_KILL_SGID | ATTR_KILL_PRIV;
    unsigned int permitted_times = ATTR_ATIME | ATTR_MTIME | ATTR_CTIME | ATTR_FILE |
                         ATTR_ATIME_SET | ATTR_MTIME_SET | ATTR_TIMES_SET | ATTR_TOUCH;
    bool resize = attr->ia_valid & ATTR_SIZE;
    struct inode *released = NULL;
    int rc;
    if(!mnt->journal||sb_rdonly(sb))return -EOPNOTSUPP;
    if(resize){
        if(!S_ISREG(inode->i_mode)||(attr->ia_valid & ~permitted_size)||
            attr->ia_size<0||attr->ia_size>RNTFS_MAX_BULK_SIZE)return -EOPNOTSUPP;
    }else if((attr->ia_valid&~permitted_times)||
             !(attr->ia_valid&(ATTR_ATIME|ATTR_MTIME))||
             !(S_ISREG(inode->i_mode)||S_ISDIR(inode->i_mode)))return -EOPNOTSUPP;
    rc=setattr_prepare(idmap,dentry,attr);
    if(rc)return rc;
    mutex_lock(&mnt->write_lock);
    if(mnt->write_failed)rc=-EIO;
    else if(resize)rc=rntfs_resize_locked(inode,attr->ia_size,0,NULL,0,&released);
    else rc=rntfs_set_times_locked(inode,attr,&released);
    mutex_unlock(&mnt->write_lock);
    rntfs_release_pending_ref(released);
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
static int rntfs_create_entry(struct inode *parent, struct dentry *dentry,
                              umode_t mode, bool directory)
{
	struct super_block *sb = parent->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct rntfs_info info = {};
	struct inode *inode;
    struct inode *released = NULL;
	u8 *blocks = NULL, *scratch = NULL, *index_work = NULL, attempted = 0;
	u64 plan[4], number, time100ns;
	u16 sequence;
	int rc = -ENOMEM;

	if (!mnt->journal || sb_rdonly(sb))
		return -EOPNOTSUPP;
	if ((mode & 0777) != (directory ? 0755 : 0644) || parent->i_ino < 16)
		return -EOPNOTSUPP;
	rc = rntfs_time100ns(&time100ns);
	if (rc)
		return rc;
	rc = -ENOMEM;
	blocks = kvmalloc(6 * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kvmalloc(rntfs_metadata_workspace_size(4), GFP_NOFS);
	if (!blocks || !scratch)
		goto out;
	mutex_lock(&mnt->write_lock);
	if (!parent->i_nlink) { rc = -ESTALE; goto unlock; }
	if (mnt->write_failed) {
		rc = -EIO;
		goto unlock;
	}
	rc = rntfs_drain_locked(mnt, &released);
	if (rc)
		goto unlock;
	rc = rntfs_create_prepare(sb, mnt->parser, mnt->journal, mnt->upcase,
				    parent->i_ino, parent->i_generation,
				    dentry->d_name.name, dentry->d_name.len, time100ns,
				    mnt->retired, directory, blocks, scratch, &number, &sequence, plan);
	if (rc == -EOPNOTSUPP || rc == -ENOSPC) {
        int resident_rc=rc;
        size_t workspace = rntfs_index_create_workspace_size();
        if (!workspace || workspace > 16384) { rc = -EIO; goto unlock; }
        index_work = kvmalloc(workspace, GFP_NOFS);
        if (!index_work) { rc = -ENOMEM; goto unlock; }
        rc = rntfs_index_create(sb, mnt->parser, mnt->journal, mnt->upcase,
            parent->i_ino, parent->i_generation, dentry->d_name.name,
            dentry->d_name.len, time100ns, mnt->retired, directory, blocks, scratch,
            index_work, &number, &sequence, &attempted);
        if (!attempted && resident_rc == -ENOSPC && rc == -EOPNOTSUPP) {
            rc = rntfs_index_promote(sb, mnt->parser, mnt->journal, mnt->upcase,
                parent->i_ino, parent->i_generation, dentry->d_name.name,
                dentry->d_name.len, mnt->retired, blocks, scratch, index_work, &attempted);
            if (!rc) {
                /* Promotion completed a separate durable transaction.
                 * Retry the real create through the new allocated leaf. */
                attempted=0;
                rc = rntfs_index_create(sb, mnt->parser, mnt->journal, mnt->upcase,
                    parent->i_ino, parent->i_generation, dentry->d_name.name,
                    dentry->d_name.len, time100ns, mnt->retired, directory, blocks, scratch,
                    index_work, &number, &sequence, &attempted);
            } else if (!attempted && rc == -EOPNOTSUPP) {
                rc = resident_rc;
            }
        }
        if (!attempted && rc == -ENOSPC) {
            rc = rntfs_index_split(sb, mnt->parser, mnt->journal, mnt->upcase,
                parent->i_ino, parent->i_generation, dentry->d_name.name,
                dentry->d_name.len, mnt->retired, blocks, scratch, index_work, &attempted);
            if (rc && !attempted && (rc == -ENOSPC || rc == -EOPNOTSUPP)) {
                int root_rc=rntfs_index_root_promote(sb,mnt->parser,mnt->journal,mnt->upcase,
                    parent->i_ino,parent->i_generation,dentry->d_name.name,dentry->d_name.len,
                    mnt->retired,blocks,scratch,index_work,&attempted);
                if (!root_rc || (!attempted && (root_rc == -ENOSPC || root_rc == -EOPNOTSUPP))) {
                    attempted=0;
                    rc=rntfs_index_deep_split(sb,mnt->parser,mnt->journal,mnt->upcase,
                        parent->i_ino,parent->i_generation,dentry->d_name.name,dentry->d_name.len,
                        mnt->retired,blocks,scratch,index_work,&attempted);
                } else rc=root_rc;
            }
            if (!rc) {
                attempted=0;
                rc = rntfs_index_create(sb, mnt->parser, mnt->journal, mnt->upcase,
                    parent->i_ino, parent->i_generation, dentry->d_name.name,
                    dentry->d_name.len, time100ns, mnt->retired, directory, blocks, scratch,
                    index_work, &number, &sequence, &attempted);
            } else if (!attempted && rc == -EOPNOTSUPP) {
                rc = -ENOSPC;
            }
        }
        if (rc) {
            if (attempted) mnt->write_failed = true;
            goto unlock;
        }
        goto committed;
    }
    if (rc) goto unlock;
	rc = rntfs_create_commit(sb, mnt->parser, mnt->journal, parent->i_ino,
				   parent->i_generation, number, sequence, directory, blocks, plan, scratch);
	if (rc) {
		mnt->write_failed = true;
		goto unlock;
	}
committed:
	/* Disk transaction is already committed. In the unlikely case of
	 * inode allocation failure, the file remains available on re-lookup. */
	rc = rntfs_info(sb, mnt->parser, number, scratch, RNTFS_SCRATCH, &info);
	if (rc || info.sequence != sequence || info.directory != directory || info.size) {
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
	if (directory)
		inc_nlink(parent);
	rc = 0;
unlock:
	mutex_unlock(&mnt->write_lock);
    rntfs_release_pending_ref(released);
out:
	kvfree(blocks);
	kvfree(index_work);
	kvfree(scratch);
	return rc;
}

static int rntfs_create(struct mnt_idmap *idmap, struct inode *parent,
                        struct dentry *dentry, umode_t mode)
{
    return rntfs_create_entry(parent, dentry, mode, false);
}
static struct dentry *rntfs_mkdir(struct mnt_idmap *idmap, struct inode *parent,
                                  struct dentry *dentry, umode_t mode)
{
    int rc = rntfs_create_entry(parent, dentry, mode, true);
    return rc ? ERR_PTR(rc) : NULL;
}

/* Journal namespace edits only within a single resident-leaf directory.
 * No replacement, hardlinks, open-unlink, or reuse of retired inode numbers.
 * VFS holds parent/victim locks; mount mutex serializes open and journal I/O. */
static int rntfs_namespace_edit(struct inode *parent, struct dentry *source,
                                struct inode *new_parent, struct dentry *dest, u8 operation)
{
    struct super_block *sb = parent->i_sb;
    struct rntfs_sb *mnt = sb->s_fs_info;
    struct inode *inode = d_inode(source);
    struct inode *released = NULL;
    struct rntfs_file_data *data;
    struct rntfs_dir_data *dir;
    bool unlink = operation != 0;
    bool directory = inode && S_ISDIR(inode->i_mode);
    bool cross = !unlink && new_parent != parent;
    atomic_t *opens;
    u8 *blocks = NULL, *scratch = NULL, *index_work = NULL, attempted = 0;
    u64 time100ns = 0;
    int rc = -ENOMEM;

    if (!mnt->journal || sb_rdonly(sb) || !inode || (!directory && !S_ISREG(inode->i_mode)) ||
        (operation == 1 && directory) || (operation == 2 && !directory) ||
        inode->i_ino < 24 || inode->i_ino >= RNTFS_RETIRED_BYTES * 8 ||
        parent->i_ino < 16 || (!unlink && (!dest || d_inode(dest) || !new_parent || new_parent->i_ino < 16 || new_parent == inode)))
        return -EOPNOTSUPP;
    if (directory) {
        dir = inode->i_private;
        if (!dir) return -EOPNOTSUPP;
        opens = &dir->opens;
    } else {
        data = inode->i_private;
        if (!data) return -EOPNOTSUPP;
        opens = &data->opens;
    }
    if (!unlink) {
        rc = rntfs_time100ns(&time100ns);
        if (rc)
            return rc;
    }
    rc = -ENOMEM;
    blocks = kvmalloc(5 * RNTFS_SCRATCH, GFP_NOFS);
    scratch = kvmalloc(cross&&directory ? rntfs_journal_workspace_size() : rntfs_metadata_workspace_size(unlink || cross ? 4 : 3), GFP_NOFS);
    if (!blocks || !scratch)
        goto out;
    mutex_lock(&mnt->write_lock);
    if (mnt->write_failed) {
        rc = -EIO;
        goto unlock;
    }
    if (!parent->i_nlink || !inode->i_nlink || (cross && !new_parent->i_nlink) || (unlink && atomic_read(opens))) {
        rc = -EBUSY;
        goto unlock;
    }
    if (operation == 1 && !data->resident) {
        struct address_space *mapping = inode->i_mapping;
        size_t n = inode->i_blocks / (RNTFS_SCRATCH / 512);
        if (!n || n > 3 || inode->i_blocks != n * (RNTFS_SCRATCH / 512) ||
            data->compression_unit || i_size_read(inode) <= 0 ||
            i_size_read(inode) > n * RNTFS_SCRATCH) {
            rc = -EOPNOTSUPP;
            goto unlock;
        }
        // Closed only and both namespace/mount locks held. Allocate all
        // new transaction buffers before touching disk. Do not separately
        // truncate a still-named file if unlink later fails.
        kvfree(blocks);
        kvfree(scratch);
        blocks = kvmalloc((n + 5) * RNTFS_SCRATCH, GFP_NOFS);
        scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
        if (!blocks || !scratch) { rc = -ENOMEM; goto unlock; }
        /* The closed inode may still be pinned by a staged data window.
         * Commit that old allocation before the unlink/free proof, then
         * release its detached ref after the mount lock. */
        rc = rntfs_drain_locked(mnt, &released);
        if (rc) goto unlock;
        filemap_invalidate_lock(mapping);
        rc = filemap_write_and_wait(mapping);
        if (!rc) rc = invalidate_inode_pages2(mapping);
        if (!rc)
            rc = rntfs_unlink_many(sb,mnt->parser,mnt->journal,mnt->upcase,data->parser,
                    parent->i_ino,parent->i_generation,inode->i_ino,inode->i_generation,n,
                    blocks,scratch,&attempted);
        /* The resident-parent proof can deliberately reject an allocated
         * index. Try its independent strict route only before PREPARED.
         * Never fall back on ambiguous/corrupt metadata or attempted IO. */
        if (rc == -EOPNOTSUPP && !attempted && n <= 2) {
            size_t workspace = rntfs_index_create_workspace_size();
            if (!workspace || workspace > 16384)
                rc = -EIO;
            else {
                index_work = kvmalloc(workspace, GFP_NOFS);
                if (!index_work)
                    rc = -ENOMEM;
                else
                    rc = rntfs_index_nr_unlink(sb,mnt->parser,mnt->journal,mnt->upcase,data->parser,
                            parent->i_ino,parent->i_generation,inode->i_ino,inode->i_generation,n,
                            blocks,scratch,index_work,&attempted);
            }
        }
        if (!rc) {
            // Rust tombstoned the validated cache after committed FILE
            // readback. No stale mapping can expose the freed clusters.
            data->write_verified = false;
            i_size_write(inode,0);
            inode->i_blocks = 0;
        }
        filemap_invalidate_unlock(mapping);
        goto edit_done;
    }
    rc = rntfs_drain_locked(mnt, &released);
    if (rc)
        goto unlock;
    if (cross)
        rc = rntfs_namespace_move(sb, mnt->parser, mnt->journal, mnt->upcase,
                parent->i_ino, parent->i_generation, new_parent->i_ino, new_parent->i_generation,
                inode->i_ino, inode->i_generation, dest->d_name.name, dest->d_name.len,
                time100ns, blocks, scratch, &attempted,directory);
    else
    rc = rntfs_namespace_change(sb, mnt->parser, mnt->journal, mnt->upcase,
             parent->i_ino, parent->i_generation, inode->i_ino, inode->i_generation,
             unlink ? NULL : dest->d_name.name, unlink ? 0 : dest->d_name.len,
             time100ns, operation, blocks, scratch, &attempted);
    if (!cross && !attempted && (rc == -EOPNOTSUPP || rc == -ENOSPC)) {
        size_t workspace = rntfs_index_create_workspace_size();
        if (!workspace || workspace > 16384) { rc=-EIO; goto unlock; }
        index_work=kvmalloc(workspace,GFP_NOFS);
        if (!index_work) { rc=-ENOMEM; goto unlock; }
        rc=rntfs_index_name_edit(sb,mnt->parser,mnt->journal,mnt->upcase,
            parent->i_ino,parent->i_generation,inode->i_ino,inode->i_generation,
            unlink?NULL:dest->d_name.name,unlink?0:dest->d_name.len,
            time100ns,unlink,directory,blocks,scratch,index_work,&attempted);
        if (!directory && unlink && !attempted && (rc == -EOPNOTSUPP || rc == -ENOSPC)) {
            rc=rntfs_index_separator_unlink(sb,mnt->parser,mnt->journal,mnt->upcase,
                parent->i_ino,parent->i_generation,inode->i_ino,inode->i_generation,
                blocks,scratch,index_work,&attempted);
        }
        if (!directory && !unlink && !attempted && (rc == -EOPNOTSUPP || rc == -ENOSPC)) {
            rc=rntfs_index_crossleaf_rename(sb,mnt->parser,mnt->journal,mnt->upcase,
                parent->i_ino,parent->i_generation,inode->i_ino,inode->i_generation,
                dest->d_name.name,dest->d_name.len,time100ns,blocks,scratch,index_work,&attempted);
        }
        if (!directory && !unlink && !attempted && (rc == -EOPNOTSUPP || rc == -ENOSPC)) {
            rc=rntfs_index_separator_rename(sb,mnt->parser,mnt->journal,mnt->upcase,
                parent->i_ino,parent->i_generation,inode->i_ino,inode->i_generation,
                dest->d_name.name,dest->d_name.len,time100ns,blocks,scratch,index_work,&attempted);
        }
        if (!directory && !unlink && !attempted && (rc == -EOPNOTSUPP || rc == -ENOSPC)) {
            rc=rntfs_index_allocated_separator_rename(sb,mnt->parser,mnt->journal,mnt->upcase,
                parent->i_ino,parent->i_generation,inode->i_ino,inode->i_generation,
                dest->d_name.name,dest->d_name.len,time100ns,blocks,scratch,index_work,&attempted);
        }
    }
edit_done:
    if (rc) {
        if (attempted)
            mnt->write_failed = true;
        goto unlock;
    }
    if (!unlink)
        inode_set_ctime_to_ts(inode, rntfs_ntfs_timestamp(time100ns));
    if (unlink) {
        mnt->retired[inode->i_ino / 8] |= 1U << (inode->i_ino % 8);
        clear_nlink(inode);
        if (directory && parent->i_nlink > 2) drop_nlink(parent);
    } else if (cross && directory) {
        if (parent->i_nlink > 2) drop_nlink(parent);
        inc_nlink(new_parent);
    }
unlock:
    mutex_unlock(&mnt->write_lock);
    rntfs_release_pending_ref(released);
out:
    kvfree(blocks);
    kvfree(index_work);
    kvfree(scratch);
    return rc;
}

/* Same resident parent, two-link regular files only. Removing one of
 * two links never deallocates an inode, so an open FD remains valid.
 * All ordinary last-link and unsupported namespace paths are unchanged. */
static int rntfs_hardlink_edit(struct inode *parent, struct dentry *source,
                               struct dentry *dest, bool unlink)
{
    struct inode *inode=d_inode(source);
    struct inode *released = NULL;
    struct super_block *sb=parent->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct rntfs_file_data *data;
    const struct qstr *name;
    u8 *blocks=NULL,*work=NULL,attempted=0;
    u64 time100ns;
    int rc;
    if(!mnt->journal||sb_rdonly(sb)||!inode||!S_ISREG(inode->i_mode)||
       inode->i_ino<24||parent->i_ino<16||(unlink&&d_inode(source->d_parent)!=parent)||
       (!unlink&&(!dest||d_inode(dest))))return -EOPNOTSUPP;
    name=unlink?&source->d_name:&dest->d_name;
    rc=rntfs_time100ns(&time100ns);if(rc)return rc;
    blocks=kvmalloc(3*RNTFS_SCRATCH,GFP_NOFS);
    work=kvmalloc(rntfs_metadata_workspace_size(3),GFP_NOFS);
    if(!blocks||!work){rc=-ENOMEM;goto out;}
    mutex_lock(&mnt->write_lock);
    if(mnt->write_failed){rc=-EIO;goto unlock;}
    data=inode->i_private;
    if(!data||data->compression_unit||!parent->i_nlink||
       inode->i_nlink!=(unlink?2:1)||
       (!data->resident&&(!inode->i_blocks||inode->i_blocks>32||
          inode->i_blocks%8||i_size_read(inode)<=0||
          i_size_read(inode)>(u64)inode->i_blocks*512))){
        rc=-EOPNOTSUPP;goto unlock;
    }
    rc=rntfs_drain_locked(mnt,&released);
    if(rc)goto unlock;
    rc=rntfs_hardlink_change(sb,mnt->parser,mnt->journal,mnt->upcase,
        parent->i_ino,parent->i_generation,inode->i_ino,inode->i_generation,
        name->name,name->len,time100ns,unlink,blocks,work,&attempted,!data->resident);
    if(rc){if(attempted)WRITE_ONCE(mnt->write_failed,true);goto unlock;}
    inode_set_ctime_to_ts(inode,rntfs_ntfs_timestamp(time100ns));
    if(unlink)drop_nlink(inode);
    else{inc_nlink(inode);ihold(inode);d_instantiate(dest,inode);}
unlock:
    mutex_unlock(&mnt->write_lock);
    rntfs_release_pending_ref(released);
out:
    kvfree(blocks);kvfree(work);return rc;
}
static int rntfs_link_entry(struct dentry *source, struct inode *parent,
                            struct dentry *dest)
{
    return rntfs_hardlink_edit(parent,source,dest,false);
}
static int rntfs_unlink(struct inode *parent, struct dentry *source)
{
    if(d_inode(source)&&S_ISREG(d_inode(source)->i_mode)&&d_inode(source)->i_nlink>1)
        return rntfs_hardlink_edit(parent,source,NULL,true);
    return rntfs_namespace_edit(parent, source, NULL, NULL, 1);
}
static int rntfs_rmdir(struct inode *parent, struct dentry *source)
{
    return rntfs_namespace_edit(parent, source, NULL, NULL, 2);
}
static int rntfs_rename(struct mnt_idmap *idmap, struct inode *old_parent,
                         struct dentry *source, struct inode *new_parent,
                         struct dentry *dest, unsigned int flags)
{
    if (flags & ~RENAME_NOREPLACE || d_inode(dest))
        return -EOPNOTSUPP;
    return rntfs_namespace_edit(old_parent, source, new_parent, dest, 0);
}

/* Only Rust-validated, lexical relative link targets are returned. The VFS
 * owns traversal/loop detection and mount-boundary policy; RCU pathwalk must
 * retry with a referenced dentry before potentially sleeping in block I/O. */
static const char *rntfs_get_link(struct dentry *dentry, struct inode *inode,
                                  struct delayed_call *done)
{
    struct super_block *sb = inode->i_sb;
    const struct rntfs_sb *mount = sb->s_fs_info;
    u8 *scratch, *target;
    int rc;

    if (!dentry)
        return ERR_PTR(-ECHILD);
    if (!sb_rdonly(sb))
        return ERR_PTR(-EOPNOTSUPP);
    scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
    target = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
    rc = -ENOMEM;
    if (!scratch || !target)
        goto fail;
    rc = rntfs_readlink(sb, mount->parser, inode->i_ino,
                         inode->i_generation, scratch, target);
    if (rc < 0)
        goto fail;
    if (!rc || rc >= RNTFS_SCRATCH || rc != i_size_read(inode)) {
        rc = -EIO;
        goto fail;
    }
    target[rc] = '\0';
    kfree(scratch);
    set_delayed_call(done, kfree_link, target);
    return (const char *)target;
fail:
    kfree(scratch);
    kfree(target);
    return ERR_PTR(rc);
}
static int rntfs_readlink_user(struct dentry *dentry, char __user *buffer, int count)
{
    DEFINE_DELAYED_CALL(done);
    const char *target;
    int rc;

    if (count < 0)
        return -EINVAL;
    target = rntfs_get_link(dentry, d_inode(dentry), &done);
    if (IS_ERR(target))
        return PTR_ERR(target);
    rc = min_t(size_t, strlen(target), count);
    if (copy_to_user(buffer, target, rc))
        rc = -EFAULT;
    do_delayed_call(&done);
    return rc;
}
static const struct inode_operations rntfs_link_iops = {
    .getattr = rntfs_getattr,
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
/* Native virtual query names; deliberately not advertised in listxattr,
 * matching stock ntfs3. Raw Windows ACL bytes are administrator-only and
 * informational, never mapped to POSIX permissions. */
static int rntfs_get_security(const struct xattr_handler *handler,
    struct dentry *dentry, struct inode *inode, const char *name,
    void *out, size_t size)
{
    const struct rntfs_sb *mnt = inode->i_sb->s_fs_info;
    size_t work_len = 0;
    u8 *record, *work = NULL;
    int rc;
    if (!sb_rdonly(inode->i_sb)) return -EOPNOTSUPP;
    if (size > XATTR_SIZE_MAX) return -E2BIG;
    if (handler->flags == 2) {
        if (!capable(CAP_SYS_ADMIN)) return -EACCES;
        work_len = rntfs_security_workspace_size();
        if (work_len != XATTR_SIZE_MAX + 20) return -EIO;
        work = kvzalloc(work_len,GFP_NOFS);
        if (!work) return -ENOMEM;
    }
    record = kmalloc(RNTFS_SCRATCH,GFP_NOFS);
    if (!record) { kvfree(work); return -ENOMEM; }
    rc = rntfs_security_get(inode->i_sb,mnt->parser,inode->i_ino,
        inode->i_generation,handler->flags,record,out,size,work,work_len);
    kfree(record);
    kvfree(work);
    return rc;
}
static const struct xattr_handler rntfs_attrib_handler = {
    .name = "system.ntfs_attrib", .flags = 0, .get = rntfs_get_security,
};
static const struct xattr_handler rntfs_attrib_be_handler = {
    .name = "system.ntfs_attrib_be", .flags = 1, .get = rntfs_get_security,
};
static const struct xattr_handler rntfs_security_handler = {
    .name = "system.ntfs_security", .flags = 2, .get = rntfs_get_security,
};
static const struct xattr_handler *const rntfs_xattr_handlers[] = {
    &rntfs_stream_handler,
    &rntfs_attrib_handler,
    &rntfs_attrib_be_handler,
    &rntfs_security_handler,
    NULL,
};

static const struct inode_operations rntfs_dir_iops = {
	.getattr = rntfs_getattr,
	.lookup = rntfs_lookup,
	.create = rntfs_create,
	.mkdir = rntfs_mkdir,
	.rmdir = rntfs_rmdir,
	.unlink = rntfs_unlink,
	.link = rntfs_link_entry,
	.rename = rntfs_rename,
	.setattr = rntfs_file_setattr,
};
static const struct inode_operations rntfs_file_iops = {
	.getattr = rntfs_getattr,
	.listxattr = rntfs_list_streams,
	.setattr = rntfs_file_setattr,
};

static int rntfs_open_dir(struct inode *inode, struct file *file)
{
    struct rntfs_sb *mnt = inode->i_sb->s_fs_info;
    struct rntfs_dir_data *data = inode->i_private;
    int rc = 0;
    if (mnt->journal) {
        mutex_lock(&mnt->write_lock);
        if (mnt->write_failed || !inode->i_nlink) rc = mnt->write_failed ? -EIO : -ESTALE;
        else atomic_inc(&data->opens);
        mutex_unlock(&mnt->write_lock);
    }
    return rc;
}
static int rntfs_release_dir(struct inode *inode, struct file *file)
{
    const struct rntfs_sb *mnt = inode->i_sb->s_fs_info;
    struct rntfs_dir_data *data = inode->i_private;
    if (mnt->journal) atomic_dec(&data->opens);
    return 0;
}

static const struct file_operations rntfs_dir_fops = {
	.owner = THIS_MODULE,
	.open = rntfs_open_dir,
	.release = rntfs_release_dir,
	.llseek = generic_file_llseek,
	.read = generic_read_dir,
	.iterate_shared = rntfs_iterate,
};

static int rntfs_open_file(struct inode *inode, struct file *file)
{
	struct rntfs_sb *mnt = inode->i_sb->s_fs_info;
	struct rntfs_file_data *data = inode->i_private;
	int rc = generic_file_open(inode, file);
	if (rc)
		return rc;
	/* Per-file sequential window only. No global BDI or host setting
	 * changes; the generic readahead algorithm still handles random reads. */
	if (file->f_ra.ra_pages)
		file->f_ra.ra_pages = max_t(unsigned int, file->f_ra.ra_pages,
					 RNTFS_READ_VECS);
    if (mnt->journal) {
        mutex_lock(&mnt->write_lock);
        if (mnt->write_failed || !inode->i_nlink)
            rc = mnt->write_failed ? -EIO : -ESTALE;
        else
            atomic_inc(&data->opens);
        mutex_unlock(&mnt->write_lock);
    }
	return rc;
}
static int rntfs_release_file(struct inode *inode, struct file *file)
{
    const struct rntfs_sb *mnt = inode->i_sb->s_fs_info;
    struct rntfs_file_data *data = inode->i_private;
    if (mnt->journal)
        atomic_dec(&data->opens);
    return 0;
}

static ssize_t rntfs_read_iter(struct kiocb *iocb, struct iov_iter *to)
{
	struct rntfs_sb *mnt = file_inode(iocb->ki_filp)->i_sb->s_fs_info;
	struct inode *released = NULL;
	ssize_t rc;
	if (!mnt->journal && !mnt->buffered_data)
		return generic_file_read_iter(iocb, to);
	/* Initial journal mode has no mmap or splice. Serial read/write
	 * visibility, including refusal after an unresolved journal failure. */
	if (iocb->ki_flags & (IOCB_NOWAIT | IOCB_DIRECT))
		return -EOPNOTSUPP;
	mutex_lock(&mnt->write_lock);
	rc = rntfs_drain_locked(mnt, &released);
	if (!rc)
		rc = generic_file_read_iter(iocb, to);
	mutex_unlock(&mnt->write_lock);
    rntfs_release_pending_ref(released);
	return rc;
}

static ssize_t rntfs_splice_read(struct file *file, loff_t *ppos,
				struct pipe_inode_info *pipe, size_t len, unsigned int flags)
{
	const struct rntfs_sb *mnt = file_inode(file)->i_sb->s_fs_info;
	if (mnt->journal || mnt->buffered_data)
		return -EOPNOTSUPP;
	return filemap_splice_read(file, ppos, pipe, len, flags);
}

static int rntfs_mmap_prepare(struct vm_area_desc *desc)
{
	const struct rntfs_sb *mnt = file_inode(desc->file)->i_sb->s_fs_info;
	if (mnt->journal || mnt->buffered_data)
		return -EOPNOTSUPP;
	return generic_file_readonly_mmap_prepare(desc);
}

static const struct file_operations rntfs_file_fops = {
	.owner = THIS_MODULE,
	.open = rntfs_open_file,
	.release = rntfs_release_file,
	.llseek = generic_file_llseek,
	.read_iter = rntfs_read_iter,
	.splice_read = rntfs_splice_read,
	.mmap_prepare = rntfs_mmap_prepare,
	.write_iter = rntfs_write_iter,
	.fsync = rntfs_fsync,
	/* No creation, truncation, or metadata mutation. */
};

static int rntfs_sync_fs(struct super_block *sb, int wait)
{
    struct rntfs_sb *mnt = sb->s_fs_info;
    struct inode *released = NULL;
    int rc;
    if (!mnt || !rntfs_staging_enabled(mnt))
        return 0;
    /* Both wait phases may drain synchronously; the stronger custom journal
     * durability guarantee holds at syncfs return. */
    mutex_lock(&mnt->write_lock);
    rc = rntfs_drain_locked(mnt, &released);
    if (!rc && mnt->buffered_data)
        rc = rntfs_buffered_flush_locked(sb);
    mutex_unlock(&mnt->write_lock);
    rntfs_release_pending_ref(released);
    return rc;
}

static void rntfs_kill_sb(struct super_block *sb)
{
    struct rntfs_sb *mnt = sb->s_fs_info;
    if (mnt && rntfs_staging_enabled(mnt)) {
        int rc = rntfs_sync_fs(sb, 1);
        /* VFS kill_sb is void. Explicit fsync/syncfs is the error-reporting
         * interface; never keep an inode ref across generic eviction. */
        if (rc)
            pr_err("rustntfs: staged data durability failed during unmount (%d)\n", rc);
    }
    kill_block_super(sb);
}

static void rntfs_put_super(struct super_block *sb)
{
	struct rntfs_sb *mount = sb->s_fs_info;
	if (mount) {
		kvfree(mount->pending.bytes);
        if (mount->pending.raw) {
            kfree(mount->pending.raw->large_batch);
            kfree(mount->pending.raw);
        }
        kvfree(mount->pending.work);
        kfree(mount->pending.header);
        kvfree(mount->upcase);
		kfree(mount->journal);
		kfree(mount->retired);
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
			kvfree(data->names);
			atomic_long_sub(data->bytes, &mount->dir_cache_bytes);
			kfree(data);
		}
	} else if (S_ISLNK(inode->i_mode)) {
		kfree(inode->i_private);
	} else {
		rntfs_free_file(inode->i_private);
	}
	inode->i_private = NULL;
}
/* Real allocation counts from checked metadata. Immutable RO mounts cache
 * only a successful scan; mutable mounts rescan under the transaction mutex
 * using the coherent buffer-head read path. No fabricated zero-space stats. */
static int rntfs_statfs(struct dentry *dentry, struct kstatfs *buf)
{
    struct super_block *sb = dentry->d_sb;
    struct rntfs_sb *mnt = sb->s_fs_info;
    struct rntfs_fs_stats stats;
    size_t work_size = rntfs_statfs_workspace_size();
    u8 *record = NULL, *bitmap = NULL;
    bool immutable = sb_rdonly(sb) && !mnt->experimental_overwrite;
    int rc = 0;

    if (!work_size || work_size > RNTFS_BATCH)
        return -EINVAL;
    mutex_lock(&mnt->write_lock);
    if (mnt->write_failed) {
        rc = -EIO;
        goto unlock;
    }
    if (immutable && mnt->ro_stats_valid) {
        stats = mnt->ro_stats;
    } else {
        record = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
        bitmap = kvmalloc(work_size, GFP_NOFS);
        if (!record || !bitmap) { rc = -ENOMEM; goto unlock; }
        rc = rntfs_statfs_values(sb, mnt->parser, record, RNTFS_SCRATCH,
                                 bitmap, work_size, immutable, &stats);
        if (rc)
            goto unlock;
        if (immutable) {
            mnt->ro_stats = stats;
            mnt->ro_stats_valid = true;
        }
    }
unlock:
    mutex_unlock(&mnt->write_lock);
    kvfree(bitmap);
    kfree(record);
    if (rc)
        return rc;
    buf->f_type = RNTFS_MAGIC;
    buf->f_bsize = stats.cluster_size;
    buf->f_frsize = stats.cluster_size;
    buf->f_blocks = stats.clusters;
    buf->f_bfree = stats.free_clusters;
    buf->f_bavail = stats.free_clusters;
    buf->f_files = stats.records;
    buf->f_ffree = stats.free_records;
    buf->f_fsid = u64_to_fsid(stats.serial);
    buf->f_namelen = 255;
    return 0;
}
static const struct super_operations rntfs_super_ops = {
	.evict_inode = rntfs_evict_inode,
	.put_super = rntfs_put_super,
    .sync_fs = rntfs_sync_fs,
	.statfs = rntfs_statfs,
};

static int rntfs_setup_journal(struct super_block *sb, struct rntfs_sb *mnt,
			       const struct rntfs_context *opt)
{
	u8 *dir = NULL, *file = NULL, *work = NULL, *aux = NULL, *block = NULL;
	size_t work_size = rntfs_journal_workspace_size(), state_size = rntfs_journal_state_size();
	int rc = -ENOMEM;
	if (!mnt->experimental_overwrite && opt->experimental_journal)
		return -EROFS;
	if (opt->initialize_mft_spare && (opt->initialize_journal || opt->deferred_data || opt->buffered_data))
		return -EINVAL;
	if (!work_size || work_size > 131072 || !state_size || state_size > 4096)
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
	mnt->retired = kzalloc(RNTFS_RETIRED_BYTES, GFP_NOFS);
	if (!aux || !block || !mnt->journal || !mnt->retired)
		goto out;
	rc = rntfs_journal_attach(sb, mnt->parser, mnt->upcase, dir, file, work,
				  aux, block, mnt->journal, opt->initialize_journal,
				  opt->initialize_mft_spare, &mnt->journal_number);
out:
	if (rc) {
		kfree(mnt->journal);
		mnt->journal = NULL;
		kfree(mnt->retired);
		mnt->retired = NULL;
	}
	kfree(dir);
	kfree(file);
	kvfree(work);
	kfree(aux);
	kfree(block);
	return rc;
}

static unsigned int rntfs_buffered_slots(const struct rntfs_context *opt)
{
    return opt->buffered_slots ? opt->buffered_slots : RNTFS_RAW_DEFAULT_SLOTS;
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
	struct rntfs_context *opt = fc->fs_private;
	if ((opt->buffered_slots && !opt->buffered_data) ||
        (opt->deferred_data && (!opt->experimental_journal || sb_rdonly(sb))) ||
        (opt->buffered_data && (opt->experimental_journal || opt->deferred_data || sb_rdonly(sb))))
		return -EOPNOTSUPP;
	sb->s_flags |= SB_NOATIME;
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
	if (sb_rdonly(sb)) {
		/* The immutable table is already precisely sized and validated
		 * before publication. Read it through one verified mapping
		 * instead of reparsing the same MFT record 32 times. */
		rc = rntfs_file_read(sb, state, 10, case_info.sequence, 0, table,
				     UPCASE_BYTES, scratch, RNTFS_SCRATCH);
		if (rc != UPCASE_BYTES) {
			rc = rc < 0 ? rc : -EIO;
			goto fail;
		}
	} else {
		for (off = 0; off < UPCASE_BYTES; off += RNTFS_SCRATCH) {
			rc = rntfs_file_read(sb, state, 10, case_info.sequence, off,
					     table + off, RNTFS_SCRATCH, scratch, RNTFS_SCRATCH);
			if (rc != RNTFS_SCRATCH) {
				rc = rc < 0 ? rc : -EIO;
				goto fail;
			}
		}
	}
	rc = rntfs_validate_upcase(table, UPCASE_BYTES);
	if (rc)
		goto fail;
	mount->parser = state;
	mount->upcase = table;
	mount->experimental_overwrite = !sb_rdonly(sb);
	mount->deferred_data = opt->deferred_data;
    mount->buffered_data = opt->buffered_data;
    if (rntfs_staging_enabled(mount)) {
        size_t bytes = RNTFS_BATCH;
        if (mount->buffered_data) {
            size_t slots = rntfs_buffered_slots(opt);
            if (slots < RNTFS_RAW_DEFAULT_SLOTS || slots > RNTFS_RAW_MAX_SLOTS) {
                rc = -EINVAL;
                goto fail;
            }
            mount->pending.raw = kzalloc(struct_size(mount->pending.raw,slots,slots), GFP_NOFS);
            if (!mount->pending.raw) { rc=-ENOMEM; goto fail; }
            mount->pending.raw->capacity = slots;
            if (slots > RNTFS_RAW_DEFAULT_SLOTS) {
                mount->pending.raw->large_batch = kzalloc(sizeof(struct rntfs_raw_batch), GFP_NOFS);
                if (!mount->pending.raw->large_batch) { rc=-ENOMEM; goto fail; }
            }
            bytes = slots * RNTFS_SCRATCH;
        }
        mount->pending.bytes = kvmalloc(bytes, GFP_NOFS);
        if (mount->deferred_data) {
            mount->pending.work = kvmalloc(RNTFS_BATCH, GFP_NOFS);
            mount->pending.header = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
        }
        if (!mount->pending.bytes || (mount->deferred_data &&
                (!mount->pending.work || !mount->pending.header))) {
            rc = -ENOMEM;
            goto fail;
        }
    }
	mutex_init(&mount->write_lock);
	atomic_long_set(&mount->dir_cache_bytes, 0);
	atomic_long_set(&mount->large_index_bytes, 0);
	atomic_long_set(&mount->large_maps, 0);
	sb->s_magic = RNTFS_MAGIC;
	sb->s_time_gran = 100;
	sb->s_time_min = -RNTFS_NT_EPOCH;
	sb->s_time_max = S64_MAX / RNTFS_TICK_HZ - RNTFS_NT_EPOCH;
	sb->s_maxbytes = MAX_LFS_FILESIZE;
	sb->s_op = &rntfs_super_ops;
	sb->s_xattr = rntfs_xattr_handlers;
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
		mount->buffered_data ? "EXPERIMENTAL raw buffered data (NO undo)" :
        mount->deferred_data ? "EXPERIMENTAL deferred undo-journal data" :
        mount->journal ? "EXPERIMENTAL undo-journal overwrite" :
		mount->experimental_overwrite ? "EXPERIMENTAL overwrite-only" : "read-only",
		(unsigned long long)rntfs_record_count(state));
	opt->filled_super = true;
	return 0;
fail:
	pr_info("rustntfs: mount refused (%d)\n", rc);
	sb->s_fs_info = NULL;
	kfree(scratch);
	kfree(state);
	kvfree(table);
	if (mount) {
        kvfree(mount->pending.bytes);
        if (mount->pending.raw) {
            kfree(mount->pending.raw->large_batch);
            kfree(mount->pending.raw);
        }
        kvfree(mount->pending.work);
        kfree(mount->pending.header);
		kfree(mount->journal);
		kfree(mount->retired);
	}
	kfree(mount);
	return rc;
}

static int rntfs_get_tree(struct fs_context *fc)
{
    struct rntfs_context *opt = fc->fs_private;
    struct super_block *sb;
    const struct rntfs_sb *mnt;
    int rc;
    if (opt->initialize_mft_spare && (opt->initialize_journal || opt->deferred_data ||
            opt->buffered_data || (fc->sb_flags & SB_RDONLY)))
        return -EINVAL;
    if ((opt->buffered_slots && !opt->buffered_data) ||
        (opt->deferred_data && (!opt->experimental_journal ||
                                (fc->sb_flags & SB_RDONLY))) ||
        (opt->buffered_data && (opt->experimental_journal ||
                                opt->deferred_data || (fc->sb_flags & SB_RDONLY))))
        return -EOPNOTSUPP;
    if (!(fc->sb_flags & SB_RDONLY) && !opt->experimental_overwrite)
        return -EROFS;
    opt->filled_super = false;
    rc = get_tree_bdev(fc, rntfs_fill_super);
    if (rc)
        return rc;
    /* get_tree_bdev can share an existing active superblock without calling
     * fill_super: never bypass journal marker checks or imply that a new
     * initialization, RW/RO or different durability mode was applied.
     * get_tree_bdev holds s_umount on success; drop our new root/active
     * reference exactly as the normal VFS get_tree failure path does. */
    sb = fc->root->d_sb;
    mnt = sb->s_fs_info;
    if (((fc->sb_flags ^ sb->s_flags) & SB_RDONLY) ||
        (!!mnt->journal != opt->experimental_journal) ||
        ((opt->initialize_journal || opt->initialize_mft_spare) && !opt->filled_super) ||
        mnt->deferred_data != opt->deferred_data ||
        mnt->buffered_data != opt->buffered_data ||
        (mnt->buffered_data && (!mnt->pending.raw ||
         mnt->pending.raw->capacity != rntfs_buffered_slots(opt))) ||
        (rntfs_staging_enabled(mnt) && ((fc->sb_flags ^ sb->s_flags) & SB_SYNCHRONOUS))) {
        dput(fc->root);
        fc->root = NULL;
        deactivate_locked_super(sb);
        return -EBUSY;
    }
    return 0;
}

static int rntfs_reconfigure(struct fs_context *fc)
{
	const struct rntfs_sb *mnt = fc->root->d_sb->s_fs_info;
	if (rntfs_staging_enabled(mnt) && (fc->sb_flags_mask & SB_SYNCHRONOUS) &&
	    ((fc->sb_flags ^ fc->root->d_sb->s_flags) & SB_SYNCHRONOUS))
		return -EOPNOTSUPP;
	/* Never switch a live filesystem between RO and experimental RW. */
	if ((fc->sb_flags_mask & SB_RDONLY) &&
	    ((fc->sb_flags ^ fc->root->d_sb->s_flags) & SB_RDONLY))
		return -EROFS;
	if (((struct rntfs_context *)fc->fs_private)->experimental_overwrite ||
        ((struct rntfs_context *)fc->fs_private)->deferred_data ||
        ((struct rntfs_context *)fc->fs_private)->buffered_slots)
		return -EOPNOTSUPP;
	return 0;
}

static int rntfs_parse_param(struct fs_context *fc, struct fs_parameter *p)
{
	struct rntfs_context *opt = fc->fs_private;
    if (!strcmp(p->key, "experimental_buffered_slots")) {
        unsigned int slots;
        if (p->type != fs_value_is_string || kstrtouint(p->string,10,&slots) ||
            (slots != 32 && slots != 64 && slots != 128))
            return -EINVAL;
        opt->buffered_slots = slots;
        return 0;
    }
    if (!strcmp(p->key, "experimental_buffered_data")) {
        if (p->type != fs_value_is_flag)
            return -EINVAL;
        opt->buffered_data = true;
        opt->experimental_overwrite = true;
        return 0;
    }
    if (!strcmp(p->key, "experimental_deferred_data")) {
        if (p->type != fs_value_is_flag)
            return -EINVAL;
        opt->deferred_data = true;
        return 0;
    }
	if (strcmp(p->key, "experimental_overwrite") &&
	    strcmp(p->key, "experimental_journal") &&
	    strcmp(p->key, "experimental_journal_init") &&
	    strcmp(p->key, "experimental_mft_init"))
		return -ENOPARAM;
	if (p->type != fs_value_is_flag)
		return -EINVAL;
	opt->experimental_overwrite = true;
	if (strcmp(p->key, "experimental_overwrite"))
		opt->experimental_journal = true;
	if (!strcmp(p->key, "experimental_journal_init"))
		opt->initialize_journal = true;
	if (!strcmp(p->key, "experimental_mft_init"))
		opt->initialize_mft_spare = true;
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
	.kill_sb = rntfs_kill_sb,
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
