// SPDX-License-Identifier: GPL-2.0-only
/* Minimal VFS bridge. RO by default; opt-in bounded data-only overwrite. */
#include <linux/module.h>
#include <linux/fs.h>
#include <linux/sort.h>
#include <linux/fs_context.h>
#include <linux/fs/super_types.h>
#include <linux/blkdev.h>
#include <linux/bio.h>
#include <linux/buffer_head.h>
#include <linux/slab.h>
#include <linux/uaccess.h>
#include <linux/overflow.h>
#include <linux/pagemap.h>
#include <linux/writeback.h>
#include <linux/sched/mm.h>
#include <linux/highmem.h>
#include <linux/stringhash.h>
#include <linux/uio.h>
#include <linux/mutex.h>
#include <linux/completion.h>
#include <linux/semaphore.h>
#include <linux/list.h>
#include <linux/jiffies.h>
#include <linux/cred.h>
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
#include <linux/workqueue.h>
#include <linux/wait.h>
#if defined(RNTFS_TEST_SNAPSHOT_DELAY) || defined(RNTFS_TEST_EPOCH_QUEUE_DELAY) || defined(RNTFS_TEST_PACKED_BUFFERED)
#include <linux/delay.h>
#endif
#include <linux/errseq.h>

#include "swap_fixture.h"
/* 0 legacy prefix/capacity; 1 wider prefix; 2 native-coalescing reserve planning. */
static unsigned int joint_s_layout;
module_param(joint_s_layout,uint,0400);
#define S_NATIVE_RUNS 96u
static bool swap_hidden(const struct en_state *,u64);
#define RNTFS_NAME "rustntfs"
#define RNTFS_MAGIC 0x52544e46
#define RNTFS_SCRATCH 4096
#define RNTFS_BATCH (128 * 1024)
#define RNTFS_REDO_SLOTS 8
#define RNTFS_PACKED_POOL 258
#define RNTFS_EPOCH_TICKETS (2 * RNTFS_REDO_SLOTS)
#define RNTFS_REDO_SLOT_BLOCKS (RNTFS_BATCH / RNTFS_SCRATCH + 2)
#define RNTFS_REDO_PAYLOAD_PAGES (RNTFS_BATCH / RNTFS_SCRATCH + 1)
#define RNTFS_REDO_LOG_BYTES ((u64)(2 + RNTFS_REDO_SLOTS * RNTFS_REDO_SLOT_BLOCKS) * RNTFS_SCRATCH)
#define RNTFS_REDO_BATCH 4
#define RNTFS_REDO_DELAY_MS 100
#define UPCASE_BYTES 131072
#define RNTFS_RETIRED_BYTES 8192
#define RNTFS_LARGE_MAP_BUDGET (32UL * 1024 * 1024)
#define RNTFS_MAP_SIZE_LIMIT (128UL * 1024)
#define RNTFS_NT_EPOCH 11644473600LL
#define RNTFS_TICK_HZ 10000000ULL
struct rntfs_sb;
/* One reusable log-only BIO with inline bvecs allocated at mount (not
 * a long-lived reservation from the general fs_bio_set mempool).
 * Stable separate source pages; no callback/user data after return. */
struct rntfs_redo_log_work {
    struct bio *bio;
    struct page *pages[RNTFS_REDO_PAYLOAD_PAGES];
};
/* All vector pages, BIOs, refs and completions owned by this mount.
 * No stack sized by the aggregate 264-block bound. */
struct rntfs_redo_span_abi { u64 off; const u8 *descriptor, *payload; size_t len; };
#if BITS_PER_LONG == 64
static_assert(sizeof(struct rntfs_redo_span_abi)==32);
static_assert(offsetof(struct rntfs_redo_span_abi,descriptor)==8);
static_assert(offsetof(struct rntfs_redo_span_abi,payload)==16);
static_assert(offsetof(struct rntfs_redo_span_abi,len)==24);
#endif
struct rntfs_redo_span_io {
    struct bio *bio;
    struct page *pages[RNTFS_REDO_PAYLOAD_PAGES];
    struct buffer_head *bhs[RNTFS_REDO_PAYLOAD_PAGES];
    struct completion done;
    blk_status_t status;
    size_t n, refs, locked;
    bool initialized;
};
struct rntfs_redo_multi_work { struct rntfs_redo_span_io span[RNTFS_REDO_SLOTS]; };
struct rntfs_inode_times {
	struct timespec64 birth;
	u8 valid_mask;
};
struct rntfs_file_data {
    u64 typed_epoch;
	struct rntfs_inode_times times;
	struct rntfs_sb *mount;
	size_t parser_charge, parser_bytes;
	void *parser;
	u8 *resident;
	size_t compression_unit;
	u8 *compression_scratch;
	u8 *compression_output;
	u64 compression_cached;
	struct mutex compression_lock;
	bool write_verified; /* inode + mount lock on admission; immutable in redo, mount lock for WB */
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
#define RNTFS_DIR_CACHE_NAMES (1024 * 1024)
struct rntfs_dir_data {
	struct rntfs_inode_times times;
	struct mutex lock;
	void *entries;
	u8 *names;
	size_t bytes, count, name_capacity;
	bool disabled;
	atomic_t opens;
};
struct rntfs_fs_stats {
    u64 cluster_size, clusters, free_clusters, records, free_records, serial;
};
static_assert(sizeof(struct rntfs_fs_stats) == 48);
struct rntfs_group_req;
struct rntfs_buffered_batch;
struct typed_active;
struct fragment_span {size_t vcn;u64 lcn;size_t pages;};
struct fragment_basis {u64 logical[2];size_t pages[2];size_t count[2];struct fragment_span spans[2][32];};
struct rntfs_sb {
    const struct en_state *profile; /* immutable throughout this mount */
    struct fragment_basis fragment;

    struct typed_active *typed_pending;
    struct inode *typed_pin;
    struct delayed_work typed_drain_work;
    u64 typed_epoch;
    u64 typed_layout,sc_layout;
    u64 ss_serial,ss_base,sc_serial,sc_epoch;u32 ss_tag,sc_tag;
    u8 sc_mask[512];__le32 *sp_crc;
    u8 *census_current,*census_saved;
    size_t census_len;
    u8 census_valid;
    bool census_disabled;
    struct ew_work *extent_io;
    struct rntfs_dirtystamp {u64 rank,ticks;} *time_folio;
    struct rntfs_dirtystamp time_call; /* protected by inode write lock */
    u8 range_side[512];
    bool typed_ready;
	struct rntfs_fs_stats ro_stats;
	bool ro_stats_valid;
	atomic_long_t large_maps;
	void *parser;
	u8 *upcase;
	bool experimental_overwrite;
	bool write_failed;
	bool batch_alloc; /* explicitly opted-in, unchanged journal protocol */
	bool batch_data; /* explicitly opted-in, independent data targets */
	bool batch_old_data; /* exact old DATA capture, before any journal write */
	bool group_commit; /* explicit adjacent two-caller DATA group */
	bool group_adaptive;
	struct mutex group_lock;
	struct rntfs_group_req *group_pending;
	struct rntfs_group_req *group_probe;
	bool group_busy;
    u64 group_hint_ino;
    u32 group_hint_generation;
    pid_t group_hint_tgid;
    int group_hint_flags;
    u16 group_hint_ioprio;
    unsigned long group_hint_until;
    unsigned int group_hint_credit;
	atomic64_t group_pairs, group_attempted, group_committed, group_unmerged, group_solo;
    atomic64_t group_adaptive_direct, group_adaptive_learned, group_adaptive_hint;
	void *journal;
	void *redo; /* separate DATA-only redo ring */
    bool redo_async;
    bool redo_coalesce;
    bool redo_commit_fence;
    bool redo_batch_payload;
    bool redo_overlap;
    bool redo_merge;
    bool redo_borrow;
    bool redo_marker_fua;
    bool redo_log_bio_enabled;
    bool redo_log_bio_multi;
    struct rntfs_redo_log_work *redo_log_work;
    struct rntfs_redo_multi_work *redo_multi_work;
    u64 redo_multi_epochs,redo_multi_spans,redo_multi_blocks,redo_multi_fallback,redo_multi_failed;
    u64 redo_log_spans, redo_log_blocks, redo_log_fallbacks, redo_log_failures;
    bool redo_epoch; /* original group protocol, packed format explicit */
    bool redo_packed;
    bool redo_buffered;
    bool redo_arena;
    bool redo_buffered_wide;
    bool redo_buffered_max;
    bool redo_buffered_full_page;
    bool redo_packed_highwater;
    bool redo_packed_fuse;
    bool redo_epoch_multiowner; /* A2 explicit cross-inode admission */
    bool redo_epoch_bundle;
    bool redo_epoch_queue;
    bool redo_epoch_queue_partial; /* opt-in rounded-disjoint RMW epochs */
    bool redo_epoch_queue_adaptive;
    struct semaphore epoch_tickets;
    struct list_head epoch_ready;
    wait_queue_head_t epoch_queue_wait;
    unsigned int epoch_ready_count, epoch_max_ready;
    bool epoch_queue_busy;
    atomic_t epoch_active, epoch_max_active;
    atomic64_t epoch_ticket_waits;
    u64 epoch_queue_hist[RNTFS_REDO_SLOTS + 1];
    u64 epoch_queue_fallback, epoch_queue_terminal;
    u8 *redo_epoch_rmw_work;
    u64 epoch_queue_partial_members, epoch_queue_rmw_blocks;
    unsigned long epoch_adaptive_until;
    unsigned int epoch_adaptive_credit;
    u64 epoch_adaptive_direct, epoch_adaptive_gathered, epoch_adaptive_hint;
    u8 *redo_epoch_bundle_work;
    u64 redo_epoch_groups, redo_epoch_members, redo_epoch_multiowner_groups;
    u64 redo_epoch_bundles, redo_epoch_bundle_large;
    u64 redo_anchor_base, redo_anchor_limit, redo_fua_markers;
    u16 redo_anchor_sequence;
    bool redo_closing;
    bool redo_checkpointing;
    bool redo_home_inflight;
    wait_queue_head_t redo_wait;
    void *redo_snapshot;
    u8 *redo_snapshot_cache;
    u8 *redo_merge_work;
    u8 *redo_borrow_work;
    u64 redo_borrow_full, redo_borrow_partial, redo_borrow_scratch;
    u64 redo_merge_omitted, redo_merge_batches;
    u64 redo_packed_fusions;
    /* Buffered pagecache writeback is a distinct policy, never strict ACK. */
    struct mutex buffered_wb_lock;
    struct rntfs_buffered_batch *buffered_work;
    atomic64_t borrowed_waits;
    u64 arena_precommit_drains;
    atomic64_t buffered_calls, buffered_bytes;
    atomic64_t buffered_full_new, buffered_short_fix, buffered_fill_reads;
    u64 buffered_epochs, buffered_members, buffered_pages, buffered_errors;
    u64 buffered_max_pages, buffered_max_members;
    u64 redo_overlap_appends, redo_overlap_home_acks, redo_overlap_prefixes;
    u64 redo_overlap_suffix, redo_overlap_waits, redo_progress_epoch;
    struct super_block *redo_sb;
    struct workqueue_struct *redo_wq;
    struct delayed_work redo_work;
    u8 *redo_cache;
    u8 *redo_scratch;
	u64 journal_number;
	u8 *retired; /* freed MFT slots not reused until remount */
	struct mutex write_lock;
	atomic_long_t dir_cache_bytes;
	atomic_long_t large_index_bytes;
};
struct rntfs_context {
	bool experimental_overwrite;
	bool experimental_journal;
	bool initialize_journal;
	bool experimental_redo;
	bool initialize_redo;
	bool redo_async;
    bool redo_coalesce;
    bool redo_commit_fence;
    bool redo_batch_payload;
    bool redo_overlap;
    bool redo_merge;
    bool redo_borrow;
    bool redo_marker_fua;
    bool redo_log_bio_enabled;
    bool redo_log_bio_multi;
    bool redo_epoch;
    bool redo_packed;
    bool redo_buffered;
    bool redo_arena;
    bool redo_buffered_wide;
    bool redo_buffered_max;
    bool redo_buffered_full_page;
    bool redo_packed_highwater;
    bool redo_packed_fuse;
    bool redo_epoch_bundle;
    bool redo_epoch_multiowner;
    bool redo_epoch_queue;
    bool redo_epoch_queue_partial; /* opt-in rounded-disjoint RMW epochs */
    bool redo_epoch_queue_adaptive;
	bool filled_super;
	bool batch_alloc;
	bool batch_data;
	bool batch_old_data;
	bool group_commit;
    bool group_adaptive;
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
				  const u8 *, u8 *, u8 *, size_t, void *, size_t, u8 *, size_t);
extern int rntfs_cached_dir_lookup(void *, const void *, u64, u16,
				  const u8 *, const u8 *, size_t,
				  const void *, size_t, const u8 *, size_t, u8 *, u64 *, struct rntfs_info *);
extern int rntfs_cached_dir_iterate(const void *, size_t, const u8 *, size_t, u64, void *);

extern int rntfs_index_iterate(void *, const void *, u64, u16, u64, u8 *, u8 *, size_t, void *);
extern int rntfs_index_lookup(void *, const void *, u64, u16, const u8 *, const u8 *,
			      size_t, u8 *, u8 *, u8 *, size_t, u64 *, struct rntfs_info *);
int rntfs_emit_index(void *ctx, u64 record, const u8 *name, size_t len, u8 directory);
extern int rntfs_file_read(void *, const void *, u64, u16, u64, u8 *, size_t,
			   u8 *, size_t);
extern size_t rntfs_file_state_size(void);
extern size_t rntfs_lab_file_state_size(void);
extern size_t rntfs_file_state_grow(size_t);
extern int rntfs_cache_file(void *, const void *, u64, u16, u8 *, void *, size_t, u8 *);
extern int rntfs_cache_file_checked_record(const void *, u16, const u8 *, void *, size_t, u8 *);
extern int rntfs_verify_overwrite(void *, const void *, const void *, u64, u16, u8 *, u8 *);
extern int rntfs_map_direct_read(const void *, const void *, u64, size_t, u64 *);
extern int rntfs_map_direct_span(const void *, const void *, u64, size_t, u64 *, u64 *);
extern u32 rntfs_preferred_folio_order(const void *, size_t, u32);
extern int rntfs_plan_overwrite(const void *, const void *, u64, u64, size_t, u64 *, size_t);
extern size_t rntfs_journal_state_size(void);
extern size_t rntfs_metadata_workspace_size(size_t);
extern int rntfs_journal_reserved(void *, const void *, const u8 *, u8 *, u8 *, u8 *);
extern int rntfs_journal_attach(void *, const void *, const u8 *, u8 *, u8 *, u8 *, u8 *, u8 *, void *, u8, u64 *);
extern int rntfs_journal_transact(void *, const void *, const void *, void *, u64, u16, u64, size_t, const u64 *, size_t, const u8 *, u8 *, u8 *, u8, u8);
extern int rntfs_resident_prepare(void *, const void *, const void *, u64, u16, u64, size_t, const u8 *, u8 *, u64 *);
extern int rntfs_resident_commit(void *, const void *, void *, u64, u16, u64, size_t, const u8 *, const u64 *, u8 *);
extern int rntfs_create_prepare(void *, const void *, const void *, const u8 *, u64, u16, const u8 *, size_t, u64, const u8 *, u8, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_create_commit(void *, const void *, void *, u64, u16, u64, u16, u8, const u8 *, const u64 *, u8 *);
extern size_t rntfs_index_create_workspace_size(void);
extern int rntfs_index_root_promote(void *, const void *, void *, const u8 *, u64, u16, const u8 *, size_t, const u8 *, u8 *, u8 *, u8 *, u8 *);
extern int rntfs_index_deep_split(void *, const void *, void *, const u8 *, u64, u16, const u8 *, size_t, const u8 *, u8 *, u8 *, u8 *, u8 *);
extern int rntfs_index_split(void *, const void *, void *, const u8 *, u64, u16, const u8 *, size_t, const u8 *, u8 *, u8 *, u8 *, u8 *);
extern int rntfs_index_promote(void *, const void *, void *, const u8 *, u64, u16, const u8 *, size_t, const u8 *, u8 *, u8 *, u8 *, u8 *);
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
extern size_t rntfs_redo_state_size(void);
extern size_t rntfs_redo_workspace_size(void);
extern size_t rntfs_redo_cache_size(void);
extern size_t rntfs_redo_pending(const void *);
extern int rntfs_redo_can_admit(const void *, size_t, size_t);
extern int rntfs_redo_should_checkpoint(const void *,u8);
extern u64 rntfs_redo_packed_stat(const void *,size_t);
extern int rntfs_redo_append_cached(void *, const void *, const void *, void *, u64, u16, u64, size_t, const u64 *, size_t, const u8 *, u8 *, u8 *, u8, u8, void *, u8 *, u8 *);
extern int rntfs_redo_append_epoch_pair(void *, const void *, void *,
                                       const void *, u64, u16, u64, size_t, const u64 *, size_t, const u8 *,
                                       const void *, u64, u16, u64, size_t, const u64 *, size_t, const u8 *,
                                       u8 *, u8 *, u8, u8 *, u8, void *, u8 *, u8 *);
/* A3 vector ABI: each original request owns its immutable buffers until
 * durable completion. No arbitrary N inode locks or pointer lifetime beyond
 * this synchronous checked append. x86_64 layout is checked on both sides. */
struct rntfs_epoch_member {
    const void *file_state;
    u64 owner, off;
    size_t len;
    const u64 *plan;
    size_t slots;
    const u8 *input;
    u16 sequence, reserved16;
    u32 reserved32;
};
#if BITS_PER_LONG == 64
static_assert(sizeof(struct rntfs_epoch_member) == 64);
static_assert(offsetof(struct rntfs_epoch_member, owner) == 8);
static_assert(offsetof(struct rntfs_epoch_member, off) == 16);
static_assert(offsetof(struct rntfs_epoch_member, len) == 24);
static_assert(offsetof(struct rntfs_epoch_member, plan) == 32);
static_assert(offsetof(struct rntfs_epoch_member, slots) == 40);
static_assert(offsetof(struct rntfs_epoch_member, input) == 48);
static_assert(offsetof(struct rntfs_epoch_member, sequence) == 56);
static_assert(offsetof(struct rntfs_epoch_member, reserved16) == 58);
static_assert(offsetof(struct rntfs_epoch_member, reserved32) == 60);
#endif
/* Separate large arena WB arrays are mount-owned HEAP, not the legacy
 * queue arrays. One 4096-page staged batch, up to 128 original exact
 * mapped runs of <=32 pages. Immutable until durable publication; held
 * folio refs and writeback bits survive releasing their locks. */
#define RNTFS_BUFFERED_MEMBER_PAGES (RNTFS_BATCH / RNTFS_SCRATCH)
#define RNTFS_BUFFERED_MAX_PAGES (RNTFS_REDO_SLOTS * RNTFS_BUFFERED_MEMBER_PAGES)
#define RNTFS_BUFFERED_WIDE_PAGES (4 * RNTFS_BUFFERED_MEMBER_PAGES)
#define RNTFS_ARENA_WB_MEMBERS 128
#define RNTFS_ARENA_WB_PAGES (RNTFS_ARENA_WB_MEMBERS * RNTFS_BUFFERED_MEMBER_PAGES)
#define RNTFS_ARENA_WB_BYTES (RNTFS_ARENA_WB_PAGES * RNTFS_SCRATCH)
static_assert(RNTFS_ARENA_WB_PAGES == 4096);
static_assert(RNTFS_ARENA_WB_BYTES == 16*1024*1024);
struct rntfs_buffered_batch {
    struct rntfs_dirtystamp time_batch;
    bool borrowed,tail_valid;
    u8 tail_data[RNTFS_SCRATCH]; /* only composed partial physical EOF */
    u32 crc_shift[4][256];
    size_t capacity,member_capacity,count,nr;
    struct folio *folios[RNTFS_ARENA_WB_PAGES];
    struct rntfs_epoch_member items[RNTFS_ARENA_WB_MEMBERS];
    u64 plan[RNTFS_ARENA_WB_PAGES];
    u64 sorted[RNTFS_ARENA_WB_PAGES]; /* pre-I/O exact no physical alias */
    u8 data[];
};
extern int rntfs_arena_append_vector(void *,const void *,void *,const struct rntfs_epoch_member *,size_t,size_t,u8 *,u8 *);
extern size_t rntfs_redo_epoch_vector_abi_size(void);
extern int rntfs_redo_append_epoch_vector(void *, const void *, void *,
          const struct rntfs_epoch_member *, size_t, size_t, u8 *, u8 *, u8, u8 *, u8, u8, void *, u8 *, u8 *);
extern int rntfs_redo_anchor_info(const void *, u64 *, u64 *, u16 *);
extern int rntfs_redo_checkpoint_cached(void *, void *, const u8 *, u8 *, u8);
extern size_t rntfs_redo_snapshot_size(void);
extern int rntfs_redo_capture_snapshot(const void *, const u8 *, void *, u8 *);
extern int rntfs_redo_snapshot_home(void *, void *, const u8 *, u8);
extern int rntfs_redo_snapshot_home_merged(void *, void *, const u8 *, u8 *);
extern u64 rntfs_redo_snapshot_omitted(const void *);
extern u64 rntfs_redo_snapshot_batches(const void *);
extern int rntfs_redo_snapshot_retire(void *, void *, void *, u8 *);
extern u64 rntfs_redo_skipped(const void *);
extern int rntfs_redo_read_visible(void *, const void *, const u8 *, u64, u8 *, size_t);
extern int rntfs_redo_cached_read(void *, const void *, const void *, const u8 *, const void *, const u8 *, u64, u8 *, size_t);
extern int rntfs_redo_attach(void *, const void *, const u8 *, u8 *, u8 *, u8 *, u8 *, u8 *, void *, u8, u8, u64 *);
extern int rntfs_redo_transact(void *, const void *, const void *, void *, u64, u16, u64, size_t, const u64 *, size_t, const u8 *, u8 *);
extern size_t rntfs_journal_workspace_size(void);
extern int rntfs_file_allocated_blocks(const void *, u64 *);
extern int rntfs_alloc_prepare(void *, const void *, const void *, u64, u16, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_alloc_commit(void *, const void *, void *, u64, u16, u64, u16, u64, u64, size_t, const u8 *, const u64 *, u8 *, size_t);
extern int rntfs_alloc_refresh(void *, const void *, void *, u64, u16, u64, u64, u8 *, u8 *);
extern int rntfs_grow_prepare(void *, const void *, const void *, u64, u16, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_grow_commit(void *, const void *, void *, u64, u16, u64, u16, u64, u64, size_t, const u8 *, const u64 *, u8 *, size_t);
extern int rntfs_free_prepare(void *, const void *, const void *, u64, u16, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_free_commit(void *, const void *, void *, u64, u16, u64, u16, const u8 *, const u64 *, u8 *, size_t);
extern int rntfs_free_refresh(void *, const void *, void *, u64, u16, u8 *, u8 *);
extern int rntfs_times_change(void *, const void *, void *, u64, u16, u64, u64, u64, u64, u8 *, u8 *, u8 *);
extern int rntfs_two_prepare(void *, const void *, const void *, u64, u16, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_two_commit(void *, const void *, void *, u64, u16, u64, u16, u64, u64, size_t, const u8 *, const u64 *, u8 *, size_t);
extern int rntfs_two_refresh(void *, const void *, void *, u64, u16, u64, u64, u64, u8 *, u8 *);
extern int rntfs_mapped_prepare(void *, const void *, const void *, u64, u16, size_t, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_mapped_commit(void *, const void *, void *, u64, u16, u64, u16, size_t, u64, u64, size_t, const u8 *, const u64 *, u8 *, size_t);
extern int rntfs_mapped_refresh(void *, const void *, void *, u64, u16, size_t, size_t, u64, const u64 *, u8 *, u8 *);
extern int rntfs_promote_bulk_prepare(void *, const void *, const void *, const void *, const u8 *, u64, u16, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_promote_bulk_commit(void *, const void *, void *, u64, u16, u64, u16, u64, u64, size_t, const u8 *, const u64 *, u8 *, size_t, u8 *);
extern int rntfs_promote_bulk_refresh(void *, const void *, void *, u64, u16, u64, const u64 *, u8 *, u8 *);
extern int rntfs_bulk_prepare(void *, const void *, const void *, const void *, u64, u16, size_t, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_bulk_commit(void *, const void *, void *, u64, u16, u64, u16, size_t, u64, u64, size_t, const u8 *, const u64 *, u8 *, size_t, u8 *);
extern int rntfs_bulk_refresh(void *, const void *, void *, u64, u16, size_t, size_t, u64, const u64 *, u8 *, u8 *);
extern int rntfs_large_prepare(void *, const void *, const void *, const void *, u64, u16, size_t, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_large_commit(void *, const void *, void *, u64, u16, u64, u16, size_t, u64, u64, size_t, const u8 *, const u64 *, u8 *, size_t, u8 *);
extern int rntfs_large_refresh(void *, const void *, void *, u64, u16, size_t, u64, const u64 *, u8 *, u8 *);
extern int rntfs_many_prepare(void *, const void *, const void *, u64, u16, size_t, u64, u64, size_t, const u8 *, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_many_commit(void *, const void *, void *, u64, u16, u64, u16, size_t, u64, u64, size_t, const u8 *, const u64 *, u8 *, size_t);
extern int rntfs_free_many_prepare(void *, const void *, const void *, u64, u16, size_t, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_free_many_commit(void *, const void *, void *, u64, u16, u64, u16, size_t, const u8 *, const u64 *, u8 *, size_t);
extern int rntfs_free_many_refresh(void *, const void *, void *, u64, u16, size_t, const u64 *, u8 *, u8 *);
extern int rntfs_tail_prepare(void *, const void *, const void *, u64, u16, size_t, u64, u64, u8 *, u8 *, u64 *, u16 *, u64 *);
extern int rntfs_tail_commit(void *, const void *, void *, u64, u16, u64, u16, size_t, u64, const u8 *, const u64 *, u8 *, size_t);
extern int rntfs_tail_refresh(void *, const void *, void *, u64, u16, size_t, u64, const u64 *, u8 *, u8 *);
extern int rntfs_unlink_many(void *, const void *, void *, const u8 *, void *, u64, u16, u64, u16, size_t, u8 *, u8 *, u8 *);
extern int rntfs_index_nr_unlink(void *, const void *, void *, const u8 *, void *, u64, u16, u64, u16, size_t, u8 *, u8 *, u8 *, u8 *);


extern int rntfs_hardlink_change(void *, const void *, void *, const u8 *, u64, u16, u64, u16, const u8 *, size_t, u64, u8, u8 *, u8 *, u8 *);
extern int rntfs_namespace_move(void *, const void *, void *, const u8 *, u64, u16, u64, u16, u64, u16, const u8 *, size_t, u64, u8 *, u8 *, u8 *);
int rntfs_write_disk_raw(void *, u64, const u8 *, size_t);
int rntfs_write_redo_record(void *, u64, const u8 *, const u8 *, size_t);
int rntfs_write_redo_spans(void *, const struct rntfs_redo_span_abi *, size_t, size_t);
int rntfs_write_redo_marker_fua(void *, u64, const u8 *, size_t);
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
int rntfs_read_disk_blocks(void *, const u64 *, size_t, u8 *);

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



/* Exact read-only equality against a kernel-owned validated native
 * census witness. Same referenced coherent sb_bread buffer as the
 * ordinary reader; only one bounded aligned native group. No copy of
 * unchanged MFT bytes, no hash and no bypass of the live block read. */
int rntfs_compare_native_block(void *ctx,u64 off,const u8 *expected,size_t count)
{
    struct super_block *sb=ctx;struct buffer_head *bh;u64 end;int equal;
    if(!sb||!expected||!count||sb->s_blocksize!=4096||count>4096||
       !IS_ALIGNED(off,4096)||check_add_overflow(off,(u64)count,&end)||
       end>bdev_nr_bytes(sb->s_bdev))return -EIO;
    bh=sb_bread(sb,off>>sb->s_blocksize_bits);
    if(!bh)return -EIO;
    equal=!memcmp(bh->b_data,expected,count);
    brelse(bh);return equal;
}

/*
 * Synchronous exact old-DATA capture for an already checked, distinct,
 * full-block plan. Same coherent buffer-head cache as sb_bread, not a
 * speculative readahead/direct-device bypass. The inode and mount writer
 * locks keep the ordinary data stable. Validate every ref before I/O, then
 * wait for all exact reads and copy nothing unless every buffer succeeded.
 * Never retry a failed submitted read; caller has not touched the journal.
 */
int rntfs_read_disk_blocks(void *ctx, const u64 *plan, size_t n, u8 *dst)
{
    struct super_block *sb = ctx;
    const struct rntfs_sb *mnt = sb->s_fs_info;
    struct buffer_head *bhs[RNTFS_BATCH / RNTFS_SCRATCH];
    size_t i, j, refs = 0;
    u64 end;
    int rc = -EIO;

    if (!mnt || !mnt->experimental_overwrite || !mnt->journal ||
        sb_rdonly(sb) || bdev_read_only(sb->s_bdev) ||
        sb->s_blocksize != RNTFS_SCRATCH || !plan || !dst ||
        !n || n > ARRAY_SIZE(bhs))
        return -EIO;
    for (i = 0; i < n; i++) {
        if (!IS_ALIGNED(plan[i], RNTFS_SCRATCH) ||
            check_add_overflow(plan[i], (u64)RNTFS_SCRATCH, &end) ||
            end > bdev_nr_bytes(sb->s_bdev))
            return -EIO;
        for (j = 0; j < i; j++)
            if (plan[i] == plan[j])
                return -EIO;
    }
    for (i = 0; i < n; i++) {
        bhs[i] = sb_getblk(sb, plan[i] >> sb->s_blocksize_bits);
        if (!bhs[i]) { rc = -ENOMEM; goto out; }
        refs++;
        /* Earlier transactions completed and flushed. A dirty target is
         * not a proved stable old picture. Refuse conservatively. */
        if (buffer_dirty(bhs[i]))
            goto out;
    }
    bh_read_batch(n, bhs);
    rc = 0;
    for (i = 0; i < n; i++) {
        wait_on_buffer(bhs[i]);
        if (!buffer_uptodate(bhs[i]) || buffer_dirty(bhs[i]))
            rc = -EIO;
    }
    if (!rc)
        for (i = 0; i < n; i++)
            memcpy(dst + i * RNTFS_SCRATCH, bhs[i]->b_data, RNTFS_SCRATCH);
out:
    while (refs)
        brelse(bhs[--refs]);
    return rc;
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

static const struct inode_operations rntfs_dir_iops, rntfs_file_iops, rntfs_link_iops;
static const struct file_operations rntfs_dir_fops, rntfs_file_fops;
static const struct address_space_operations rntfs_aops;
static const struct address_space_operations rntfs_buffered_aops;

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
	size_t size = joint_s_layout && mount->profile && inode->i_ino==mount->profile->id[0] ?
        rntfs_lab_file_state_size() : rntfs_file_state_size();
    size_t small = size;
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
	data->mount = mount;
	rntfs_save_birth(&data->times, info);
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
		if (checked_record) {
            rc = rntfs_cache_file_checked_record(mount->parser, info->sequence, checked_record,
                                                  data->parser, size, data->resident);
            if (rc == -EOPNOTSUPP) {
                checked_record = NULL;
                scratch = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
                if (!scratch) { rc = -ENOMEM; goto fail; }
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
    data->parser_bytes=size;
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
    data->typed_epoch=mount->typed_epoch;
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
		inode->i_mapping->a_ops = ((struct rntfs_sb *)sb->s_fs_info)->redo_buffered ?
			&rntfs_buffered_aops : &rntfs_aops;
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
            entries, capacity, names, name_capacity);
        if (count != -ENOBUFS) break;
        count = rntfs_grow_index_work(sb,&work,&work_size);
        if (count) break;
    } while (true);
	if (count < 0 || count > capacity) {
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
	if (true) {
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
					     cached->names, cached->name_capacity, file_record,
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
	if (rc == 1 && mount->journal_number != selected && !swap_hidden(mount->profile,selected))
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
struct rntfs_emit_context { struct dir_context *ctx; u64 hidden; const struct en_state *profile; };
int rntfs_emit_index(void *context, u64 record, const u8 *name, size_t len, u8 directory)
{
	struct rntfs_emit_context *emit = context;
	struct dir_context *ctx = emit->ctx;
	if (record == emit->hidden || swap_hidden(emit->profile,record)) {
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
	struct rntfs_emit_context emit = { ctx, mount->journal_number, mount->profile };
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
		mutex_lock(&mount->write_lock);
		if (mount->write_failed)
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

static int rntfs_read_folio(struct file *file, struct folio *folio)
{
	struct super_block *sb = folio->mapping->host->i_sb;
	struct bio *bio;
	u64 phys, span;
	u8 *scratch;
	int rc;
    if (((struct rntfs_sb *)sb->s_fs_info)->redo_async) {
        folio_unlock(folio);
        return -EOPNOTSUPP;
    }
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
	if (rntfs_try_folio_multi(folio, REQ_OP_READ))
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

    if (true) { /* fixture: no physical readahead survives reader lock */
        while ((folio = readahead_folio(rac)) != NULL)
            folio_unlock(folio);
        return;
    }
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
			if (rntfs_try_folio_multi(folio, REQ_OP_READ | REQ_RAHEAD))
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

/* Journal-only batch write. A complete block buffer remains coherent with
 * metadata reads through the buffer-head cache. All refs and dirty-state
 * checks precede mutation; submit all under a plug, then wait EVERY buffer
 * (including failures) before returning. PREPARED covers arbitrary partial
 * completion; do not use this path for ordinary short-write semantics. */
static int rntfs_write_disk_batch(void *ctx, u64 base, const u64 *plan,
                                  size_t n, const u8 *src, const u8 *descriptor)
{
    struct super_block *sb = ctx;
    const struct rntfs_sb *mnt = sb->s_fs_info;
    struct buffer_head *bhs[RNTFS_BATCH / RNTFS_SCRATCH + 1];
    u64 offsets[RNTFS_BATCH / RNTFS_SCRATCH + 1];
    u8 order[RNTFS_BATCH / RNTFS_SCRATCH + 1];
    struct blk_plug plug;
    size_t i, j, refs = 0, locked = 0;
    u64 end;
    int rc = -EIO;
    if (!mnt || !mnt->experimental_overwrite || sb_rdonly(sb) ||
        bdev_read_only(sb->s_bdev) || sb->s_blocksize != RNTFS_SCRATCH ||
        !src || !n || n > ARRAY_SIZE(bhs))
        return -EIO;
    if (descriptor) {
        /* Redo-only descriptor + contiguous payload, before any marker.
         * Old ordinary block batches retain the original limit. */
        if (!mnt->redo_async || !mnt->redo_batch_payload || plan || n < 2)
            return -EINVAL;
    } else if (n > RNTFS_BATCH / RNTFS_SCRATCH) {
        return -EIO;
    }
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
        const u8 *bytes = descriptor ?
            (i ? src + (i - 1) * RNTFS_SCRATCH : descriptor) :
            src + i * RNTFS_SCRATCH;
        memcpy(bhs[i]->b_data, bytes, RNTFS_SCRATCH);
        clear_buffer_write_io_error(bhs[i]);
        set_buffer_uptodate(bhs[i]);
        mark_buffer_dirty(bhs[i]);
    }
    while (locked)
        unlock_buffer(bhs[order[--locked]]);
    blk_start_plug(&plug);
    for (i = 0; i < n; i++)
        write_dirty_buffer(bhs[i], REQ_SYNC);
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

int rntfs_write_disk_run(void *ctx, u64 off, const u8 *src, size_t len)
{
    if (!len || len > RNTFS_BATCH || !IS_ALIGNED(len, RNTFS_SCRATCH))
        return -EIO;
    return rntfs_write_disk_batch(ctx, off, NULL, len / RNTFS_SCRATCH, src, NULL);
}

int rntfs_write_disk_blocks(void *ctx, const u64 *plan, size_t count,
                            const u8 *src)
{
    if (!plan)
        return -EINVAL;
    return rntfs_write_disk_batch(ctx, 0, plan, count, src, NULL);
}

/* Complete ONE exact private redo descriptor+payload span in one
 * multi-page BIO instead of a batch of individual buffer-head writes.
 * Completion is NOT durability. The original Rust publication still
 * orders payload flush -> cert write -> cert flush, marker separate.
 *
 * bio_kmalloc at mount, bio_init_inline / bio_uninit each operation
 * (Linux 7.3 API summary). All source pages and vectors established
 * before BH locking. Hold every clean target BH ref and lock through
 * completion, never mark dirty. A failed submitted BIO leaves ALL
 * selected buffers invalid; caller latches, no retry. Full-page,
 * individually-bread buffer-only cache geometry initially required:
 * don't trust a stale uptodate folio to recreate an invalid BH.
 */
static int rntfs_validate_redo_span(struct super_block *sb, u64 off,
                                   const u8 *descriptor, const u8 *payload,
                                   size_t len)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    u64 base, seq, expected, end, marker, journal_end, slot;
    u32 count;
    if (!mnt || !mnt->redo || !mnt->redo_async || !mnt->redo_batch_payload ||
        !mnt->redo_log_bio_enabled || !mnt->experimental_overwrite ||
        mnt->write_failed || mnt->redo_closing || sb_rdonly(sb) ||
        bdev_read_only(sb->s_bdev) || PAGE_SIZE != RNTFS_SCRATCH ||
        sb->s_blocksize != RNTFS_SCRATCH || !descriptor || !payload ||
        !len || len > RNTFS_BATCH || !IS_ALIGNED(len, RNTFS_SCRATCH) ||
        !IS_ALIGNED(off, RNTFS_SCRATCH))
        return -EINVAL;
    lockdep_assert_held(&mnt->write_lock);
    /* Independently bind the exact checked private anchor/slot and
     * descriptor (v2/v3). No caller-selected arbitrary disk interval.
     * Rust already verified checksums, owner/plan and log descriptor. */
    if (memcmp(descriptor, mnt->redo_epoch ? "RNTFRD03" : "RNTFRD02", 8) ||
        get_unaligned_le32(descriptor + 8) != 1)
        return -EINVAL;
    base = get_unaligned_le64(descriptor + 16);
    seq = get_unaligned_le64(descriptor + 64);
    count = get_unaligned_le32(descriptor + 104);
    if (base != mnt->redo_anchor_base ||
        get_unaligned_le64(descriptor + 24) != RNTFS_REDO_LOG_BYTES ||
        get_unaligned_le64(descriptor + 32) != mnt->redo_anchor_limit ||
        get_unaligned_le64(descriptor + 48) != mnt->journal_number ||
        get_unaligned_le16(descriptor + 56) != mnt->redo_anchor_sequence ||
        !seq || !count || count != len / RNTFS_SCRATCH ||
        count > RNTFS_BATCH / RNTFS_SCRATCH || !IS_ALIGNED(base, RNTFS_SCRATCH) ||
        check_add_overflow(base, RNTFS_REDO_LOG_BYTES, &journal_end) ||
        journal_end > mnt->redo_anchor_limit)
        return -EINVAL;
    slot = (seq - 1) % RNTFS_REDO_SLOTS;
    if (check_add_overflow(base, (2 + slot * RNTFS_REDO_SLOT_BLOCKS) * (u64)RNTFS_SCRATCH, &expected) ||
        expected != off || check_add_overflow(expected, (u64)(RNTFS_REDO_SLOT_BLOCKS - 1) * RNTFS_SCRATCH, &marker) ||
        check_add_overflow(off, (u64)RNTFS_SCRATCH + len, &end) ||
        end > marker || end > journal_end || end > bdev_nr_bytes(sb->s_bdev) ||
        (u64)(sector_t)(off >> SECTOR_SHIFT) != (off >> SECTOR_SHIFT))
        return -EINVAL;
    return 0;
}

static int rntfs_write_redo_payload_bio(struct super_block *sb, u64 off,
                                       const u8 *descriptor, const u8 *payload,
                                       size_t len, bool *submitted)
{
    struct rntfs_sb *mnt = sb->s_fs_info;
    struct rntfs_redo_log_work *work;
    struct buffer_head *bhs[RNTFS_REDO_PAYLOAD_PAGES];
    struct bio *bio;
    size_t i, n, refs = 0, locked = 0;
    int rc = -EIO;
    *submitted = false;
    rc=rntfs_validate_redo_span(sb,off,descriptor,payload,len);
    if(rc)return rc;
    rc=-EIO;
    n = 1 + len / RNTFS_SCRATCH;
    work = mnt->redo_log_work;
    if (!work || !work->bio || n > ARRAY_SIZE(work->pages))
        return -EIO;
    bio = work->bio;
    bio_init_inline(bio, sb->s_bdev, RNTFS_REDO_PAYLOAD_PAGES, REQ_OP_WRITE | REQ_SYNC);
    bio->bi_iter.bi_sector = off >> SECTOR_SHIFT;
    for (i = 0; i < n; i++) {
        const u8 *src = i ? payload + (i - 1) * RNTFS_SCRATCH : descriptor;
        void *mapped;
        if (!work->pages[i])
            goto out;
        mapped = kmap_local_page(work->pages[i]);
        memcpy(mapped, src, RNTFS_SCRATCH);
        kunmap_local(mapped);
        if (bio_add_page(bio, work->pages[i], RNTFS_SCRATCH, 0) != RNTFS_SCRATCH) {
            rc = -EOPNOTSUPP; /* pre-I/O fallback only */
            goto out;
        }
    }
    if (bio->bi_iter.bi_size != n * RNTFS_SCRATCH)
        goto out;
    /* All refs before acquiring locks. Exact contiguous block order
     * avoids inversions; snapshot home worker never targets log blocks. */
    for (i = 0; i < n; i++) {
        bhs[i] = sb_getblk(sb, (off + i * RNTFS_SCRATCH) >> sb->s_blocksize_bits);
        if (!bhs[i]) { rc = -ENOMEM; goto out; }
        refs++;
    }
    for (i = 0; i < n; i++) {
        lock_buffer(bhs[i]);
        locked++;
        if (buffer_dirty(bhs[i]))
            goto out;
        if (folio_size(bhs[i]->b_folio) != PAGE_SIZE ||
            folio_test_uptodate(bhs[i]->b_folio)) {
            rc = -EOPNOTSUPP; /* no buffer state/I/O touched */
            goto out;
        }
    }
    for (i = 0; i < n; i++)
        clear_buffer_uptodate(bhs[i]);
    *submitted = true;
    rc = submit_bio_wait(bio);
    if (!rc) {
        for (i = 0; i < n; i++) {
            const u8 *src = i ? payload + (i - 1) * RNTFS_SCRATCH : descriptor;
            memcpy(bhs[i]->b_data, src, RNTFS_SCRATCH);
            clear_buffer_write_io_error(bhs[i]);
            set_buffer_uptodate(bhs[i]);
        }
        mnt->redo_log_spans++;
        mnt->redo_log_blocks += n;
        if (mnt->redo_log_spans <= 2)
            pr_info("RNTFS_REDO_LOG_BIO_COMPLETED span=%llu blocks=%zu\n",
                    (unsigned long long)mnt->redo_log_spans, n);
    } else {
        /* No selected BH is trusted on ambiguous group completion. */
        for (i = 0; i < n; i++)
            clear_buffer_uptodate(bhs[i]);
        mnt->redo_log_failures++;
        pr_err("RNTFS_REDO_LOG_BIO_FAILED sector=%llu blocks=%zu err=%d\n",
                (unsigned long long)(off >> SECTOR_SHIFT), n, rc);
    }
out:
    while (locked)
        unlock_buffer(bhs[--locked]);
    while (refs)
        brelse(bhs[--refs]);
    bio_uninit(bio);
    return rc;
}

/* Only new ordinary redo descriptor+payload completion batch. Rust
 * computes exact contiguous private slot bounds, marker excluded; C
 * validates count, alignment, device bounds, buffers, waits EVERY I/O. */
int rntfs_write_redo_record(void *ctx, u64 off, const u8 *descriptor,
                            const u8 *payload, size_t len)
{
    struct super_block *sb = ctx;
    struct rntfs_sb *mnt = sb ? sb->s_fs_info : NULL;
    if (!descriptor || !payload || !len || len > RNTFS_BATCH ||
        !IS_ALIGNED(len, RNTFS_SCRATCH))
        return -EINVAL;
    if (mnt && mnt->redo_log_bio_enabled) {
        bool submitted;
        int rc = rntfs_write_redo_payload_bio(sb, off, descriptor, payload, len, &submitted);
        if (rc != -EOPNOTSUPP || submitted)
            return rc;
        /* Only an unsupported pre-I/O cache/vector shape can use the
         * ordinary existing completion path. Never retry ambiguity. */
        mnt->redo_log_fallbacks++;
        if (mnt->redo_log_fallbacks == 1)
            pr_info("RNTFS_REDO_LOG_BIO_PRE_IO_FALLBACK\n");
    }
    return rntfs_write_disk_batch(ctx, off, NULL, 1 + len / RNTFS_SCRATCH,
                                  payload, descriptor);
}

/* Whole multi-span payload completion only. All validated sources are
 * private, immutable, and held until every split BIO completes. */
static void rntfs_redo_span_endio(struct bio *bio)
{
    struct rntfs_redo_span_io *w=bio->bi_private;
    w->status=bio->bi_status;
    complete(&w->done);
}
int rntfs_write_redo_spans(void *ctx,const struct rntfs_redo_span_abi *input,
                          size_t n,size_t item_size)
{
    struct super_block *sb=ctx;
    struct rntfs_sb *mnt=sb?sb->s_fs_info:NULL;
    struct rntfs_redo_multi_work *work;
    struct blk_plug plug;
    u8 order[RNTFS_REDO_SLOTS];
    size_t i,j,k,total=0;
    u64 seq,first,end,prior_end=0;
    int rc=-EIO;
    bool submitted=false;
    if (!mnt || !mnt->redo_log_bio_multi || !mnt->redo_epoch ||
        !input || !IS_ALIGNED((unsigned long)input,__alignof__(*input)) || n<2 || n>RNTFS_REDO_SLOTS || item_size!=sizeof(*input) ||
        !mnt->redo_multi_work || !mnt->redo_log_bio_enabled)
        return -EINVAL;
    lockdep_assert_held(&mnt->write_lock);
    work=mnt->redo_multi_work;
    /* Every span's complete exact identity and range before any I/O. */
    first=0;
    for (i=0;i<n;i++) {
        const struct rntfs_redo_span_abi *s=&input[i];
        rc=rntfs_validate_redo_span(sb,s->off,s->descriptor,s->payload,s->len);
        if(rc)return rc;
        if (!i) first=get_unaligned_le64(s->descriptor+64);
        if (check_add_overflow(first,(u64)i,&seq) ||
            get_unaligned_le64(s->descriptor+64)!=seq ||
            get_unaligned_le64(s->descriptor+108)!=first ||
            get_unaligned_le16(s->descriptor+116)!=i ||
            get_unaligned_le16(s->descriptor+118)!=n)
            return -EINVAL;
        j=i;while(j && input[order[j-1]].off>s->off){order[j]=order[j-1];j--;}
        order[j]=i;
    }
    for(i=0;i<n;i++) {
        const struct rntfs_redo_span_abi *s=&input[order[i]];
        if (check_add_overflow(s->off,(u64)RNTFS_SCRATCH+s->len,&end) ||
            (i && prior_end>s->off))return -EINVAL;
        prior_end=end;
    }
    rc=-EIO;
    /* Reset all selected runtime fields before any possible setup exit. */
    for(i=0;i<n;i++){
        struct rntfs_redo_span_io *w=&work->span[i];
        if(WARN_ON(w->refs||w->locked||w->initialized))return -EIO;
        w->n=w->refs=w->locked=0;w->initialized=false;
    }
    /* Init all vectors before any buffer locking. */
    for(i=0;i<n;i++) {
        const struct rntfs_redo_span_abi *s=&input[i];struct rntfs_redo_span_io *w=&work->span[i];
        w->n=1+s->len/RNTFS_SCRATCH;w->refs=w->locked=0;w->initialized=false;
        if(!w->bio||w->n>ARRAY_SIZE(w->pages))goto out;
        bio_init_inline(w->bio,sb->s_bdev,RNTFS_REDO_PAYLOAD_PAGES,REQ_OP_WRITE|REQ_SYNC);
        w->initialized=true;w->bio->bi_iter.bi_sector=s->off>>SECTOR_SHIFT;
        init_completion(&w->done);w->status=BLK_STS_OK;
        w->bio->bi_private=w;w->bio->bi_end_io=rntfs_redo_span_endio;
        for(j=0;j<w->n;j++) {
            const u8 *src=j?s->payload+(j-1)*RNTFS_SCRATCH:s->descriptor;void *p;
            if(!w->pages[j])goto out;
            p=kmap_local_page(w->pages[j]);memcpy(p,src,RNTFS_SCRATCH);kunmap_local(p);
            if(bio_add_page(w->bio,w->pages[j],RNTFS_SCRATCH,0)!=RNTFS_SCRATCH){rc=-EOPNOTSUPP;goto out;}
        }
        if(w->bio->bi_iter.bi_size!=w->n*RNTFS_SCRATCH)goto out;
        total+=w->n;
    }
    for(i=0;i<n;i++) {
        struct rntfs_redo_span_io *w;
        k=order[i];w=&work->span[k];
        for(j=0;j<w->n;j++) {
            w->bhs[j]=sb_getblk(sb,(input[k].off+j*RNTFS_SCRATCH)>>sb->s_blocksize_bits);
            if(!w->bhs[j]){rc=-ENOMEM;goto out;}w->refs++;
        }
    }
    for(i=0;i<n;i++) {
        struct rntfs_redo_span_io *w=&work->span[order[i]];
        for(j=0;j<w->n;j++) {
            struct buffer_head *bh=w->bhs[j];lock_buffer(bh);w->locked++;
            if(buffer_dirty(bh))goto out;
            if(folio_size(bh->b_folio)!=PAGE_SIZE||folio_test_uptodate(bh->b_folio)){rc=-EOPNOTSUPP;goto out;}
        }
    }
    for(i=0;i<n;i++) {struct rntfs_redo_span_io *w=&work->span[i];for(j=0;j<w->n;j++)clear_buffer_uptodate(w->bhs[j]);}
    submitted=true;
    blk_start_plug(&plug);
    for(i=0;i<n;i++)submit_bio(work->span[i].bio);
    blk_finish_plug(&plug);
    rc=0;
    for(i=0;i<n;i++){struct rntfs_redo_span_io *w=&work->span[i];wait_for_completion(&w->done);if(w->status!=BLK_STS_OK)rc=-EIO;}
    if(!rc){
        for(i=0;i<n;i++){struct rntfs_redo_span_io *w=&work->span[i];for(j=0;j<w->n;j++){
            const u8 *src=j?input[i].payload+(j-1)*RNTFS_SCRATCH:input[i].descriptor;
            memcpy(w->bhs[j]->b_data,src,RNTFS_SCRATCH);clear_buffer_write_io_error(w->bhs[j]);set_buffer_uptodate(w->bhs[j]);}}
        mnt->redo_multi_epochs++;mnt->redo_multi_spans+=n;mnt->redo_multi_blocks+=total;
        if(mnt->redo_multi_epochs==1)pr_info("RNTFS_REDO_MULTI_BIO_COMPLETED spans=%zu blocks=%zu\n",n,total);
    }else{
        /* Every selected BH remains invalid, even completed members. */
        mnt->redo_multi_failed++;pr_err("RNTFS_REDO_MULTI_BIO_FAILED spans=%zu blocks=%zu\n",n,total);
    }
out:
    for(i=n;i>0;i--){struct rntfs_redo_span_io *w=&work->span[order[i-1]];while(w->locked)unlock_buffer(w->bhs[--w->locked]);while(w->refs)brelse(w->bhs[--w->refs]);}
    for(i=0;i<n;i++){struct rntfs_redo_span_io *w=&work->span[i];if(w->initialized){bio_uninit(w->bio);w->initialized=false;}}
    if(rc==-EOPNOTSUPP&&!submitted){
        mnt->redo_multi_fallback++;
        for(i=0;i<n;i++){rc=rntfs_write_redo_record(ctx,input[i].off,input[i].descriptor,input[i].payload,input[i].len);if(rc)return rc;}
        return 0;
    }
    return rc;
}

/* Only the exact private redo marker, after all payload completions.
 * Linux PREFLUSH orders previously completed writes to stable storage
 * before this BIO, FUA guarantees marker stability at successful return.
 * Do NOT mark a bufferhead dirty before submitting PREFLUSH: an ordinary
 * flusher could otherwise publish the marker out of order. Own a separate
 * immutable page/BIO and hold the clean cache target lock/ref through I/O.
 * After success update its coherent non-dirty cached image. On ambiguity
 * invalidate it; the original Rust append caller latches all writes.
 * No fallback/retry and no access to live Rust &mut State in this callback. */
int rntfs_write_redo_marker_fua(void *ctx, u64 off, const u8 *src, size_t len)
{
    struct super_block *sb = ctx;
    struct rntfs_sb *mnt;
    struct buffer_head *bh = NULL;
    struct page *page;
    struct bio *bio = NULL;
    void *mapped;
    u64 base, seq, expected, end, journal_end, slot, block;
    u32 count;
    int rc = -EIO;
    if (!sb || !src || len != RNTFS_SCRATCH || PAGE_SIZE != RNTFS_SCRATCH ||
        sb->s_blocksize != RNTFS_SCRATCH || sb_rdonly(sb) || bdev_read_only(sb->s_bdev) ||
        !IS_ALIGNED(off, RNTFS_SCRATCH) || check_add_overflow(off, (u64)RNTFS_SCRATCH, &end) ||
        end > bdev_nr_bytes(sb->s_bdev))
        return -EINVAL;
    mnt = sb->s_fs_info;
    if (!mnt || !mnt->redo || !mnt->redo_async || !mnt->redo_marker_fua ||
        !mnt->experimental_overwrite || memcmp(src, "RNTFRC02", 8) ||
        get_unaligned_le32(src + 8) != 1)
        return -EINVAL;
    lockdep_assert_held(&mnt->write_lock);
    base = get_unaligned_le64(src + 16);
    seq = get_unaligned_le64(src + 64);
    count = get_unaligned_le32(src + 72);
    if (base != mnt->redo_anchor_base || get_unaligned_le64(src + 24) != RNTFS_REDO_LOG_BYTES ||
        get_unaligned_le64(src + 32) != mnt->redo_anchor_limit ||
        get_unaligned_le64(src + 48) != mnt->journal_number ||
        get_unaligned_le16(src + 56) != mnt->redo_anchor_sequence || !seq || !count ||
        count > RNTFS_BATCH / RNTFS_SCRATCH || !IS_ALIGNED(base, RNTFS_SCRATCH) ||
        check_add_overflow(base, RNTFS_REDO_LOG_BYTES, &journal_end) ||
        journal_end > mnt->redo_anchor_limit || end > journal_end)
        return -EINVAL;
    slot = (seq - 1) % RNTFS_REDO_SLOTS;
    block = 2 + slot * RNTFS_REDO_SLOT_BLOCKS + (RNTFS_REDO_SLOT_BLOCKS - 1);
    if (check_add_overflow(base, block * (u64)RNTFS_SCRATCH, &expected) || expected != off ||
        (u64)(sector_t)(off >> SECTOR_SHIFT) != (off >> SECTOR_SHIFT))
        return -EINVAL;
    page = alloc_page(GFP_NOFS);
    if (!page)
        return -ENOMEM;
    mapped = kmap_local_page(page);
    memcpy(mapped, src, RNTFS_SCRATCH);
    kunmap_local(mapped);
    bio = bio_alloc(sb->s_bdev, 1, REQ_OP_WRITE | REQ_SYNC | REQ_PREFLUSH | REQ_FUA, GFP_NOFS);
    if (!bio) { rc = -ENOMEM; goto out; }
    bio->bi_iter.bi_sector = off >> SECTOR_SHIFT;
    if (bio_add_page(bio, page, RNTFS_SCRATCH, 0) != RNTFS_SCRATCH)
        goto out;
    bh = sb_getblk(sb, off >> sb->s_blocksize_bits);
    if (!bh) { rc = -ENOMEM; goto out; }
    lock_buffer(bh);
    if (buffer_dirty(bh)) {
        unlock_buffer(bh);
        goto out;
    }
    clear_buffer_uptodate(bh);
    rc = submit_bio_wait(bio);
    if (!rc) {
        memcpy(bh->b_data, src, RNTFS_SCRATCH);
        clear_buffer_write_io_error(bh);
        set_buffer_uptodate(bh);
        mnt->redo_fua_markers++;
    } else {
        clear_buffer_uptodate(bh);
        pr_err("RNTFS_REDO_FUA_MARKER_FAILED sector=%llu err=%d\n",
               (unsigned long long)(off >> SECTOR_SHIFT), rc);
    }
    unlock_buffer(bh);
out:
    if (bh)
        brelse(bh);
    if (bio)
        bio_put(bio);
    __free_page(page);
    return rc;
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
#define RNTFS_MAX_UNLINK_LARGE_CLUSTERS 11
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

/* Small map journal workspace shares the same opt-in ordered batching
 * protocol. Keep the default one-block scratch and an explicit 8-target
 * limit even if the generic journal grows later. */
static size_t rntfs_small_workspace(const struct rntfs_sb *mnt, size_t count)
{
    size_t size;
    if (count < 4 || count > RNTFS_MAX_MANY_BLOCKS)
        return 0;
    size = mnt->batch_alloc ? rntfs_metadata_workspace_size(count) : RNTFS_SCRATCH;
    return size && size <= (RNTFS_MAX_MANY_BLOCKS + 1) * RNTFS_SCRATCH ? size : 0;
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
	size_t work_size;
	int rc;
	if (!mnt->journal || !data || !data->resident || data->compression_unit ||
	    i_size_read(inode) > RNTFS_MAX_RESIDENT_SIZE ||
	    new_size <= RNTFS_MAX_RESIDENT_SIZE || new_size > RNTFS_MAX_ALLOCATION_SIZE ||
	    off > new_size || count > new_size - off)
		return -EOPNOTSUPP;
	rc = rntfs_time100ns(&time100ns);
	if (rc)
		return rc;
	work_size = rntfs_small_workspace(mnt, RNTFS_ALLOCATION_BLOCKS);
	if (!work_size) return -EINVAL;
	blocks = kvmalloc(RNTFS_ALLOCATION_BLOCKS * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kvmalloc(work_size, GFP_NOFS);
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
				count, blocks, plan, scratch, work_size);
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
	kvfree(scratch);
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
	size_t work_size;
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
	work_size = rntfs_small_workspace(mnt, RNTFS_GROW_BLOCKS);
	if (!work_size) return -EINVAL;
	blocks = kvmalloc(RNTFS_GROW_BLOCKS * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kvmalloc(work_size, GFP_NOFS);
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
			       count, blocks, plan, scratch, work_size);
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
	kvfree(scratch);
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
	size_t work_size;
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
	work_size = rntfs_small_workspace(mnt, RNTFS_TWO_BLOCKS);
	if (!work_size) return -EINVAL;
	blocks = kvmalloc(RNTFS_TWO_BLOCKS * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kvmalloc(work_size, GFP_NOFS);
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
			       count, blocks, plan, scratch, work_size);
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
	kvfree(scratch);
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
	size_t work_size;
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
	work_size = rntfs_small_workspace(mnt, n + 3);
	if (!work_size) return -EINVAL;
	blocks = kvmalloc((n + 3) * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kvmalloc(work_size, GFP_NOFS);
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
			       count, blocks, plan, scratch, work_size);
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
	kvfree(scratch);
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
	size_t work_size;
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
	work_size = rntfs_small_workspace(mnt, n + 5);
	if (!work_size) return -EINVAL;
	blocks = kvmalloc((n + 5) * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kvmalloc(work_size, GFP_NOFS);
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
			       count, blocks, plan, scratch, work_size);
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
	kvfree(scratch);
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
	size_t work_size;
	int rc;
	if (!mnt->journal || !data || data->resident || data->compression_unit ||
	    !old_size || old_size > RNTFS_MAX_ALLOCATION_SIZE)
		return -EOPNOTSUPP;
	rc = rntfs_time100ns(&time100ns);
	if (rc)
		return rc;
	work_size = rntfs_small_workspace(mnt, RNTFS_FREE_BLOCKS);
	if (!work_size) return -EINVAL;
	blocks = kvmalloc(RNTFS_FREE_BLOCKS * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kvmalloc(work_size, GFP_NOFS);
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
			       inode->i_generation, parent, parent_seq, blocks, plan, scratch, work_size);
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
	kvfree(scratch);
	kfree(resident);
	return rc;
}

/* Bounded multi-cluster truncate-to-zero, one native bitmap block. */
static int rntfs_free_many_locked(struct inode *inode)
{
	struct super_block *sb = inode->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct rntfs_file_data *data = inode->i_private;
	struct address_space *mapping = inode->i_mapping;
	u64 parent, plan[RNTFS_MAX_MANY_BLOCKS], time100ns, old_size = i_size_read(inode);
	u16 parent_seq;
	size_t n = inode->i_blocks / (RNTFS_SCRATCH / 512);
	u8 *blocks = NULL, *scratch = NULL, *resident = NULL;
	size_t work_size;
	int rc;
	if (!mnt->journal || !data || data->resident || data->compression_unit ||
	    n < 2 || n > RNTFS_MAX_MAPPED_CLUSTERS ||
	    inode->i_blocks != n * (RNTFS_SCRATCH / 512) ||
	    !old_size || old_size > n * RNTFS_SCRATCH)
		return -EOPNOTSUPP;
	rc = rntfs_time100ns(&time100ns);
	if (rc)
		return rc;
	work_size = rntfs_small_workspace(mnt, n + 4);
	if (!work_size) return -EINVAL;
	blocks = kvmalloc((n + 4) * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kvmalloc(work_size, GFP_NOFS);
	resident = kzalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!blocks || !scratch || !resident) { rc = -ENOMEM; goto out; }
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
			       inode->i_generation, parent, parent_seq, n, blocks, plan, scratch, work_size);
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
	kvfree(scratch);
	kfree(resident);
	return rc;
}

/* Positive truncate releasing trailing allocation. */
static int rntfs_tail_locked(struct inode *inode, u64 new_size)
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
	size_t work_size;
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
	work_size = rntfs_small_workspace(mnt, n + 4);
	if (!work_size) return -EINVAL;
	blocks = kvmalloc((n + 4) * RNTFS_SCRATCH, GFP_NOFS);
	scratch = kvmalloc(work_size, GFP_NOFS);
	inline_buf = kmalloc(RNTFS_SCRATCH, GFP_NOFS);
	if (!blocks || !scratch || !inline_buf) { rc = -ENOMEM; goto out; }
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
			       inode->i_generation, parent, parent_seq, n, new_size, blocks, plan, scratch, work_size);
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
	kvfree(scratch);
	kfree(inline_buf);
	return rc;
}

/* Caller holds inode_lock and mount write_lock. No mmap/splice in journal
 * mode, reads use the same mount mutex. Invalidate all tiny resident
 * file folios before committing its data/FILENAME/parent-index size update. */
/* One atomic bounded expansion into a new 5..12-cluster mapping. All
 * buffers, including the fresh cache parsing areas, are allocated first. */
static int rntfs_bulk_locked(struct inode *inode, u64 new_size, u64 off,
                             const u8 *input, size_t count)
{
    struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct rntfs_file_data *data=inode->i_private;
    struct address_space *mapping=inode->i_mapping;
    size_t old_n=inode->i_blocks/(RNTFS_SCRATCH/512);
    size_t n=DIV_ROUND_UP_ULL(new_size,RNTFS_SCRATCH);
    u64 old_size=i_size_read(inode),parent,plan[RNTFS_MAX_BULK_BLOCKS],time100ns;
    u16 parent_seq;
    size_t work_size;
    u8 *blocks=NULL,*scratch=NULL,*inline_buf=NULL,attempted=0;
    int rc;
    if (!mnt->journal || !data || data->resident || data->compression_unit ||
        !old_n || old_n>=RNTFS_MAX_BULK_CLUSTERS || inode->i_blocks!=old_n*(RNTFS_SCRATCH/512) ||
        !old_size || old_size>old_n*RNTFS_SCRATCH || n<5 || n>RNTFS_MAX_BULK_CLUSTERS ||
        new_size<=old_n*RNTFS_SCRATCH || new_size>RNTFS_MAX_BULK_SIZE || off>new_size || count>new_size-off)
        return -EOPNOTSUPP;
    work_size=mnt->batch_alloc?rntfs_metadata_workspace_size(n+4):RNTFS_SCRATCH;
    if(!work_size||work_size>(RNTFS_MAX_BULK_BLOCKS+1)*RNTFS_SCRATCH)return -EINVAL;
    rc=rntfs_time100ns(&time100ns);if(rc)return rc;
    blocks=kvmalloc((n+4)*RNTFS_SCRATCH,GFP_NOFS);
    scratch=kvmalloc(work_size,GFP_NOFS);inline_buf=kmalloc(RNTFS_SCRATCH,GFP_NOFS);
    if(!blocks||!scratch||!inline_buf){rc=-ENOMEM;goto out;}
    rc=rntfs_bulk_prepare(sb,mnt->parser,mnt->journal,data->parser,inode->i_ino,inode->i_generation,
        old_n,new_size,off,count,input,time100ns,blocks,scratch,&parent,&parent_seq,plan);
    if(rc)goto out;
    filemap_invalidate_lock(mapping);
    rc=filemap_write_and_wait(mapping);if(!rc)rc=invalidate_inode_pages2(mapping);
    if(rc)goto cache_unlock;
    rc=rntfs_bulk_commit(sb,mnt->parser,mnt->journal,inode->i_ino,inode->i_generation,
        parent,parent_seq,old_n,new_size,off,count,blocks,plan,scratch,work_size,&attempted);
    if(!rc)rc=rntfs_bulk_refresh(sb,mnt->parser,data->parser,inode->i_ino,inode->i_generation,
        old_n,n,new_size,plan+1,scratch,inline_buf);
    if(rc){if(attempted){WRITE_ONCE(mnt->write_failed,true);mapping_set_error(mapping,rc);}goto cache_unlock;}
    data->write_verified=false;i_size_write(inode,new_size);
    inode_set_mtime_to_ts(inode,rntfs_ntfs_timestamp(time100ns));inode_set_ctime_to_ts(inode,rntfs_ntfs_timestamp(time100ns));
    inode->i_blocks=n*RNTFS_SCRATCH/512;
cache_unlock:
    filemap_invalidate_unlock(mapping);
out:
    kvfree(blocks);kvfree(scratch);kfree(inline_buf);return rc;
}

/* Retain, release a suffix, or return a large mapped file to resident
 * zero. The same allocation/cache and lock discipline as bulk expansion. */
static int rntfs_large_locked(struct inode *inode, u64 new_size, u64 off,
                             const u8 *input, size_t count)
{
    struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct rntfs_file_data *data=inode->i_private;
    struct address_space *mapping=inode->i_mapping;
    size_t n=inode->i_blocks/(RNTFS_SCRATCH/512);
    size_t keep=DIV_ROUND_UP_ULL(new_size,RNTFS_SCRATCH);
    u64 old_size=i_size_read(inode),parent,plan[RNTFS_MAX_BULK_BLOCKS],time100ns;
    u16 parent_seq;
    size_t work_size;
    u8 *blocks=NULL,*scratch=NULL,*resident=NULL,attempted=0;
    int rc;
    if (!mnt->journal || !data || data->resident || data->compression_unit || n<5 || n>RNTFS_MAX_BULK_CLUSTERS ||
        inode->i_blocks!=n*(RNTFS_SCRATCH/512) || !old_size || old_size>n*RNTFS_SCRATCH || keep>n ||
        new_size>n*RNTFS_SCRATCH || off>new_size || count>new_size-off)
        return -EOPNOTSUPP;
    work_size=mnt->batch_alloc?rntfs_metadata_workspace_size(n+4):RNTFS_SCRATCH;
    if(!work_size||work_size>(RNTFS_MAX_BULK_BLOCKS+1)*RNTFS_SCRATCH)return -EINVAL;
    rc=rntfs_time100ns(&time100ns);if(rc)return rc;
    blocks=kvmalloc((n+4)*RNTFS_SCRATCH,GFP_NOFS);
    scratch=kvmalloc(work_size,GFP_NOFS);resident=kzalloc(RNTFS_SCRATCH,GFP_NOFS);
    if(!blocks||!scratch||!resident){rc=-ENOMEM;goto out;}
    rc=rntfs_large_prepare(sb,mnt->parser,mnt->journal,data->parser,inode->i_ino,inode->i_generation,
        n,new_size,off,count,input,time100ns,blocks,scratch,&parent,&parent_seq,plan);
    if(rc)goto out;
    filemap_invalidate_lock(mapping);
    rc=filemap_write_and_wait(mapping);if(!rc)rc=invalidate_inode_pages2(mapping);
    if(rc)goto cache_unlock;
    rc=rntfs_large_commit(sb,mnt->parser,mnt->journal,inode->i_ino,inode->i_generation,
        parent,parent_seq,n,new_size,off,count,blocks,plan,scratch,work_size,&attempted);
    if(!rc)rc=rntfs_large_refresh(sb,mnt->parser,data->parser,inode->i_ino,inode->i_generation,n,new_size,plan+1,scratch,resident);
    if(rc){if(attempted){WRITE_ONCE(mnt->write_failed,true);mapping_set_error(mapping,rc);}goto cache_unlock;}
    if(!keep){data->resident=resident;resident=NULL;}
    data->write_verified=false;i_size_write(inode,new_size);
    inode_set_mtime_to_ts(inode,rntfs_ntfs_timestamp(time100ns));inode_set_ctime_to_ts(inode,rntfs_ntfs_timestamp(time100ns));
    inode->i_blocks=keep*RNTFS_SCRATCH/512;
cache_unlock:
    filemap_invalidate_unlock(mapping);
out:
    kvfree(blocks);kvfree(scratch);kfree(resident);return rc;
}

/* Direct promotion from a small resident file into multiple clusters,
 * without committing a first-cluster allocation as a separate step. */
static int rntfs_promote_bulk_locked(struct inode *inode, u64 new_size, u64 off,
                                     const u8 *input, size_t count)
{
    struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct rntfs_file_data *data=inode->i_private;
    struct address_space *mapping=inode->i_mapping;
    size_t n=DIV_ROUND_UP_ULL(new_size,RNTFS_SCRATCH);
    u64 old_size=i_size_read(inode),parent,plan[RNTFS_MAX_BULK_BLOCKS],time100ns;
    u16 parent_seq;
    size_t work_size;
    u8 *blocks=NULL,*scratch=NULL,*inline_buf=NULL,attempted=0;
    int rc;
    if (!mnt->journal || !data || !data->resident || data->compression_unit || old_size>RNTFS_MAX_RESIDENT_SIZE ||
        n<2 || n>RNTFS_MAX_BULK_CLUSTERS || new_size>RNTFS_MAX_BULK_SIZE || off>new_size || count>new_size-off)
        return -EOPNOTSUPP;
    work_size=mnt->batch_alloc?rntfs_metadata_workspace_size(n+4):RNTFS_SCRATCH;
    if(!work_size||work_size>(RNTFS_MAX_BULK_BLOCKS+1)*RNTFS_SCRATCH)return -EINVAL;
    rc=rntfs_time100ns(&time100ns);if(rc)return rc;
    blocks=kvmalloc((n+4)*RNTFS_SCRATCH,GFP_NOFS);scratch=kvmalloc(work_size,GFP_NOFS);inline_buf=kmalloc(RNTFS_SCRATCH,GFP_NOFS);
    if(!blocks||!scratch||!inline_buf){rc=-ENOMEM;goto out;}
    rc=rntfs_promote_bulk_prepare(sb,mnt->parser,mnt->journal,data->parser,data->resident,inode->i_ino,inode->i_generation,
        new_size,off,count,input,time100ns,blocks,scratch,&parent,&parent_seq,plan);
    if(rc)goto out;
    filemap_invalidate_lock(mapping);
    rc=filemap_write_and_wait(mapping);if(!rc)rc=invalidate_inode_pages2(mapping);
    if(rc)goto cache_unlock;
    rc=rntfs_promote_bulk_commit(sb,mnt->parser,mnt->journal,inode->i_ino,inode->i_generation,
        parent,parent_seq,new_size,off,count,blocks,plan,scratch,work_size,&attempted);
    if(!rc)rc=rntfs_promote_bulk_refresh(sb,mnt->parser,data->parser,inode->i_ino,inode->i_generation,new_size,plan+1,scratch,inline_buf);
    if(rc){if(attempted){WRITE_ONCE(mnt->write_failed,true);mapping_set_error(mapping,rc);}goto cache_unlock;}
    kfree(data->resident);data->resident=NULL;data->write_verified=false;i_size_write(inode,new_size);
    inode_set_mtime_to_ts(inode,rntfs_ntfs_timestamp(time100ns));inode_set_ctime_to_ts(inode,rntfs_ntfs_timestamp(time100ns));
    inode->i_blocks=n*RNTFS_SCRATCH/512;
cache_unlock:
    filemap_invalidate_unlock(mapping);
out:
    kvfree(blocks);kvfree(scratch);kfree(inline_buf);return rc;
}

static int rntfs_resize_locked(struct inode *inode, u64 new_size, u64 off,
				const u8 *input, size_t count)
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
	if (new_size==old_size && !count)
        return 0;
	if (data && !data->resident) {
        if (inode->i_blocks > RNTFS_MAX_MAPPED_SIZE / 512) {
            if (new_size>(u64)inode->i_blocks*512 && new_size>old_size)
                return rntfs_bulk_locked(inode,new_size,off,input,count);
            return rntfs_large_locked(inode,new_size,off,input,count);
        }
        if (new_size>RNTFS_MAX_MAPPED_SIZE && new_size>old_size)
            return rntfs_bulk_locked(inode,new_size,off,input,count);
		if (inode->i_blocks > RNTFS_SCRATCH / 512) {
			if (!new_size && !off && !count)
				return rntfs_free_many_locked(inode);
			if (new_size && new_size < old_size && !off && !count &&
			    DIV_ROUND_UP_ULL(new_size, RNTFS_SCRATCH) <
			    inode->i_blocks / (RNTFS_SCRATCH / 512))
				return rntfs_tail_locked(inode, new_size);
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
	if (new_size > RNTFS_SCRATCH)
        return rntfs_promote_bulk_locked(inode,new_size,off,input,count);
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
	scratch = kvmalloc(rntfs_metadata_workspace_size(3), GFP_NOFS);
	if (!blocks || !scratch) { rc = -ENOMEM; goto out; }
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

/* Shared original write path. A combined attempt is always ordinary
 * same-size nonresident DATA, checked under the original writer locks.
 * `attempted` becomes true before any journal transaction call: a caller
 * may fall back independently ONLY while it remains false. */
/* Async redo owns the committed cache until immutable home images and
 * the alternate tail have both completed their durable flush. Fixed maps
 * cannot change in this mode. Worker never retains an inode/file/task. */
static void rntfs_latch_write_failed_locked(struct rntfs_sb *mnt)
{
    lockdep_assert_held(&mnt->write_lock);
    WRITE_ONCE(mnt->write_failed, true);
    if (mnt->redo_overlap)
        wake_up_all(&mnt->redo_wait);
    if (mnt->redo_epoch_queue)
        wake_up_all(&mnt->epoch_queue_wait);
}
static void rntfs_redo_checkpoint_error_locked(struct rntfs_sb *mnt, int rc)
{
    rntfs_latch_write_failed_locked(mnt);
    errseq_set(&mnt->redo_sb->s_wb_err, rc);
    pr_err("rustntfs: redo checkpoint failed (%d); explicit recovery required\n", rc);
    wake_up_all(&mnt->redo_wait);
}
/* Snapshot ownership/workspace are exclusive to one checkpoint; home
 * I/O may happen outside write_lock, account only after durable tail. */
static int rntfs_redo_snapshot_apply(struct rntfs_sb *mnt)
{
    if (mnt->redo_merge)
        return rntfs_redo_snapshot_home_merged(mnt->redo_sb, mnt->redo_snapshot,
                                              mnt->redo_snapshot_cache, mnt->redo_merge_work);
    return rntfs_redo_snapshot_home(mnt->redo_sb, mnt->redo_snapshot,
                                    mnt->redo_snapshot_cache, mnt->redo_coalesce);
}
static void rntfs_redo_snapshot_account_locked(struct rntfs_sb *mnt)
{
    lockdep_assert_held(&mnt->write_lock);
    if (mnt->redo_merge) {
        u64 omitted = rntfs_redo_snapshot_omitted(mnt->redo_snapshot);
        u64 batches = rntfs_redo_snapshot_batches(mnt->redo_snapshot);
        if (!mnt->redo_merge_batches)
            pr_info("RNTFS_REDO_MERGED_FIRST_RETIRE omitted=%llu batches=%llu\n",
                    (unsigned long long)omitted, (unsigned long long)batches);
        mnt->redo_merge_omitted += omitted;
        mnt->redo_merge_batches += batches;
    }
}
/* Synchronous opportunistic fusion only. The worker's immutable snapshot
 * cannot be borrowed while checkpointing. New epoch admission already
 * proved fit in the OLD free ring, without spending the retiring prefix. */
static unsigned int rntfs_fuse_delay_ms(struct rntfs_sb *mnt)
{
#ifdef RNTFS_TEST_PACKED_BUFFERED
    if (mnt->redo_buffered) return 5000;
#endif
#ifdef RNTFS_TEST_PACKED_FUSION
    /* Correctness-only deterministic two-epoch cut module, not timed. */
    if (mnt->redo_packed_fuse)
        return 5000;
#endif
    return RNTFS_REDO_DELAY_MS;
}
static int rntfs_fuse_ready_locked(struct rntfs_sb *mnt)
{
    int rc;
    lockdep_assert_held(&mnt->write_lock);
    if (!mnt->redo_packed_fuse || mnt->redo_checkpointing ||
        !rntfs_redo_pending(mnt->redo))
        return 0;
    if (mnt->write_failed || mnt->redo_closing)
        return -EIO;
#ifdef RNTFS_TEST_PACKED_FUSION
    pr_info("RNTFS_TEST_PACKED_FUSION\n");
    return 1;
#endif
    rc=rntfs_redo_should_checkpoint(mnt->redo,mnt->redo_packed_highwater);
    if (rc<0)
        rntfs_redo_checkpoint_error_locked(mnt,rc);
    return rc;
}
#define RNTFS_FUSION_ARGS(m,f) ((f)>0?(m)->redo_snapshot:NULL), \
    ((f)>0?(m)->redo_snapshot_cache:NULL), ((f)>0?(m)->redo_merge_work:NULL)
static void rntfs_fuse_account_locked(struct rntfs_sb *mnt)
{
    lockdep_assert_held(&mnt->write_lock);
    rntfs_redo_snapshot_account_locked(mnt);
    if (!mnt->redo_packed_fusions)
        pr_info("RNTFS_REDO_PACKED_FUSED_FIRST_RETIRE\n");
    mnt->redo_packed_fusions++;
    /* New-only pending suffix after both shared barriers. Rearm its finite
     * age; never wait for/cancel a worker synchronously while locked. */
    if (!mnt->redo_closing && !mnt->write_failed)
        mod_delayed_work(mnt->redo_wq,&mnt->redo_work,msecs_to_jiffies(rntfs_fuse_delay_ms(mnt)));
}
static int rntfs_packed_admit_locked(struct rntfs_sb *mnt,size_t members,size_t blocks)
{
    int rc;
    lockdep_assert_held(&mnt->write_lock);
    rc=rntfs_redo_can_admit(mnt->redo,members,blocks);
    if(rc<0)rntfs_redo_checkpoint_error_locked(mnt,rc);
    return rc;
}
static int rntfs_redo_checkpoint_locked(struct rntfs_sb *mnt)
{
    int rc;
    lockdep_assert_held(&mnt->write_lock);
    if (mnt->write_failed)
        return -EIO;
    if (WARN_ON_ONCE(mnt->redo_checkpointing)) {
        rntfs_redo_checkpoint_error_locked(mnt, -EIO);
        return -EIO;
    }
    if (mnt->redo_merge && rntfs_redo_pending(mnt->redo)) {
        /* Same exact merged algorithm for full-ring synchronous fallback
         * and final clean drain. No other snapshot is outstanding. */
        rc = rntfs_redo_capture_snapshot(mnt->redo, mnt->redo_cache,
                                        mnt->redo_snapshot, mnt->redo_snapshot_cache);
        if (!rc)
            rc = rntfs_redo_snapshot_apply(mnt);
        if (!rc)
            rc = rntfs_redo_snapshot_retire(mnt->redo_sb, mnt->redo,
                                            mnt->redo_snapshot, mnt->redo_scratch);
        if (!rc)
            rntfs_redo_snapshot_account_locked(mnt);
    } else {
        rc = rntfs_redo_checkpoint_cached(mnt->redo_sb, mnt->redo,
                                         mnt->redo_cache, mnt->redo_scratch, mnt->redo_coalesce);
    }
    if (rc)
        rntfs_redo_checkpoint_error_locked(mnt, rc);
    return rc;
}
static void rntfs_redo_worker(struct work_struct *work)
{
    struct rntfs_sb *mnt = container_of(to_delayed_work(work), struct rntfs_sb, redo_work);
    int rc;
    size_t pending;
    mutex_lock(&mnt->write_lock);
    if (mnt->redo_arena || mnt->redo_closing || mnt->write_failed || !rntfs_redo_pending(mnt->redo))
        goto unlock;
    if (!mnt->redo_overlap) {
        rntfs_redo_checkpoint_locked(mnt);
        goto unlock;
    }
    /* Capture separately allocated immutable prefix. Live records stay in
     * the overlay and ring; append cannot reuse any prefix slot until a
     * successfully flushed tail. The worker borrows no live Rust memory. */
    rc = rntfs_redo_capture_snapshot(mnt->redo, mnt->redo_cache,
                                     mnt->redo_snapshot, mnt->redo_snapshot_cache);
    if (rc) {
        rntfs_redo_checkpoint_error_locked(mnt, rc);
        goto unlock;
    }
    WRITE_ONCE(mnt->redo_checkpointing, true);
    WRITE_ONCE(mnt->redo_home_inflight, true);
    mutex_unlock(&mnt->write_lock);
#ifdef RNTFS_TEST_PACKED_BUFFERED
    if(mnt->redo_buffered && (mnt->redo_buffered_wide || mnt->redo_buffered_max)) {
        pr_info("RNTFS_TEST_PACKED_BUFFERED_HOME_CAPTURE\n");
        msleep(1500);
    }
#endif
#ifdef RNTFS_TEST_SNAPSHOT_DELAY
    /* Dedicated correctness-only guest binary: hold an immutable prefix
     * outstanding long enough to deterministically fill the free slots.
     * This code and marker are absent from ordinary and timed builds. */
    pr_info("RNTFS_REDO_TEST_SNAPSHOT_DELAY\n");
    msleep(150);
#endif
    rc = rntfs_redo_snapshot_apply(mnt);
    WRITE_ONCE(mnt->redo_home_inflight, false);
    mutex_lock(&mnt->write_lock);
    /* A concurrent append may have failed ambiguously. Retain the log
     * even if home I/O finished; no false clean tail on a failed mount. */
    if (!rc && !mnt->write_failed) {
        rc = rntfs_redo_snapshot_retire(mnt->redo_sb, mnt->redo, mnt->redo_snapshot,
                                        mnt->redo_scratch);
        if (!rc) {
            mnt->redo_overlap_prefixes++;
            mnt->redo_overlap_suffix += rntfs_redo_pending(mnt->redo);
            rntfs_redo_snapshot_account_locked(mnt);
        }
    } else if (!rc) {
        rc = -EIO;
    }
    if (rc)
        rntfs_redo_checkpoint_error_locked(mnt, rc);
    WRITE_ONCE(mnt->redo_checkpointing, false);
    WRITE_ONCE(mnt->redo_progress_epoch, mnt->redo_progress_epoch + 1);
    wake_up_all(&mnt->redo_wait);
    /* New suffix can have 1..3 records even after a busy worker drained
     * its prefix: explicitly rearm a finite timer, never lose that suffix. */
    pending = rntfs_redo_pending(mnt->redo);
    if (!mnt->redo_closing && !mnt->write_failed && pending) {
        int trigger=rntfs_redo_should_checkpoint(mnt->redo,mnt->redo_packed_highwater);
        if(trigger<0)rntfs_redo_checkpoint_error_locked(mnt,trigger);
        else mod_delayed_work(mnt->redo_wq,&mnt->redo_work,(trigger&&!mnt->redo_packed_fuse)?0:msecs_to_jiffies(rntfs_fuse_delay_ms(mnt)));
    }
unlock:
    mutex_unlock(&mnt->write_lock);
}
static void rntfs_redo_schedule_locked(struct rntfs_sb *mnt)
{
    size_t pending = rntfs_redo_pending(mnt->redo);
    int trigger;
    /* Single active immutable arena is drained only for next WB or
     * clean handoff, never by a concurrent background HOME worker. */
    if (mnt->redo_arena || mnt->redo_closing || mnt->write_failed || !pending || mnt->redo_checkpointing)
        return;
    /* Packed directory/payload occupancy, not the old fixed record count.
     * Low-traffic timer starts on first pending commit, not reset per write. */
    trigger=rntfs_redo_should_checkpoint(mnt->redo,mnt->redo_packed_highwater);
    if(trigger<0){rntfs_redo_checkpoint_error_locked(mnt,trigger);return;}
    if (trigger && !mnt->redo_packed_fuse)
        mod_delayed_work(mnt->redo_wq, &mnt->redo_work, 0);
    else if (pending == 1 || mnt->redo_epoch)
        /* An epoch may first make two records visible at once. queue (not
         * mod) keeps an existing low-traffic deadline unchanged. */
        queue_delayed_work(mnt->redo_wq, &mnt->redo_work,
                           msecs_to_jiffies(rntfs_fuse_delay_ms(mnt)));
}
static ssize_t rntfs_write_iter_internal(struct kiocb *iocb, struct iov_iter *from,
                                         bool combined, bool *attempted,
                                         const u8 *captured)
{
	struct file *file = iocb->ki_filp;
	struct inode *inode = file_inode(file);
	struct super_block *sb = inode->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	struct rntfs_file_data *data = inode->i_private;
	struct address_space *mapping = inode->i_mapping;
	size_t count = iov_iter_count(from), done = 0;
	/* Rust planning takes an ordinary initialized mutable slice. */
	u64 plan[RNTFS_BATCH / RNTFS_SCRATCH] = {};
	u8 *input = NULL, *scratch = NULL, *bitmap = NULL, *new_blocks = NULL, *old_blocks = NULL;
	loff_t pos = iocb->ki_pos;
	u64 end, aligned_pos, aligned_end;
	size_t plan_len;
	pgoff_t first, last;
	ssize_t rc;
	bool consumed = false;
	bool resident;
    bool borrowed_new = false, borrowed_scratch = false, direct_input = false;
    int fuse = 0;

	if (attempted)
		*attempted = false;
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
	/* Copy before locking the cache: source may be a mmap of this file.
     * Only the private group wrapper may supply already-captured kernel
     * bytes. That wrapper owns the allocation and original iterator. */
    if (captured) {
        input = (u8 *)captured;
    } else {
	    input = kvmalloc(count, GFP_NOFS);
	    if (!input)
		    return -ENOMEM;
	    if (!copy_from_iter_full(input, count, from)) {
		    rc = -EFAULT;
		    goto free;
	    }
	    consumed = true;
    }
	inode_lock(inode);
	mutex_lock(&mnt->write_lock);
	if (mnt->write_failed || bdev_read_only(sb->s_bdev) || sb_rdonly(sb)) {
		rc = -EIO;
		goto unlock;
	}
	/* A concurrent resident conversion may precede this writer. Observe
	 * the current mapping only after both locks. */
	resident = mnt->journal && data->resident;
    if (mnt->redo && (data->resident || (iocb->ki_flags & IOCB_APPEND))) {
        rc = -EOPNOTSUPP;
        goto unlock;
    }
    if (mnt->redo_async && mnt->redo_closing) {
        rc = -EIO;
        goto unlock;
    }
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
    /* A truncate or conversion may have happened while callers joined.
     * Their original independent calls can still use the supported
     * per-request path, but never combine a growth or resident write. */
    if (combined && ((!mnt->journal && !mnt->redo_async) || resident ||
                     end > i_size_read(inode))) {
        rc = -EOPNOTSUPP;
        goto unlock;
    }
	/* Only the bounded resident / already allocated cluster may extend. */
	if (end > rlimit(RLIMIT_FSIZE)) {
		rc = -EFBIG;
		goto unlock;
	}
	if ((u64)pos > i_size_read(inode) ||
	    count > i_size_read(inode) - (u64)pos) {
        if (mnt->redo) { rc = -EOPNOTSUPP; goto unlock; }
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
		scratch = kvmalloc(rntfs_metadata_workspace_size(2), GFP_NOFS);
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
			/* Packed FFI uses initialized Rust &mut [u8] work buffers.
			 * Do not depend on host init-on-alloc defaults. */
			scratch = mnt->redo_packed ? kzalloc(RNTFS_SCRATCH, GFP_NOFS) :
							     kmalloc(RNTFS_SCRATCH, GFP_NOFS);
			bitmap = mnt->redo_packed ? kzalloc(RNTFS_SCRATCH, GFP_NOFS) :
							    kmalloc(RNTFS_SCRATCH, GFP_NOFS);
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
        /* Full ring during an outstanding immutable snapshot: wait
         * without the mount lock or invalidate_lock, before any RMW.
         * inode_lock stays held; mapping is fixed in redo mode and the
         * worker owns no inode/file pointer. Only C scalars are read by
         * wait_event, never unlocked Rust state. */
        if (mnt->redo_overlap) {
            while (mnt->redo_checkpointing) {
                u64 observed = mnt->redo_progress_epoch;
                rc=rntfs_packed_admit_locked(mnt,1,plan_len/RNTFS_SCRATCH);
                if(rc<0)goto unlock;
                if(rc)break;
                mnt->redo_overlap_waits++;
#ifdef RNTFS_TEST_SNAPSHOT_DELAY
                pr_info("RNTFS_REDO_TEST_RING_WAIT\n");
#endif
                mutex_unlock(&mnt->write_lock);
                wait_event(mnt->redo_wait, READ_ONCE(mnt->redo_progress_epoch) != observed ||
                           READ_ONCE(mnt->write_failed) || READ_ONCE(mnt->redo_closing));
                mutex_lock(&mnt->write_lock);
                if (mnt->write_failed || mnt->redo_closing || bdev_read_only(sb->s_bdev) || sb_rdonly(sb)) {
                    rc = -EIO;
                    goto unlock;
                }
                rc = rntfs_plan_overwrite(mnt->parser, data->parser, inode->i_ino,
                                          pos, count, plan, plan_len / RNTFS_SCRATCH);
                if (rc)
                    goto unlock;
            }
        }
		if (mnt->journal || mnt->redo) {
			size_t i;
            if (!scratch) {
                if (mnt->redo_borrow) {
                    scratch = mnt->redo_scratch;
                    borrowed_scratch = true;
                } else {
                    scratch = mnt->redo_packed ? kzalloc(RNTFS_SCRATCH, GFP_NOFS) :
                                                 kmalloc(RNTFS_SCRATCH, GFP_NOFS);
                }
            }
            /* Exact aligned, fully overwritten plan has already been
             * copied from userspace (or captured by the synchronous
             * group caller). Borrow that immutable kernel allocation
             * until append returns; append_cached owns a separate live
             * postimage copy before ACK. Partial edge RMW keeps its
             * separate initialized work area under the same writer lock.
             * No borrowing before the unlocked full-ring wait above. */
            if (mnt->redo_borrow) {
                direct_input = (u64)pos == aligned_pos && count == plan_len;
                new_blocks = direct_input ? input : mnt->redo_borrow_work;
                borrowed_new = true;
            } else {
                new_blocks = kvmalloc(plan_len, GFP_NOFS);
            }
            if (mnt->journal)
                old_blocks = kvmalloc(plan_len, GFP_NOFS);
			if (!scratch || !new_blocks || (mnt->journal && !old_blocks)) {
				rc = -ENOMEM;
				goto unlock;
			}
			/* Mount writer mutex keeps old allocated data stable. */
            if (!direct_input) {
			for (i = 0; i < plan_len / RNTFS_SCRATCH; i++) {
                /* Fully overwritten blocks need no preliminary RMW read;
                 * Undo captures old transaction data separately; redo
                 * persists complete new postimages instead. */
                u64 logical = aligned_pos + i * RNTFS_SCRATCH;
                if (logical >= (u64)pos && logical + RNTFS_SCRATCH <= end)
                    continue;
                if (mnt->redo_async) {
                    /* Only partial edge destinations cross the output
                     * slice FFI here. Full blocks are copied from input. */
                    if (mnt->redo_packed)
                        memset(new_blocks + i * RNTFS_SCRATCH, 0, RNTFS_SCRATCH);
                    rc = rntfs_redo_read_visible(sb, mnt->redo, mnt->redo_cache,
                                                 plan[i], new_blocks + i * RNTFS_SCRATCH,
                                                 RNTFS_SCRATCH);
                } else
                    rc = rntfs_read_disk(sb, plan[i], new_blocks + i * RNTFS_SCRATCH,
                                         RNTFS_SCRATCH);
                if (rc == -EUCLEAN && mnt->redo_async) {
                    rntfs_latch_write_failed_locked(mnt);
                    mapping_set_error(mapping, rc);
                }
				if (rc)
					goto unlock;
			}
			memcpy(new_blocks + (pos - aligned_pos), input, count);
            }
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
    if (mnt->redo_async) {
        rc=rntfs_packed_admit_locked(mnt,1,plan_len/RNTFS_SCRATCH);
        if(rc<0)goto cache_unlock;
        if(!rc){
            /* Prepared exact postimages remain valid under serializer. */
            rc=rntfs_redo_checkpoint_locked(mnt);if(rc)goto cache_unlock;
            rc=rntfs_packed_admit_locked(mnt,1,plan_len/RNTFS_SCRATCH);
            if(rc!=1){if(!rc){rc=-EUCLEAN;rntfs_redo_checkpoint_error_locked(mnt,rc);}goto cache_unlock;}
        }
        rc=0;
    }
	if (mnt->journal || mnt->redo) {
        if (attempted)
            *attempted = true;
        if (mnt->redo_async) {
            fuse=rntfs_fuse_ready_locked(mnt);
            rc = fuse<0 ? fuse : rntfs_redo_append_cached(sb, mnt->parser, data->parser, mnt->redo,
                                          inode->i_ino, inode->i_generation, pos, count, plan,
                                          plan_len / RNTFS_SCRATCH, new_blocks, scratch, mnt->redo_cache,
                                          mnt->redo_batch_payload, mnt->redo_marker_fua,RNTFS_FUSION_ARGS(mnt,fuse));
        } else if (mnt->redo)
            rc = rntfs_redo_transact(sb, mnt->parser, data->parser, mnt->redo,
                                     inode->i_ino, inode->i_generation, pos, count, plan,
                                     plan_len / RNTFS_SCRATCH, new_blocks, scratch);
		else if (resident)
			rc = rntfs_resident_commit(sb, mnt->parser, mnt->journal,
						    inode->i_ino, inode->i_generation, pos, count,
						    new_blocks, plan, scratch);
		else
			rc = rntfs_journal_transact(sb, mnt->parser, data->parser, mnt->journal,
						   inode->i_ino, inode->i_generation, pos, count, plan,
						   plan_len / RNTFS_SCRATCH, new_blocks, old_blocks, scratch,
							   mnt->batch_data, mnt->batch_old_data);
		if (rc) {
            rntfs_latch_write_failed_locked(mnt);
			mapping_set_error(mapping, rc);
		} else {
            if (mnt->redo_async) {
                if (fuse>0)
                    rntfs_fuse_account_locked(mnt);
                if (mnt->redo_borrow) {
                    if (direct_input)
                        mnt->redo_borrow_full++;
                    else
                        mnt->redo_borrow_partial++;
                    if (borrowed_scratch)
                        mnt->redo_borrow_scratch++;
                }
                if (mnt->redo_checkpointing) {
                    mnt->redo_overlap_appends++;
                    if (READ_ONCE(mnt->redo_home_inflight)) {
                        if (!mnt->redo_overlap_home_acks)
                            pr_info("RNTFS_REDO_OVERLAP_FIRST_ACK pending=%zu\n", rntfs_redo_pending(mnt->redo));
                        mnt->redo_overlap_home_acks++;
                    }
                }
                rntfs_redo_schedule_locked(mnt);
            }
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
    if (!borrowed_scratch)
	    kvfree(scratch);
	kfree(bitmap);
    if (!captured)
	    kvfree(input);
    if (!borrowed_new)
	    kvfree(new_blocks);
	kvfree(old_blocks);
	return rc;
}

/*
 * One bounded two-caller group per mount. Only existing synchronous,
 * adjacent, already allocated logical file data is eligible. No queue
 * lock is held while taking the original inode/transaction locks or
 * while waiting for I/O. Both original calls remain on their stacks
 * until completion; the leader never references a completed follower.
 */
struct rntfs_group_req {
    struct completion joined, finished;
    struct file *file;
    struct signal_struct *signal;
    const struct cred *cred;
    pid_t tgid;
    const u8 *input;
    u64 pos;
    size_t count;
    int flags;
    u16 ioprio;
    struct rntfs_group_req *peer;
    ssize_t result;
    bool unmerged;
};

/* Exact logical request and rounded physical span. No overflow or rounded
 * overflow is permitted, and no member exceeds the existing 128KiB plan. */
static bool rntfs_epoch_bounds(u64 pos, size_t count, u64 *start, u64 *end, u64 *rounded)
{
    u64 padded;
    if (!count || count > RNTFS_BATCH || check_add_overflow(pos, (u64)count, end) ||
        check_add_overflow(*end, (u64)RNTFS_SCRATCH - 1, &padded))
        return false;
    *start = pos & ~((u64)RNTFS_SCRATCH - 1);
    *rounded = padded & ~((u64)RNTFS_SCRATCH - 1);
    return *rounded > *start && *rounded - *start <= RNTFS_BATCH;
}

static bool rntfs_group_eligible(struct kiocb *iocb, size_t count)
{
    struct inode *inode = file_inode(iocb->ki_filp);
    struct super_block *sb = inode->i_sb;
    struct rntfs_sb *mnt = sb->s_fs_info;
    u64 start, end, rounded;
    const int allowed = IOCB_DSYNC | IOCB_SYNC | IOCB_WRITE;

    return mnt->group_commit && (mnt->journal || mnt->redo_async) &&
        mnt->experimental_overwrite &&
        !sb_rdonly(sb) && inode->i_ino != mnt->journal_number &&
        is_sync_kiocb(iocb) && !(iocb->ki_flags & ~allowed) &&
        (iocb->ki_flags & (IOCB_DSYNC | IOCB_SYNC)) &&
        !iocb->private && !iocb->ki_write_stream &&
        count && count <= (mnt->redo_epoch_queue ? RNTFS_BATCH : RNTFS_BATCH / 2) &&
        iocb->ki_pos >= 0 &&
        (mnt->redo_epoch_queue_partial || (IS_ALIGNED(iocb->ki_pos, RNTFS_SCRATCH) &&
                                         IS_ALIGNED(count, RNTFS_SCRATCH))) &&
        rntfs_epoch_bounds(iocb->ki_pos, count, &start, &end, &rounded) &&
        end <= i_size_read(inode) && end <= rlimit(RLIMIT_FSIZE);
}

static bool rntfs_group_compatible(const struct rntfs_group_req *a,
                                 const struct rntfs_group_req *b)
{
    struct inode *inode = file_inode(a->file);
    struct rntfs_sb *mnt = inode->i_sb->s_fs_info;
    u64 ae, be, as, bs, ar, br;
    size_t total;
    if (a->signal != b->signal || a->cred != b->cred || a->flags != b->flags ||
        a->ioprio != b->ioprio || check_add_overflow(a->count, b->count, &total) ||
        (total > RNTFS_BATCH && !mnt->redo_epoch_queue) || check_add_overflow(a->pos, (u64)a->count, &ae) ||
        check_add_overflow(b->pos, (u64)b->count, &be))
        return false;
    if (mnt->redo_epoch) {
        struct inode *other = file_inode(b->file);
        /* A1 same-inode path remains the default. A2 explicitly permits
         * two distinct live regular inodes on this very same mount.
         * Same caller context; partial opt-in compares rounded ranges,
         * because even disjoint byte patches may share a postimage block.
         * Equal logical offsets across different files are not overlap. */
        return other->i_sb == inode->i_sb &&
            S_ISREG(inode->i_mode) && S_ISREG(other->i_mode) &&
            (other == inode || mnt->redo_epoch_multiowner) &&
            a->tgid == b->tgid && a->file->f_cred == b->file->f_cred &&
            (mnt->redo_epoch_queue_partial ||
             (IS_ALIGNED(a->pos, RNTFS_SCRATCH) && IS_ALIGNED(b->pos, RNTFS_SCRATCH) &&
              IS_ALIGNED(a->count, RNTFS_SCRATCH) && IS_ALIGNED(b->count, RNTFS_SCRATCH))) &&
            rntfs_epoch_bounds(a->pos, a->count, &as, &ae, &ar) &&
            rntfs_epoch_bounds(b->pos, b->count, &bs, &be, &br) &&
            (other != inode || ar <= bs || br <= as);
    }
    return a->file == b->file && (ae == b->pos || be == a->pos);
}

/* No user pointer crosses this internal iterator. A caller has already
 * copied its own request in its own original context. The same original
 * implementation performs every range, mapping and journal check. */
static ssize_t rntfs_write_copied(struct kiocb *iocb, const u8 *bytes,
                                   size_t count, bool combined, bool *attempted)
{
    struct kvec vec = { .iov_base = (void *)bytes, .iov_len = count };
    struct iov_iter iter;
    iov_iter_kvec(&iter, ITER_SOURCE, &vec, 1, count);
    return rntfs_write_iter_internal(iocb, &iter, combined, attempted, bytes);
}

/* A2: two original calls retain both live file/inode references and
 * captured inputs. Standard VFS two-nondirectory lock helper orders
 * distinct inode locks before the mount serializer; use the standard
 * two-invalidate-lock helper too. No group_lock held here. No arbitrary
 * N nested inode lock subclasses. The snapshot worker has no file/inode
 * refs and needs only the mount serializer, so a full-ring waiter may
 * safely keep the inode locks while dropping the mount mutex before
 * invalidate locks/RMW. Both fixed DATA plans must be proven completely,
 * no shared physical targets even across owners. Never split retry
 * after any group persistence attempt or failed committed drain. */
static ssize_t rntfs_epoch_pair_apply(struct kiocb *iocb, struct rntfs_group_req *a,
                                      struct rntfs_group_req *b, bool *unmerged)
{
    struct inode *ia = file_inode(a->file), *ib = file_inode(b->file);
    struct super_block *sb = ia->i_sb;
    struct rntfs_sb *mnt = sb->s_fs_info;
    struct rntfs_file_data *da = ia->i_private, *db = ib->i_private;
    struct address_space *ma = ia->i_mapping, *mb = ib->i_mapping;
    bool separate = ia != ib;
    /* Both exact plan outputs are initialized before the Rust slice FFI. */
    u64 plan_a[RNTFS_BATCH / RNTFS_SCRATCH] = {}, plan_b[RNTFS_BATCH / RNTFS_SCRATCH] = {};
    u64 end_a, end_b;
    size_t na, nb, i, j;
    u8 *scratch = NULL, *bitmap = NULL;
    int rc = -EINVAL, fuse;
    *unmerged = true;
    if (!mnt->redo_epoch || !mnt->redo_async || !rntfs_group_compatible(a,b) ||
        file_inode(iocb->ki_filp) != ia || ib->i_sb != sb ||
        (separate && !mnt->redo_epoch_multiowner) || !a->input || !b->input ||
        !a->count || !b->count || check_add_overflow(a->pos,(u64)a->count,&end_a) ||
        check_add_overflow(b->pos,(u64)b->count,&end_b))
        return -EINVAL;
    na=a->count/RNTFS_SCRATCH;nb=b->count/RNTFS_SCRATCH;
    if (!na || na>ARRAY_SIZE(plan_a) || !nb || nb>ARRAY_SIZE(plan_b))return -EINVAL;
    if (separate && (ia->i_ino==ib->i_ino || da==db || ma==mb))return -EUCLEAN;
    if (separate)
        lock_two_nondirectories(ia,ib);
    else
        inode_lock(ia);
    mutex_lock(&mnt->write_lock);
recheck:
    if (mnt->write_failed || mnt->redo_closing || sb_rdonly(sb) || bdev_read_only(sb->s_bdev)) {
        rc=-EIO;goto unlock;
    }
    if (!da || !db || !da->parser || !db->parser || da->resident || db->resident ||
        ia->i_ino==mnt->journal_number || ib->i_ino==mnt->journal_number ||
        end_a>i_size_read(ia) || end_b>i_size_read(ib) ||
        end_a>rlimit(RLIMIT_FSIZE) || end_b>rlimit(RLIMIT_FSIZE)) {
        rc=-EOPNOTSUPP;goto unlock;
    }
    rc=rntfs_plan_overwrite(mnt->parser,da->parser,ia->i_ino,a->pos,a->count,plan_a,na);
    if (!rc)rc=rntfs_plan_overwrite(mnt->parser,db->parser,ib->i_ino,b->pos,b->count,plan_b,nb);
    if (rc)goto unlock;
    for (i=0;i<na;i++)for(j=0;j<nb;j++)if(plan_a[i]==plan_b[j]){rc=-EUCLEAN;goto unlock;}
    if (!da->write_verified || !db->write_verified) {
        /* One initialized scratch pair reused serially under both
         * inode locks and mount lock; not shared across workers. */
        if (!scratch) {
            scratch=kzalloc(RNTFS_SCRATCH,GFP_NOFS);
            bitmap=kzalloc(RNTFS_SCRATCH,GFP_NOFS);
        }
        if (!scratch || !bitmap){rc=-ENOMEM;goto unlock;}
        if (!da->write_verified) {
            rc=rntfs_verify_overwrite(sb,mnt->parser,da->parser,ia->i_ino,ia->i_generation,scratch,bitmap);
            if(rc)goto unlock;
            da->write_verified=true;
        }
        if (!db->write_verified) {
            rc=rntfs_verify_overwrite(sb,mnt->parser,db->parser,ib->i_ino,ib->i_generation,scratch,bitmap);
            if(rc)goto unlock;
            db->write_verified=true;
        }
    }
    rc=rntfs_packed_admit_locked(mnt,2,na+nb);
    if(rc<0){*unmerged=false;goto unlock;}
    if (mnt->redo_overlap && mnt->redo_checkpointing && !rc) {
        u64 observed=mnt->redo_progress_epoch;
        mnt->redo_overlap_waits++;
        mutex_unlock(&mnt->write_lock);
        wait_event(mnt->redo_wait,READ_ONCE(mnt->redo_progress_epoch)!=observed ||
                   READ_ONCE(mnt->write_failed) || READ_ONCE(mnt->redo_closing));
        mutex_lock(&mnt->write_lock);
        goto recheck;
    }
    if (separate)
        filemap_invalidate_lock_two(ma,mb);
    else
        filemap_invalidate_lock(ma);
    rc=filemap_write_and_wait_range(ma,a->pos,end_a-1);
    if(!rc)rc=invalidate_inode_pages2_range(ma,a->pos>>PAGE_SHIFT,(end_a-1)>>PAGE_SHIFT);
    if(!rc)rc=filemap_write_and_wait_range(mb,b->pos,end_b-1);
    if(!rc)rc=invalidate_inode_pages2_range(mb,b->pos>>PAGE_SHIFT,(end_b-1)>>PAGE_SHIFT);
    if(rc)goto cache_unlock;
    rc=rntfs_packed_admit_locked(mnt,2,na+nb);
    if(rc<0){*unmerged=false;goto cache_unlock;}
    if(!rc){rc=rntfs_redo_checkpoint_locked(mnt);if(rc){*unmerged=false;goto cache_unlock;}
        rc=rntfs_packed_admit_locked(mnt,2,na+nb);if(rc!=1){*unmerged=false;if(!rc){rc=-EUCLEAN;rntfs_redo_checkpoint_error_locked(mnt,rc);}goto cache_unlock;}}
    rc=0;
    *unmerged=false;
    atomic64_inc(&mnt->group_attempted);
    fuse=rntfs_fuse_ready_locked(mnt);
    rc=fuse<0 ? fuse : rntfs_redo_append_epoch_pair(sb,mnt->parser,mnt->redo,
            da->parser,ia->i_ino,ia->i_generation,a->pos,a->count,plan_a,na,a->input,
            db->parser,ib->i_ino,ib->i_generation,b->pos,b->count,plan_b,nb,b->input,
            mnt->redo_scratch,mnt->redo_cache,mnt->redo_batch_payload,mnt->redo_epoch_bundle_work,mnt->redo_log_bio_multi,RNTFS_FUSION_ARGS(mnt,fuse));
    if(rc){
        rntfs_latch_write_failed_locked(mnt);
        mapping_set_error(ma,rc);
        if(separate)mapping_set_error(mb,rc);
        pr_info("RNTFS_EPOCH_GROUP_FAILED members=2 err=%d\n",rc);
    }else{
        if(fuse>0)rntfs_fuse_account_locked(mnt);
        atomic64_inc(&mnt->group_committed);
        if(!mnt->redo_epoch_groups)pr_info("RNTFS_EPOCH_GROUP_COMMITTED members=2\n");
        mnt->redo_epoch_groups++;mnt->redo_epoch_members+=2;
        if (mnt->redo_epoch_bundle) {
            if (na + nb + 2 <= RNTFS_BATCH / RNTFS_SCRATCH)
                mnt->redo_epoch_bundles++;
            else
                mnt->redo_epoch_bundle_large++;
        }
        if(separate) {
            if(!mnt->redo_epoch_multiowner_groups)pr_info("RNTFS_EPOCH_MULTIOWNER_COMMITTED members=2\n");
            mnt->redo_epoch_multiowner_groups++;
        }
        if(mnt->redo_checkpointing){
            mnt->redo_overlap_appends++;
            if(READ_ONCE(mnt->redo_home_inflight))mnt->redo_overlap_home_acks++;
        }
        rntfs_redo_schedule_locked(mnt);
    }
cache_unlock:
    if(separate)
        filemap_invalidate_unlock_two(ma,mb);
    else
        filemap_invalidate_unlock(ma);
unlock:
    mutex_unlock(&mnt->write_lock);
    if(separate)
        unlock_two_nondirectories(ia,ib);
    else
        inode_unlock(ia);
    kfree(scratch);kfree(bitmap);
    return rc;
}

static ssize_t rntfs_group_apply(struct kiocb *iocb, struct rntfs_group_req *a,
                                  struct rntfs_group_req *b, bool *unmerged)
{
    struct inode *inode = file_inode(iocb->ki_filp);
    struct rntfs_sb *mnt = inode->i_sb->s_fs_info;
    struct rntfs_group_req *lo = a->pos < b->pos ? a : b;
    struct rntfs_group_req *hi = lo == a ? b : a;
    struct kiocb combined;
    size_t total;
    bool attempted = false;
    ssize_t rc;
    u8 *bytes;

    if(mnt->redo_epoch)return rntfs_epoch_pair_apply(iocb,a,b,unmerged);
    *unmerged = true;
    if (!rntfs_group_compatible(a, b) ||
        check_add_overflow(a->count, b->count, &total))
        return -EINVAL;
    bytes = kvmalloc(total, GFP_NOFS);
    if (!bytes)
        return -ENOMEM;
    memcpy(bytes, lo->input, lo->count);
    memcpy(bytes + lo->count, hi->input, hi->count);
    kiocb_clone(&combined, iocb, iocb->ki_filp);
    combined.ki_pos = lo->pos;
    rc = rntfs_write_copied(&combined, bytes, total, true, &attempted);
    kvfree(bytes);
    if (!attempted)
        return rc; /* both calls retry separately, no transaction attempted */
    *unmerged = false;
    atomic64_inc(&mnt->group_attempted);
    if (rc == total) {
        atomic64_inc(&mnt->group_committed);
        return 0;
    }
    if (rc < 0) {
        pr_info("RNTFS_GROUP_FAILED bytes=%zu err=%zd\n", total, rc);
        return rc; /* original journal failure latch; never retry */
    }
    /* The existing journal path is all-or-error. Never report success
     * for an unexpected partial combined result. */
    mutex_lock(&mnt->write_lock);
    rntfs_latch_write_failed_locked(mnt);
    mapping_set_error(inode->i_mapping, -EIO);
    mutex_unlock(&mnt->write_lock);
    return -EIO;
}

/* A3 strict N-caller queue. Original synchronous syscalls retain every
 * copied buffer, plan and file reference until result publication. Tickets
 * bound captured bytes before copying. The existing group_lock protects
 * FIFO ready/promotion only, never filesystem locks or storage I/O. */
struct rntfs_epoch_queue_req {
    struct rntfs_group_req base;
    struct list_head node;
    struct completion wake;
    bool promoted;
    u64 plan[RNTFS_BATCH / RNTFS_SCRATCH];
};

static void rntfs_epoch_ticket_put(struct rntfs_sb *mnt)
{
    WARN_ON_ONCE(atomic_dec_return(&mnt->epoch_active) < 0);
    up(&mnt->epoch_tickets);
}

static int rntfs_epoch_ticket_get(struct rntfs_sb *mnt)
{
    int held, max, prev;
    if (READ_ONCE(mnt->write_failed) || READ_ONCE(mnt->redo_closing))
        return -EIO;
    if (down_trylock(&mnt->epoch_tickets)) {
        atomic64_inc(&mnt->epoch_ticket_waits);
        if (down_interruptible(&mnt->epoch_tickets))
            return -EINTR;
    }
    held = atomic_inc_return(&mnt->epoch_active);
    WARN_ON_ONCE(held > RNTFS_EPOCH_TICKETS);
    max = atomic_read(&mnt->epoch_max_active);
    while (held > max) {
        prev = atomic_cmpxchg(&mnt->epoch_max_active, max, held);
        if (prev == max)
            break;
        max = prev;
    }
    if (READ_ONCE(mnt->write_failed) || READ_ONCE(mnt->redo_closing)) {
        rntfs_epoch_ticket_put(mnt);
        return -EIO;
    }
    return 0;
}

/* No arbitrary nested inode locks: preflight exactly one original owner
 * at a time under the original lock order. Both caller and leader have the
 * same live signal/credentials/file credentials/flags/ioprio, so current
 * RLIMIT and identity checks are the original shared context. Partial
 * postimages are materialized later, under the mount serializer after
 * all capacity waits, from the latest visible data. Redo forbids all mapping
 * mutation; the original live file ref pins inode and parser until ACK.
 * Invalidate exactly this mapping before releasing it. Async read_iter
 * bypasses cache, AOPS refuse read/readahead, mmap/splice unavailable. */
static int rntfs_epoch_queue_prepare(struct rntfs_epoch_queue_req *q,
        struct rntfs_epoch_member *item, u8 **scratch, u8 **bitmap)
{
    struct inode *inode = file_inode(q->base.file);
    struct super_block *sb = inode->i_sb;
    struct rntfs_sb *mnt = sb->s_fs_info;
    struct rntfs_file_data *data = inode->i_private;
    struct address_space *mapping = inode->i_mapping;
    u64 start, end, rounded;
    size_t slots;
    int rc = -EINVAL;
    if (!mnt->redo_epoch_queue || !mnt->redo_async || !mnt->redo_epoch ||
        !q->base.input ||
        (!mnt->redo_epoch_queue_partial &&
         (!IS_ALIGNED(q->base.pos, RNTFS_SCRATCH) || !IS_ALIGNED(q->base.count, RNTFS_SCRATCH))) ||
        !rntfs_epoch_bounds(q->base.pos, q->base.count, &start, &end, &rounded))
        return -EINVAL;
    slots = (rounded - start) / RNTFS_SCRATCH;
    if (!slots || slots > ARRAY_SIZE(q->plan))
        return -EINVAL;
    inode_lock(inode);
    mutex_lock(&mnt->write_lock);
    if (mnt->write_failed || mnt->redo_closing || sb_rdonly(sb) || bdev_read_only(sb->s_bdev)) {
        rc = -EIO;
        goto unlock;
    }
    if (!S_ISREG(inode->i_mode) || !data || !data->parser || data->resident || data->compression_unit ||
        inode->i_ino == mnt->journal_number || !inode->i_generation || inode->i_generation > U16_MAX ||
        end > i_size_read(inode) || end > rlimit(RLIMIT_FSIZE)) {
        rc = -EOPNOTSUPP;
        goto unlock;
    }
    rc = rntfs_plan_overwrite(mnt->parser, data->parser, inode->i_ino,
                              q->base.pos, q->base.count, q->plan, slots);
    if (rc)
        goto unlock;
    if (!data->write_verified) {
        if (!*scratch) *scratch = kzalloc(RNTFS_SCRATCH, GFP_NOFS);
        if (!*bitmap) *bitmap = kzalloc(RNTFS_SCRATCH, GFP_NOFS);
        if (!*scratch || !*bitmap) { rc = -ENOMEM; goto unlock; }
        rc = rntfs_verify_overwrite(sb, mnt->parser, data->parser, inode->i_ino,
                                    inode->i_generation, *scratch, *bitmap);
        if (rc)
            goto unlock;
        data->write_verified = true;
    }
    filemap_invalidate_lock(mapping);
    rc = filemap_write_and_wait_range(mapping, start, rounded - 1);
    if (!rc)
        rc = invalidate_inode_pages2_range(mapping, start >> PAGE_SHIFT, (rounded - 1) >> PAGE_SHIFT);
    filemap_invalidate_unlock(mapping);
    if (!rc)
        *item = (struct rntfs_epoch_member){
            .file_state = data->parser, .owner = inode->i_ino, .off = q->base.pos,
            .len = q->base.count, .plan = q->plan, .slots = slots,
            .input = q->base.input, .sequence = inode->i_generation,
        };
unlock:
    mutex_unlock(&mnt->write_lock);
    inode_unlock(inode);
    return rc;
}

static ssize_t rntfs_epoch_queue_apply(struct rntfs_sb *mnt,
        struct rntfs_epoch_queue_req **q, size_t n, bool *unmerged)
{
    struct super_block *sb;
    struct rntfs_epoch_member items[RNTFS_REDO_SLOTS] = {};
    size_t i, blocks = n, partial_members = 0, rmw_blocks = 0;
    bool multi = false;
    u8 *scratch = NULL, *bitmap = NULL;
    int rc = -EINVAL, fuse;
    *unmerged = true;
    if (n < 2 || n > ARRAY_SIZE(items) || !q[0])
        return -EINVAL;
    sb = file_inode(q[0]->base.file)->i_sb;
    if (sb->s_fs_info != mnt)
        return -EINVAL;
    for (i = 0; i < n; i++) {
        rc = rntfs_epoch_queue_prepare(q[i], &items[i], &scratch, &bitmap);
        if (rc) {
            /* Read/ownership errors are terminal for this selected group;
             * unsupported or resource-limited preflight may retry singly,
             * before any group persistence attempt. */
            if (rc == -EIO || rc == -EUCLEAN)
                *unmerged = false;
            if (rc == -EUCLEAN) {
                mutex_lock(&mnt->write_lock);
                rntfs_latch_write_failed_locked(mnt);
                mutex_unlock(&mnt->write_lock);
            }
            goto out;
        }
        if (check_add_overflow(blocks, items[i].slots, &blocks)) {
            rc = -EOVERFLOW;
            goto out;
        }
        if (items[i].owner != items[0].owner)
            multi = true;
    }
    if (multi && !mnt->redo_epoch_multiowner) { rc = -EINVAL; goto out; }
    mutex_lock(&mnt->write_lock);
recheck:
    if (mnt->write_failed || mnt->redo_closing || sb_rdonly(sb) || bdev_read_only(sb->s_bdev)) {
        *unmerged = false;
        rc = -EIO;
        goto unlock;
    }
    /* Original file refs keep these immutable parsers alive. No metadata
     * or size mutation is possible in redo. Recheck identities and range
     * under serializer; Rust independently replans EVERY member and
     * rejects all physical aliases before the first log payload write. */
    for (i = 0; i < n; i++) {
        struct inode *inode = file_inode(q[i]->base.file);
        struct rntfs_file_data *data = inode->i_private;
        u64 end;
        if (inode->i_sb != sb || !data || !data->write_verified || data->resident ||
            data->parser != items[i].file_state || inode->i_ino != items[i].owner ||
            inode->i_generation != items[i].sequence ||
            check_add_overflow(items[i].off, (u64)items[i].len, &end) ||
            end > i_size_read(inode)) {
            *unmerged = false;
            rc = -EUCLEAN;
            rntfs_latch_write_failed_locked(mnt);
            goto unlock;
        }
        /* Shared RLIMIT may legitimately change while waiting. This is
         * not mapping corruption; original calls may recheck singly. */
        if (end > rlimit(RLIMIT_FSIZE)) { rc = -EFBIG; goto unlock; }
    }
    /* Need all n free slots. No inode/invalidate locks while waiting for
     * immutable snapshot home phase to retire a complete prefix. */
    rc=rntfs_packed_admit_locked(mnt,n,blocks-n);
    if(rc<0){*unmerged=false;goto unlock;}
    if (mnt->redo_overlap && mnt->redo_checkpointing && !rc) {
        u64 observed = mnt->redo_progress_epoch;
        mnt->redo_overlap_waits++;
        mutex_unlock(&mnt->write_lock);
        wait_event(mnt->redo_wait, READ_ONCE(mnt->redo_progress_epoch) != observed ||
                   READ_ONCE(mnt->write_failed) || READ_ONCE(mnt->redo_closing));
        mutex_lock(&mnt->write_lock);
        goto recheck;
    }
    if(!rc){rc=rntfs_redo_checkpoint_locked(mnt);if(rc){*unmerged=false;goto unlock;}
        rc=rntfs_packed_admit_locked(mnt,n,blocks-n);if(rc!=1){*unmerged=false;if(!rc){rc=-EUCLEAN;rntfs_redo_checkpoint_error_locked(mnt,rc);}goto unlock;}}
    rc=0;
    *unmerged = false; /* Never split/retry after entering durable protocol. */
    /* Late RMW: no wait can occur between these reads and append. Each
     * member's rounded span is disjoint from all others, and old bytes
     * come from the newest committed overlay (not possibly stale home).
     * Every workspace slice is mount-owned and distinct from live cache,
     * immutable snapshot and bundle. Fully overwritten blocks need no read. */
    if (mnt->redo_epoch_queue_partial) {
        if (WARN_ON_ONCE(!mnt->redo_epoch_rmw_work)) { rc = -EIO; goto failed; }
        for (i = 0; i < n; i++) {
            struct rntfs_epoch_member *m = &items[i];
            u64 start, end, rounded;
            u8 *dst = mnt->redo_epoch_rmw_work + i * RNTFS_BATCH;
            size_t j;
            if (!rntfs_epoch_bounds(m->off, m->len, &start, &end, &rounded) ||
                rounded - start != m->slots * RNTFS_SCRATCH) {
                rc = -EUCLEAN;
                goto failed;
            }
            if (start == m->off && end == rounded)
                continue;
            partial_members++;
            for (j = 0; j < m->slots; j++) {
                u64 logical = start + j * RNTFS_SCRATCH;
                if (logical >= m->off && logical + RNTFS_SCRATCH <= end)
                    continue;
                rc = rntfs_redo_read_visible(sb, mnt->redo, mnt->redo_cache,
                                              m->plan[j], dst + j * RNTFS_SCRATCH,
                                              RNTFS_SCRATCH);
                if (rc)
                    goto failed;
                rmw_blocks++;
            }
            memcpy(dst + (m->off - start), m->input, m->len);
            m->input = dst;
        }
    }
    fuse=rntfs_fuse_ready_locked(mnt);
    rc = fuse<0 ? fuse : rntfs_redo_append_epoch_vector(sb, mnt->parser, mnt->redo, items, n,
            sizeof(items[0]), mnt->redo_scratch, mnt->redo_cache,
            mnt->redo_batch_payload, mnt->redo_epoch_bundle_work, mnt->redo_log_bio_multi, mnt->redo_epoch_queue_partial, RNTFS_FUSION_ARGS(mnt,fuse));
failed:
    if (rc) {
        rntfs_latch_write_failed_locked(mnt);
        for (i = 0; i < n; i++)
            mapping_set_error(file_inode(q[i]->base.file)->i_mapping, rc);
        pr_info("RNTFS_EPOCH_QUEUE_FAILED members=%zu err=%d\n", n, rc);
    } else {
        if(fuse>0)rntfs_fuse_account_locked(mnt);
        if (!mnt->epoch_queue_hist[n])
            pr_info("RNTFS_EPOCH_QUEUE_COMMITTED members=%zu\n", n);
        mnt->epoch_queue_hist[n]++;
        mnt->epoch_queue_partial_members += partial_members;
        mnt->epoch_queue_rmw_blocks += rmw_blocks;
        mnt->redo_epoch_groups++;
        mnt->redo_epoch_members += n;
        if (multi)
            mnt->redo_epoch_multiowner_groups++;
        if (mnt->redo_epoch_bundle) {
            if (blocks <= RNTFS_BATCH / RNTFS_SCRATCH)
                mnt->redo_epoch_bundles++;
            else
                mnt->redo_epoch_bundle_large++;
        }
        if (mnt->redo_checkpointing) {
            mnt->redo_overlap_appends++;
            if (READ_ONCE(mnt->redo_home_inflight)) mnt->redo_overlap_home_acks++;
        }
        rntfs_redo_schedule_locked(mnt);
    }
unlock:
    mutex_unlock(&mnt->write_lock);
out:
    kfree(scratch);kfree(bitmap);
    return rc;
}

static void rntfs_epoch_queue_drop_locked(struct rntfs_sb *mnt,
                                           struct rntfs_epoch_queue_req *q)
{
    lockdep_assert_held(&mnt->group_lock);
    list_del_init(&q->node);
    if (WARN_ON_ONCE(!mnt->epoch_ready_count))
        return;
    WRITE_ONCE(mnt->epoch_ready_count, mnt->epoch_ready_count - 1);
}

static void rntfs_epoch_queue_terminal_locked(struct rntfs_sb *mnt)
{
    lockdep_assert_held(&mnt->group_lock);
    while (!list_empty(&mnt->epoch_ready)) {
        struct rntfs_epoch_queue_req *q = list_first_entry(&mnt->epoch_ready,
                                             struct rntfs_epoch_queue_req, node);
        rntfs_epoch_queue_drop_locked(mnt, q);
        q->base.unmerged = false;
        q->base.result = -EIO;
        q->promoted = false;
        mnt->epoch_queue_terminal++;
        complete(&q->wake); /* no dereference after this point */
    }
}

static void rntfs_epoch_queue_lead(struct kiocb *iocb, struct rntfs_sb *mnt,
                                   struct rntfs_epoch_queue_req *self)
{
    struct rntfs_epoch_queue_req *chosen[RNTFS_REDO_SLOTS] = {};
    size_t n = 0, i;
    ssize_t rc;
    bool unmerged = true;
    unsigned long gather = 1; /* static queue retains one absolute guest jiffy */
    if (mnt->redo_epoch_queue_adaptive) {
        /* Scheduling only. An idle fresh singleton gets no deliberate
         * delay. A real captured/ready contender permits one brief window;
         * two credits remember recent contention for at most 100ms. No
         * hints bypass full original caller compatibility or ticket bounds. */
        mutex_lock(&mnt->group_lock);
        if (mnt->epoch_ready_count > 1 || atomic_read(&mnt->epoch_active) > 1) {
            mnt->epoch_adaptive_until = jiffies + msecs_to_jiffies(100);
            mnt->epoch_adaptive_credit = 2;
        } else if (mnt->epoch_adaptive_credit && time_before(jiffies, mnt->epoch_adaptive_until)) {
            mnt->epoch_adaptive_credit--;
            mnt->epoch_adaptive_hint++;
        } else {
            mnt->epoch_adaptive_credit = 0;
            gather = 0;
        }
        if (gather) mnt->epoch_adaptive_gathered++;
        else mnt->epoch_adaptive_direct++;
        mutex_unlock(&mnt->group_lock);
    }
#ifdef RNTFS_TEST_EPOCH_QUEUE_DELAY
    if (gather) gather = msecs_to_jiffies(50);
    pr_info_once("RNTFS_TEST_EPOCH_QUEUE_DELAY non-performance test\n");
#endif
    if (gather)
        wait_event_timeout(mnt->epoch_queue_wait,
            READ_ONCE(mnt->epoch_ready_count) >= RNTFS_REDO_SLOTS ||
            READ_ONCE(mnt->write_failed) || READ_ONCE(mnt->redo_closing), gather);
    mutex_lock(&mnt->group_lock);
    if (WARN_ON_ONCE(list_empty(&mnt->epoch_ready) ||
        list_first_entry(&mnt->epoch_ready, struct rntfs_epoch_queue_req, node) != self)) {
        rntfs_epoch_queue_terminal_locked(mnt);
        mnt->epoch_queue_busy = false;
        self->base.unmerged = false;
        self->base.result = -EIO;
        mutex_unlock(&mnt->group_lock);
        return;
    }
    while (n < ARRAY_SIZE(chosen) && !list_empty(&mnt->epoch_ready)) {
        struct rntfs_epoch_queue_req *q = list_first_entry(&mnt->epoch_ready,
                                             struct rntfs_epoch_queue_req, node);
        bool compatible = true;
        for (i = 0; i < n; i++)
            if (!rntfs_group_compatible(&chosen[i]->base, &q->base)) { compatible = false; break; }
        if (!compatible)
            break; /* FIFO compatible prefix, never skip an incompatible head */
        rntfs_epoch_queue_drop_locked(mnt, q);
        chosen[n++] = q;
    }
    mutex_unlock(&mnt->group_lock);
#ifdef RNTFS_TEST_EPOCH_QUEUE_DELAY
    if (n > 1) msleep(100); /* deterministic bounded ticket pressure, test build only */
#endif
    if (n == 1) {
        rc = rntfs_write_copied(iocb, self->base.input, self->base.count, false, NULL);
        unmerged = false;
    } else {
        rc = rntfs_epoch_queue_apply(mnt, chosen, n, &unmerged);
    }
    mutex_lock(&mnt->group_lock);
    if (n == 1 && rc == self->base.count)
        mnt->epoch_queue_hist[1]++;
    if (unmerged)
        mnt->epoch_queue_fallback++;
    for (i = 0; i < n; i++) {
        struct rntfs_epoch_queue_req *q = chosen[i];
        q->base.unmerged = unmerged;
        q->base.result = n == 1 || rc < 0 ? rc : (ssize_t)q->base.count;
        if (q != self)
            complete(&q->wake); /* original follower may immediately leave */
    }
    if (READ_ONCE(mnt->write_failed) || READ_ONCE(mnt->redo_closing))
        rntfs_epoch_queue_terminal_locked(mnt);
    if (list_empty(&mnt->epoch_ready)) {
        mnt->epoch_queue_busy = false;
    } else {
        struct rntfs_epoch_queue_req *next = list_first_entry(&mnt->epoch_ready,
                                             struct rntfs_epoch_queue_req, node);
        next->promoted = true;
        complete(&next->wake); /* next original syscall leads outside lock */
    }
    mutex_unlock(&mnt->group_lock);
}

static ssize_t rntfs_epoch_queue_write(struct kiocb *iocb, struct iov_iter *from,
                                      size_t count)
{
    struct rntfs_sb *mnt = file_inode(iocb->ki_filp)->i_sb->s_fs_info;
    struct rntfs_epoch_queue_req req = {
        .base = {.file = iocb->ki_filp, .signal = current->signal,
            .cred = current_cred(), .tgid = task_tgid_nr(current),
            .pos = iocb->ki_pos, .count = count, .flags = iocb->ki_flags,
            .ioprio = iocb->ki_ioprio, .unmerged = true},
    };
    bool initial_leader = false;
    u8 *input;
    ssize_t rc;
    if (!count || count > RNTFS_BATCH ||
        (!mnt->redo_epoch_queue_partial && !IS_ALIGNED(count, RNTFS_SCRATCH)))
        return -EINVAL;
    rc = rntfs_epoch_ticket_get(mnt);
    if (rc)
        return rc;
    input = kvmalloc(count, GFP_NOFS);
    if (!input) { rc = -ENOMEM; goto ticket; }
    if (!copy_from_iter_full(input, count, from)) { rc = -EFAULT; goto free; }
    req.base.input = input;
    INIT_LIST_HEAD(&req.node);
    init_completion(&req.wake);
    mutex_lock(&mnt->group_lock);
    if (READ_ONCE(mnt->write_failed) || READ_ONCE(mnt->redo_closing)) {
        mutex_unlock(&mnt->group_lock);
        rc = -EIO;
        goto revert;
    }
    list_add_tail(&req.node, &mnt->epoch_ready);
    WRITE_ONCE(mnt->epoch_ready_count, mnt->epoch_ready_count + 1);
    if (mnt->epoch_ready_count > mnt->epoch_max_ready)
        mnt->epoch_max_ready = mnt->epoch_ready_count;
    if (!mnt->epoch_queue_busy) {
        mnt->epoch_queue_busy = true;
        req.promoted = true;
        initial_leader = true;
    }
    mutex_unlock(&mnt->group_lock);
    wake_up_all(&mnt->epoch_queue_wait);
    /* Once ready, leaving early would invalidate this original stack,
     * file reference and input. Completion publishes result OR promotion. */
    if (!initial_leader)
        wait_for_completion(&req.wake);
    if (req.promoted)
        rntfs_epoch_queue_lead(iocb, mnt, &req);
    if (req.base.unmerged)
        rc = rntfs_write_copied(iocb, input, count, false, NULL);
    else {
        rc = req.base.result;
        if (rc > 0) iocb->ki_pos = req.base.pos + rc;
    }
revert:
    if (rc < (ssize_t)count)
        iov_iter_revert(from, count - (rc > 0 ? rc : 0));
free:
    kvfree(input);
ticket:
    rntfs_epoch_ticket_put(mnt);
    return rc;
}

/* Adaptive hint is scheduling only; the true join still uses the
 * entire live descriptor including exact file and credential identity.
 * No object references escape the owning synchronous call. */
static void rntfs_adaptive_refresh(struct rntfs_sb *mnt, const struct rntfs_group_req *req)
{
    struct inode *inode = file_inode(req->file);

    lockdep_assert_held(&mnt->group_lock);
    mnt->group_hint_ino = inode->i_ino;
    mnt->group_hint_generation = inode->i_generation;
    mnt->group_hint_tgid = req->tgid;
    mnt->group_hint_flags = req->flags;
    mnt->group_hint_ioprio = req->ioprio;
    mnt->group_hint_until = jiffies + msecs_to_jiffies(100);
    mnt->group_hint_credit = 2;
}

static bool rntfs_adaptive_try(struct rntfs_sb *mnt,
                               struct rntfs_group_req *req, bool *owns_probe)
{
    struct inode *inode = file_inode(req->file);
    bool group = false;

    *owns_probe = false;
    mutex_lock(&mnt->group_lock);
    if (mnt->group_pending && rntfs_group_compatible(mnt->group_pending, req)) {
        group = true;
    } else if (!mnt->group_busy && mnt->group_hint_credit &&
               time_before(jiffies, mnt->group_hint_until) &&
               mnt->group_hint_ino == inode->i_ino &&
               mnt->group_hint_generation == inode->i_generation &&
               mnt->group_hint_tgid == req->tgid &&
               mnt->group_hint_flags == req->flags &&
               mnt->group_hint_ioprio == req->ioprio) {
        mnt->group_hint_credit--;
        atomic64_inc(&mnt->group_adaptive_hint);
        group = true;
    }
    if (!group) {
        /* Cold callers do not copy extra bytes or wait. Detect genuinely
         * overlapping compatible calls while their live probe exists;
         * this transaction may already have started, so learn only for
         * the next burst, never try to retroactively join it. */
        if (!mnt->group_busy && mnt->group_probe &&
            rntfs_group_compatible(mnt->group_probe, req)) {
            rntfs_adaptive_refresh(mnt, req);
            atomic64_inc(&mnt->group_adaptive_learned);
        } else if (!mnt->group_busy && !mnt->group_probe) {
            mnt->group_probe = req;
            *owns_probe = true;
        }
        atomic64_inc(&mnt->group_adaptive_direct);
    }
    mutex_unlock(&mnt->group_lock);
    return group;
}

/* Ordinary buffered acceptance: prove the entire original logical range
 * before dirtying any cache page. No direct/append/metadata mutation and no
 * strict-path invalidation on this mount. Generic VFS owns dirty accounting
 * and throttles, while durable writeback units use the unchanged packed WAL. */
static ssize_t rntfs_buffered_write_iter(struct kiocb *iocb, struct iov_iter *from)
{
    struct file *file=iocb->ki_filp;
    struct inode *inode=file_inode(file);
    struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct rntfs_file_data *data=inode->i_private;
    size_t count=iov_iter_count(from), slots;
    u64 start,end,rounded,plan[RNTFS_BUFFERED_MEMBER_PAGES]={};
    u8 *bitmap=NULL;
    ssize_t rc=-EOPNOTSUPP;
    const int allowed=IOCB_WRITE|IOCB_DSYNC|IOCB_SYNC;
    if (!mnt->redo_buffered || !mnt->experimental_overwrite || sb_rdonly(sb) ||
        inode->i_ino==mnt->journal_number) return -EROFS;
    if (!count) return 0;
    if (!is_sync_kiocb(iocb) || (iocb->ki_flags & ~allowed) || iocb->private ||
        iocb->ki_write_stream || iocb->ki_pos<0) return -EOPNOTSUPP;
    if (!rntfs_epoch_bounds(iocb->ki_pos,count,&start,&end,&rounded) ||
        rounded>MAX_LFS_FILESIZE) return -EINVAL;
    slots=(rounded-start)/RNTFS_SCRATCH;
    if (!slots || slots>ARRAY_SIZE(plan)) return -EINVAL;
    inode_lock(inode);
    mutex_lock(&mnt->write_lock);
    if (mnt->write_failed || mnt->redo_closing || bdev_read_only(sb->s_bdev)) {
        rc=-EIO;goto unlock_mount;
    }
    if (!S_ISREG(inode->i_mode) || !data || !data->parser || data->resident || data->compression_unit ||
        !inode->i_generation || inode->i_generation>U16_MAX || end>i_size_read(inode)) goto unlock_mount;
    if (end>rlimit(RLIMIT_FSIZE)) {rc=-EFBIG;goto unlock_mount;}
    rc=rntfs_plan_overwrite(mnt->parser,data->parser,inode->i_ino,iocb->ki_pos,count,plan,slots);
    if (rc) goto unlock_mount;
    if (!data->write_verified) {
        bitmap=kzalloc(RNTFS_SCRATCH,GFP_NOFS);
        if (!bitmap) {rc=-ENOMEM;goto unlock_mount;}
        rc=rntfs_verify_overwrite(sb,mnt->parser,data->parser,inode->i_ino,inode->i_generation,
                                  mnt->redo_scratch,bitmap);
        if (rc) goto unlock_mount;
        data->write_verified=true;
    }
    mutex_unlock(&mnt->write_lock);
    kfree(bitmap);
    /* Never take a folio or wait for global dirty throttling while holding
     * mount write_lock. write_begin takes folio -> mount, and writeback
     * never takes inode_lock. All data mappings are immutable in this mode. */
    rc=generic_perform_write(iocb,from);
    if (rc>0) {
        atomic64_inc(&mnt->buffered_calls);
        atomic64_add(rc,&mnt->buffered_bytes);
    }
    inode_unlock(inode);
    /* For O_DSYNC/O_SYNC only, filesystem fsync must persist the actual
     * accepted byte range before a successful syscall return. Ordinary
     * return is volatile pagecache acceptance, not a journal ACK. */
    return rc>0?generic_write_sync(iocb,rc):rc;
unlock_mount:
    mutex_unlock(&mnt->write_lock);
    inode_unlock(inode);
    kfree(bitmap);
    return rc;
}

#include "guest_swap_kernel.h"
static ssize_t rntfs_write_iter(struct kiocb *iocb, struct iov_iter *from)
{
    return typed_buffered_write_iter(iocb,from);
    struct inode *inode = file_inode(iocb->ki_filp);
    struct rntfs_sb *mnt = inode->i_sb->s_fs_info;
    size_t count = iov_iter_count(from);
    struct rntfs_group_req req, *leader = NULL, *peer = NULL;
    bool leading = false, following = false, unmerged = true;
    bool owns_probe = false;
    ssize_t rc;
    u8 *input;

    if (mnt->redo_buffered)
        return rntfs_buffered_write_iter(iocb,from);
    if (!rntfs_group_eligible(iocb, count))
        return rntfs_write_iter_internal(iocb, from, false, NULL, NULL);
    if (mnt->redo_epoch_queue)
        return rntfs_epoch_queue_write(iocb, from, count);
    req = (struct rntfs_group_req) {
        .file = iocb->ki_filp, .signal = current->signal,
        .cred = current_cred(), .tgid = task_tgid_nr(current),
        .pos = iocb->ki_pos,
        .count = count, .flags = iocb->ki_flags, .ioprio = iocb->ki_ioprio,
        .unmerged = true,
    };
    if (mnt->group_adaptive && !rntfs_adaptive_try(mnt, &req, &owns_probe)) {
        rc = rntfs_write_iter_internal(iocb, from, false, NULL, NULL);
        if (owns_probe) {
            mutex_lock(&mnt->group_lock);
            WARN_ON(mnt->group_probe != &req);
            mnt->group_probe = NULL;
            mutex_unlock(&mnt->group_lock);
        }
        return rc;
    }
    input = kvmalloc(count, GFP_NOFS);
    if (!input)
        return rntfs_write_iter_internal(iocb, from, false, NULL, NULL);
    if (!copy_from_iter_full(input, count, from)) {
        kvfree(input);
        return -EFAULT;
    }
    req.input = input;
    init_completion(&req.joined);
    init_completion(&req.finished);

    mutex_lock(&mnt->group_lock);
    if (!mnt->group_busy) {
        mnt->group_busy = true;
        mnt->group_pending = &req;
        leading = true;
    } else if (mnt->group_pending &&
               rntfs_group_compatible(mnt->group_pending, &req)) {
        leader = mnt->group_pending;
        mnt->group_pending = NULL;
        leader->peer = &req;
        following = true;
        complete(&leader->joined);
    }
    mutex_unlock(&mnt->group_lock);

    if (leading) {
        /* One guest jiffy; never wait for an unbounded series of arrivals. */
        wait_for_completion_timeout(&req.joined, 1);
        mutex_lock(&mnt->group_lock);
        if (mnt->group_pending == &req)
            mnt->group_pending = NULL;
        peer = req.peer;
        mutex_unlock(&mnt->group_lock);
        if (peer) {
            atomic64_inc(&mnt->group_pairs);
            rc = rntfs_group_apply(iocb, &req, peer, &unmerged);
            if (unmerged)
                atomic64_inc(&mnt->group_unmerged);
            else {
                peer->result = rc < 0 ? rc : (ssize_t)peer->count;
                req.result = rc < 0 ? rc : (ssize_t)count;
            }
            peer->unmerged = unmerged;
        } else {
            atomic64_inc(&mnt->group_solo);
        }
        mutex_lock(&mnt->group_lock);
        if (mnt->group_adaptive && peer && !unmerged && req.result == count)
            rntfs_adaptive_refresh(mnt, &req);
        mnt->group_busy = false;
        mutex_unlock(&mnt->group_lock);
        if (peer)
            complete(&peer->finished); /* peer may leave immediately */
    } else if (following) {
        /* The synchronous writer that owns the group must finish normal
         * durable I/O. Leaving the wait early would invalidate our buffer. */
        wait_for_completion(&req.finished);
        unmerged = req.unmerged;
    }

    if (unmerged)
        rc = rntfs_write_copied(iocb, input, count, false, NULL);
    else {
        rc = req.result;
        if (rc > 0)
            iocb->ki_pos = req.pos + rc;
    }
    if (rc < (ssize_t)count)
        iov_iter_revert(from, count - (rc > 0 ? rc : 0));
    kvfree(input);
    return rc;
}

static int rntfs_fsync(struct file *file, loff_t start, loff_t end, int datasync)
{
	struct super_block *sb = file_inode(file)->i_sb;
	struct rntfs_sb *mnt = sb->s_fs_info;
	int rc = 0;
	if (!mnt->experimental_overwrite || sb_rdonly(sb))
		return 0;
    if (mnt->redo_buffered) {
        struct inode *inode=file_inode(file);
        /* Exclude concurrent user writes while capturing this dirty range.
         * WB must never acquire inode_lock; it serializes independent
         * folio snapshots with the durable redo cache. */
        inode_lock(inode);
        if (READ_ONCE(mnt->write_failed) || READ_ONCE(mnt->redo_closing))
            rc=-EIO;
        else
            rc=file_write_and_wait_range(file,start,end);
        mutex_lock(&mnt->write_lock);
        if (!rc && (mnt->write_failed || mnt->redo_closing)) rc=-EIO;
        mutex_unlock(&mnt->write_lock);
        inode_unlock(inode);
        return rc;
    }
	mutex_lock(&mnt->write_lock);
	if (mnt->write_failed)
		rc = -EIO;
    else if (!mnt->redo_async || !mnt->redo_commit_fence) {
		rc = blkdev_issue_flush(sb->s_bdev);
		if (rc)
            rntfs_latch_write_failed_locked(mnt);
	}
	mutex_unlock(&mnt->write_lock);
	return rc;
}

/* Explicit timestamp transactions update SI atime/mtime and ctime only;
 * filename/index duplicate timestamps are intentionally unchanged. Caller
 * holds i_rwsem and mount write_lock, no permission widening or ACL writes. */
static int rntfs_set_times_locked(struct inode *inode, const struct iattr *attr)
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
    else if(resize)rc=rntfs_resize_locked(inode,attr->ia_size,0,NULL,0);
    else rc=rntfs_set_times_locked(inode,attr);
    mutex_unlock(&mnt->write_lock);
    return rc;
}

/* Buffered-only pagecache. No raw home read can bypass pending committed
 * redo DATA. On PFN/size mismatch fail before exposing a partially filled
 * folio. All regular files can be read; only verified plain initialized,
 * fixed allocated files can acquire dirty pages. */
/* preserve is the successfully copied prefix of a previously cold full
 * page. In the short-copy case, never overwrite that prefix and never
 * expose/dirty the missing suffix until it has been reconstructed. */
static int rntfs_buffered_fill_locked(struct folio *folio,size_t preserve)
{
    struct inode *inode=folio->mapping->host;
    struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct rntfs_file_data *data=inode->i_private;
    loff_t pos=folio_pos(folio), size=i_size_read(inode);
    size_t n;
    int rc=0;
    void *addr;
    if (!mnt->redo_buffered || folio_size(folio)!=RNTFS_SCRATCH || pos<0 || size<0 || !data)
        return -EOPNOTSUPP;
    n=pos<size?min_t(loff_t,size-pos,RNTFS_SCRATCH):0;
    if(preserve>n || (preserve && n!=RNTFS_SCRATCH))return -EUCLEAN;
    /* A refill must never modify an in-flight borrowed source. The sole
     * ordinary writer already waits for WB, and normal reads of these
     * pages are uptodate. Refuse an inconsistent refill defensively. */
    if(borrow_folios&&folio_test_writeback(folio))return -EUCLEAN;
    mutex_lock(&mnt->write_lock);
    if (mnt->write_failed || mnt->redo_closing) {rc=-EIO;goto out;}
    memset(mnt->redo_scratch,0,RNTFS_SCRATCH);
    if (n) {
        atomic64_inc(&mnt->buffered_fill_reads);
        if (data->compression_unit) {
            mutex_lock(&data->compression_lock);
            rc=rntfs_read_compressed(sb,mnt->parser,data->parser,pos,mnt->redo_scratch,n,
                                     data->compression_scratch,data->compression_output,
                                     data->compression_unit,&data->compression_cached);
            mutex_unlock(&data->compression_lock);
        } else
            {
            if(inode->i_ino==mnt->profile->id[0] && typed_map(inode,mnt->typed_epoch)){rc=-EUCLEAN;goto out;}
            if(inode->i_ino==mnt->profile->id[0] && mnt->typed_pending && pos==0){pr_info("TYPED_REFAULT_ACTIVE epoch=%llu\n",mnt->typed_epoch);}
            if(inode->i_ino==mnt->profile->id[0]&&mnt->typed_pending&&mnt->typed_pending->fixed_pipe){
                const struct typed_work *w=mnt->typed_pending->w;
                u64 v=(u64)pos/RNTFS_SCRATCH;
                if(v>=w->pipe_first&&v-w->pipe_first<w->pipe_count)
                    pr_info("F_PIPE_REFAULT epoch=%llu vcn=%llu\n",mnt->typed_epoch,v);
            }
            rc=rntfs_cached_read(sb,mnt->parser,data->parser,data->resident,pos,mnt->redo_scratch,n);
            }
        if (rc!=n) {if(rc>=0)rc=-EIO;goto out;}
    }
    /* No sleeping while kmap_local is held. Pagecache slack is zero,
     * independent on-disk EOF slack is preserved at actual WB below. */
    addr=kmap_local_folio(folio,0);
    memcpy(addr+preserve,mnt->redo_scratch+preserve,n-preserve);
    memset(addr+n,0,RNTFS_SCRATCH-n);
    kunmap_local(addr);
    flush_dcache_folio(folio);
    folio_mark_uptodate(folio);
    rc=0;
out:
    if (rc==-EUCLEAN) {
        rntfs_latch_write_failed_locked(mnt);
        mapping_set_error(inode->i_mapping,rc);
    }
    mutex_unlock(&mnt->write_lock);
    return rc;
}
static int rntfs_buffered_read_folio(struct file *file, struct folio *folio)
{
    int rc=rntfs_buffered_fill_locked(folio,0);
    folio_unlock(folio);
    return rc;
}
static const char rntfs_buffered_full_marker;
static int rntfs_buffered_write_begin(const struct kiocb *iocb,struct address_space *mapping,
        loff_t pos,unsigned int len,struct folio **foliop,void **fsdata)
{
    struct inode *inode=mapping->host;
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct rntfs_file_data *data=inode->i_private;
    struct folio *folio;
    unsigned int nofs;
    int rc=0;
    if (!iocb || file_inode(iocb->ki_filp)!=inode || !mnt->redo_buffered ||
        !data || !READ_ONCE(data->write_verified) || pos<0 || !len ||
        len>RNTFS_SCRATCH || pos>i_size_read(inode) || len>i_size_read(inode)-pos ||
        len>RNTFS_SCRATCH-(pos&(RNTFS_SCRATCH-1)))return -EINVAL;
    if (READ_ONCE(mnt->write_failed) || READ_ONCE(mnt->redo_closing))return -EIO;
    nofs=memalloc_nofs_save();
    folio=filemap_grab_folio(mapping,pos>>PAGE_SHIFT);
    memalloc_nofs_restore(nofs);
    if (IS_ERR(folio))return PTR_ERR(folio);
    if (folio_size(folio)!=RNTFS_SCRATCH || folio->mapping!=mapping) {rc=-EUCLEAN;goto fail;}
    /* Both source modes wait for exact durable completion before
     * re-dirtying. With the opt-in borrowed source, no one may mutate
     * these bytes while WB is set. End-WB never takes a file folio lock.
     * The inode/write_lock admission was released before taking this
     * folio lock. A waiting writer cannot block the WB source reader. */
#ifdef RNTFS_TEST_PACKED_BUFFERED
    if(folio_test_writeback(folio))pr_info("RNTFS_TEST_PACKED_BUFFERED_WAIT\n");
#endif
    if(borrow_folios&&folio_test_writeback(folio))atomic64_inc(&mnt->borrowed_waits);
    folio_wait_writeback(folio);
    if (READ_ONCE(mnt->write_failed) || READ_ONCE(mnt->redo_closing)) {rc=-EIO;goto fail;}
    *fsdata=NULL;
    if (!folio_test_uptodate(folio)) {
        if (mnt->redo_buffered_full_page && len==RNTFS_SCRATCH && IS_ALIGNED(pos,RNTFS_SCRATCH)) {
            if (folio_test_dirty(folio)){rc=-EUCLEAN;goto fail;}
            /* Full overwrite of an uninitialized cache page needs no old
             * bytes IF copy actually succeeds. Still locked, not uptodate,
             * not dirty; generic readers and WB cannot expose this page. */
            *fsdata=(void *)&rntfs_buffered_full_marker;
        } else {rc=rntfs_buffered_fill_locked(folio,0);if(rc)goto fail;}
    }
    *foliop=folio;return 0;
fail:
    if(rc==-EUCLEAN) {
        mutex_lock(&mnt->write_lock);rntfs_latch_write_failed_locked(mnt);
        mapping_set_error(mapping,rc);mutex_unlock(&mnt->write_lock);
    }
    folio_unlock(folio);folio_put(folio);return rc;
}
static int rntfs_buffered_write_end(const struct kiocb *iocb,struct address_space *mapping,
        loff_t pos,unsigned int len,unsigned int copied,struct folio *folio,void *fsdata)
{
    struct rntfs_sb *mnt=mapping->host->i_sb->s_fs_info;
    int rc=copied;
    if (copied>len || (fsdata && fsdata!=(void *)&rntfs_buffered_full_marker)) {rc=-EUCLEAN;goto out;}
    if (fsdata==(void *)&rntfs_buffered_full_marker) {
        if (len!=RNTFS_SCRATCH || !IS_ALIGNED(pos,RNTFS_SCRATCH) || folio_test_uptodate(folio) || folio_test_dirty(folio)) {rc=-EUCLEAN;goto out;}
        if (copied==RNTFS_SCRATCH) {
            flush_dcache_folio(folio);
            folio_mark_uptodate(folio);
            atomic64_inc(&mnt->buffered_full_new);
        } else if (copied) {
            /* User copy can end in EFAULT. Restore exact old suffix from
             * the latest durable overlay, retain copied prefix, then make
             * this full page visible/dirty. If the read fails leave it
             * not uptodate and clean, return error, never expose garbage. */
            rc=rntfs_buffered_fill_locked(folio,copied);
            if (rc)goto out;
            atomic64_inc(&mnt->buffered_short_fix);
            rc=copied;
        }
    }
    /* Logical size never changes. VM owns ordinary dirty tag/counters. */
    if (copied){
        /* The folio lock binds its exact successful mutation to the timestamp.
         * The writer also holds inode_lock until generic_perform_write ends. */
        if(mnt->typed_ready){
            struct timespec64 now=rntfs_ntfs_timestamp(mnt->time_call.ticks);
            mnt->time_folio[folio_pos(folio)/RNTFS_SCRATCH]=mnt->time_call;
            inode_set_mtime_to_ts(mapping->host,now);inode_set_ctime_to_ts(mapping->host,now);
        }
        folio_mark_dirty(folio);
    }
out:
    if(rc==-EUCLEAN) {
        mutex_lock(&mnt->write_lock);rntfs_latch_write_failed_locked(mnt);
        mapping_set_error(mapping,rc);mutex_unlock(&mnt->write_lock);
    }
    folio_unlock(folio);folio_put(folio);return rc;
}
static void rntfs_buffered_release_batch(struct rntfs_buffered_batch *b)
{
    size_t i;
    for(i=0;i<b->count;i++) {
        if (WARN_ON_ONCE(!b->folios[i]))continue;
        folio_end_writeback(b->folios[i]);folio_put(b->folios[i]);b->folios[i]=NULL;
    }
    b->count=0;b->nr=0;b->tail_valid=false;b->time_batch=(struct rntfs_dirtystamp){};
}
static void rntfs_buffered_error_locked(struct rntfs_sb *mnt,struct address_space *mapping,int rc)
{
    lockdep_assert_held(&mnt->write_lock);
    rntfs_latch_write_failed_locked(mnt);
    mapping_set_error(mapping,rc);
    errseq_set(&mapping->host->i_sb->s_wb_err,rc);
    if (!mnt->buffered_errors)
        pr_err("rustntfs: buffered DATA writeback failed (%d); explicit recovery required\n",rc);
    mnt->buffered_errors++;
}
static int rntfs_arena_compare_target(const void *a,const void *b)
{
    u64 x=*(const u64 *)a,y=*(const u64 *)b;
    return (x>y)-(x<y);
}
static int rntfs_arena_preflight_wb(struct address_space *mapping,struct rntfs_buffered_batch *b)
{
    struct inode *inode=mapping->host;
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct rntfs_file_data *data=inode->i_private;
    size_t at=0,i;
    u64 previous=0;
    int rc;
    lockdep_assert_held(&mnt->write_lock);
    lockdep_assert_held(&mnt->buffered_wb_lock);
    if(!mnt->redo_arena || !data || b->capacity!=RNTFS_ARENA_WB_PAGES ||
       b->member_capacity!=RNTFS_ARENA_WB_MEMBERS ||
       !b->nr || b->nr>b->member_capacity || !b->count || b->count>b->capacity)
        return -EUCLEAN;
    memset(b->plan,0,sizeof(b->plan));
    for(i=0;i<b->nr;i++){
        struct rntfs_epoch_member *m=&b->items[i];
        u64 end,rounded;
        if(m->file_state!=data->parser||m->owner!=inode->i_ino||m->sequence!=inode->i_generation||
           m->reserved16||m->reserved32||!m->len||!m->slots||
           m->slots>RNTFS_BUFFERED_MEMBER_PAGES||at>b->count||m->slots>b->count-at||
           m->plan!=b->plan+at||m->input!=b->data+at*RNTFS_SCRATCH||
           !IS_ALIGNED(m->off,RNTFS_SCRATCH)||m->off<previous||
           check_add_overflow(m->off,(u64)m->len,&end)||end>i_size_read(inode)||
           check_add_overflow(m->off,(u64)m->slots*RNTFS_SCRATCH,&rounded)||
           DIV_ROUND_UP(m->len,RNTFS_SCRATCH)!=m->slots||
           (m->len%RNTFS_SCRATCH&&end!=i_size_read(inode)))
            return -EUCLEAN;
        rc=rntfs_plan_overwrite(mnt->parser,data->parser,inode->i_ino,m->off,m->len,b->plan+at,m->slots);
        if(rc)return rc;
        previous=rounded;
        at+=m->slots;
    }
    if(at!=b->count)return -EUCLEAN;
    memcpy(b->sorted,b->plan,at*sizeof(u64));
    sort(b->sorted,at,sizeof(u64),rntfs_arena_compare_target,NULL);
    for(i=1;i<at;i++)if(b->sorted[i-1]==b->sorted[i])return -EUCLEAN;
    return 0;
}
/* Commit exact copied dirty folios as one ordinary packed epoch. Multiple
 * nonadjacent logical runs are independent members, never fill a hole from
 * stale HOME. Only a successful durable cert completes WB; uncertain error
 * latches the mount and reports mapping/superblock errseq without retry. */
static int rntfs_buffered_commit(struct address_space *mapping,struct rntfs_buffered_batch *b)
{
    return typed_buffered_commit(mapping,b);
    struct inode *inode=mapping->host;
    struct super_block *sb=inode->i_sb;
    struct rntfs_sb *mnt=sb->s_fs_info;
    struct rntfs_file_data *data=inode->i_private;
    size_t i,at=0;
    int rc;
    if (!b->count)return 0;
    lockdep_assert_held(&mnt->buffered_wb_lock);
#ifdef RNTFS_TEST_PACKED_BUFFERED
    /* Correctness-only delay after immutable page copies, before mount
     * serializer: an ordinary writer can encounter actual folio WB. */
    pr_info("RNTFS_TEST_PACKED_BUFFERED_CAPTURE pages=%zu members=%zu\n",b->count,b->nr);
    msleep(250);
#endif
    mutex_lock(&mnt->write_lock);
recheck:
    if (mnt->write_failed || mnt->redo_closing || sb_rdonly(sb) || bdev_read_only(sb->s_bdev)) {rc=-EIO;goto fail;}
    if (!mnt->redo_buffered || !data || !data->write_verified || data->resident || data->compression_unit ||
        !b->nr || b->nr>b->member_capacity || b->member_capacity>ARRAY_SIZE(b->items) ||
        b->count>b->capacity || b->capacity>ARRAY_SIZE(b->plan) || !b->capacity) {rc=-EUCLEAN;goto fail;}
    if(mnt->redo_arena) {
        if(mnt->redo_checkpointing){rc=-EUCLEAN;goto fail;}
        rc=rntfs_arena_preflight_wb(mapping,b);if(rc)goto fail;
    }
    rc=rntfs_packed_admit_locked(mnt,b->nr,b->count);
    if (rc<0)goto fail;
    if (!rc && mnt->redo_checkpointing) {
        u64 observed=mnt->redo_progress_epoch;
        mnt->redo_overlap_waits++;
#ifdef RNTFS_TEST_PACKED_BUFFERED
        pr_info("RNTFS_TEST_PACKED_BUFFERED_RING_WAIT\n");
#endif
        mutex_unlock(&mnt->write_lock);
        wait_event(mnt->redo_wait,READ_ONCE(mnt->redo_progress_epoch)!=observed ||
                   READ_ONCE(mnt->write_failed)||READ_ONCE(mnt->redo_closing));
        mutex_lock(&mnt->write_lock);goto recheck;
    }
    if (!rc) {
        /* Arena stage is a separate immutable capture of the latest
         * pagecache bytes. Prior active HOME+clean must complete before
         * any new arena reuse; on ambiguity fail all staged WB. */
        rc=rntfs_redo_checkpoint_locked(mnt);if(rc)goto fail;
        if(mnt->redo_arena)mnt->arena_precommit_drains++;
        rc=rntfs_packed_admit_locked(mnt,b->nr,b->count);if(rc!=1){if(!rc)rc=-EUCLEAN;goto fail;}
    }
    /* Arena preflight already checked every source/range/physical target
     * before prior HOME. Mapping is immutable; restore only EOF slack
     * from the now durable latest HOME or active overlay below. */
    if(!mnt->redo_arena)memset(b->plan,0,sizeof(b->plan));
    for(i=0;i<b->nr;i++) {
        struct rntfs_epoch_member *m=&b->items[i];
        u64 end;
        if (m->file_state!=data->parser || m->owner!=inode->i_ino || m->sequence!=inode->i_generation ||
            !m->len || !m->slots || m->slots>RNTFS_BUFFERED_MEMBER_PAGES || at>b->count ||
            m->slots>b->count-at || m->plan!=b->plan+at ||
            m->input!=b->data+at*RNTFS_SCRATCH || check_add_overflow(m->off,(u64)m->len,&end) ||
            end>i_size_read(inode) || !IS_ALIGNED(m->off,RNTFS_SCRATCH) ||
            DIV_ROUND_UP(m->len,RNTFS_SCRATCH)!=m->slots) {rc=-EUCLEAN;goto fail;}
        if(!mnt->redo_arena) {
            rc=rntfs_plan_overwrite(mnt->parser,data->parser,inode->i_ino,m->off,m->len,b->plan+at,m->slots);
            if (rc)goto fail;
        }
        /* EOF slack is outside cached logical bytes. Recover it from the
         * newest committed postimage (or HOME), never zero it on disk. */
        if (m->len%RNTFS_SCRATCH) {
            size_t tail=m->len%RNTFS_SCRATCH;
            if(end!=i_size_read(inode)){rc=-EUCLEAN;goto fail;}
            rc=rntfs_redo_read_visible(sb,mnt->redo,mnt->redo_cache,b->plan[at+m->slots-1],
                                       mnt->redo_scratch,RNTFS_SCRATCH);
            if(rc)goto fail;
            memcpy(b->data+(at+m->slots-1)*RNTFS_SCRATCH+tail,
                   mnt->redo_scratch+tail,RNTFS_SCRATCH-tail);
        }
        at+=m->slots;
    }
    if(at!=b->count){rc=-EUCLEAN;goto fail;}
#ifdef RNTFS_TEST_PACKED_BUFFERED
    pr_info("RNTFS_TEST_PACKED_BUFFERED_WB_READY pages=%zu members=%zu\n",b->count,b->nr);
#endif
    if(mnt->redo_arena) {
        rc=rntfs_arena_append_vector(sb,mnt->parser,mnt->redo,b->items,b->nr,sizeof(b->items[0]),
                                      mnt->redo_scratch,mnt->redo_cache);
    } else if(b->nr==1) {
        struct rntfs_epoch_member *m=&b->items[0];
        rc=rntfs_redo_append_cached(sb,mnt->parser,data->parser,mnt->redo,inode->i_ino,inode->i_generation,
              m->off,m->len,m->plan,m->slots,m->input,mnt->redo_scratch,mnt->redo_cache,1,0,NULL,NULL,NULL);
    } else
        rc=rntfs_redo_append_epoch_vector(sb,mnt->parser,mnt->redo,b->items,b->nr,sizeof(b->items[0]),
              mnt->redo_scratch,mnt->redo_cache,1,NULL,0,1,NULL,NULL,NULL);
    if(rc)goto fail;
    mnt->buffered_epochs++;mnt->buffered_members+=b->nr;mnt->buffered_pages+=b->count;
    mnt->buffered_max_pages=max_t(u64,mnt->buffered_max_pages,b->count);
    mnt->buffered_max_members=max_t(u64,mnt->buffered_max_members,b->nr);
    rntfs_redo_schedule_locked(mnt);
    mutex_unlock(&mnt->write_lock);
    rntfs_buffered_release_batch(b);
    return 0;
fail:
    rntfs_buffered_error_locked(mnt,mapping,rc);
    mutex_unlock(&mnt->write_lock);
    rntfs_buffered_release_batch(b);
    return rc;
}
static int rntfs_buffered_writepages(struct address_space *mapping,struct writeback_control *wbc)
{
    struct inode *inode=mapping->host;
    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;
    struct rntfs_file_data *data=inode->i_private;
    struct rntfs_buffered_batch *b=mnt->buffered_work;
    struct folio *folio=NULL;
    int error=0,saved=0;
    unsigned int nofs=memalloc_nofs_save();
    /* One mount-owned work buffer; acquire before scanning any folio.
     * No inode_lock or mount lock while acquiring folio locks. The worker
     * that retires redo records uses no file folios or buffered workspace. */
    mutex_lock(&mnt->buffered_wb_lock);
    if(WARN_ON_ONCE(!b || b->count || b->nr || !b->capacity || b->capacity>ARRAY_SIZE(b->folios) ||
                   !b->member_capacity || b->member_capacity>ARRAY_SIZE(b->items))) {
        saved=-EUCLEAN;mutex_lock(&mnt->write_lock);
        rntfs_buffered_error_locked(mnt,mapping,saved);mutex_unlock(&mnt->write_lock);
    }
    while((folio=writeback_iter(mapping,wbc,folio,&error))) {
        loff_t pos=folio_pos(folio),size=i_size_read(inode);
        size_t bytes;
        bool adjacent=false;
        struct rntfs_epoch_member *last;
        void *addr;
        if (!saved && (READ_ONCE(mnt->write_failed) || READ_ONCE(mnt->redo_closing)))saved=-EIO;
        if (!saved && (!data || !READ_ONCE(data->write_verified) || !folio_test_uptodate(folio) ||
            folio_size(folio)!=RNTFS_SCRATCH || pos<0 || pos>=size || folio->mapping!=mapping))saved=-EUCLEAN;
        if(!saved) {
            if(b->nr) {
                last=&b->items[b->nr-1];
                adjacent=last->slots<RNTFS_BUFFERED_MEMBER_PAGES && last->off+last->len==(u64)pos;
            }
            if(b->count==b->capacity || (b->count && folio_pos(b->folios[b->count-1])+RNTFS_SCRATCH!=pos) || (!adjacent && b->nr==b->member_capacity)) {
                saved=rntfs_buffered_commit(mapping,b);adjacent=false;
            }
        }
        if(saved) {
            /* writeback_iter cleared the dirty bit; terminate this folio's
             * I/O with a mapping error and terminal mount latch, never
             * silently retry or report a later clean fsync on ambiguity. */
            mutex_lock(&mnt->write_lock);rntfs_buffered_error_locked(mnt,mapping,saved);mutex_unlock(&mnt->write_lock);
            folio_start_writeback(folio);folio_unlock(folio);folio_end_writeback(folio);
            error=saved;continue;
        }
        bytes=min_t(loff_t,size-pos,RNTFS_SCRATCH);
        if(mnt->typed_ready){struct rntfs_dirtystamp mark=mnt->time_folio[pos/RNTFS_SCRATCH];
         if(mark.rank>b->time_batch.rank)b->time_batch=mark;}
        /* While locked, select one exact uptodate page. Borrowed mode
         * publishes no byte pointer into the absent flexible tail.
         * folio_start_writeback below precedes releasing its lock. */
        if(!b->borrowed){
            addr=kmap_local_folio(folio,0);memcpy(b->data+b->count*RNTFS_SCRATCH,addr,RNTFS_SCRATCH);kunmap_local(addr);
        }
        if(adjacent) {
            last=&b->items[b->nr-1];last->len+=bytes;last->slots++;
        } else {
            last=&b->items[b->nr++];*last=(struct rntfs_epoch_member){
                .file_state=data->parser,.owner=inode->i_ino,.off=pos,.len=bytes,
                .plan=b->plan+b->count,.slots=1,.input=b->borrowed?NULL:b->data+b->count*RNTFS_SCRATCH,
                .sequence=inode->i_generation,
            };
        }
        folio_get(folio);b->folios[b->count++]=folio;
        folio_start_writeback(folio);folio_unlock(folio);
        if(b->count==b->capacity) {saved=rntfs_buffered_commit(mapping,b);if(saved)error=saved;}
    }
    /* Iterator cleanup must always run to NULL. Last partial batch error
     * is explicitly propagated even though iteration has already ended. */
    if(b && b->count) {
        if(saved || error) {
            if(!saved)saved=error;
            mutex_lock(&mnt->write_lock);rntfs_buffered_error_locked(mnt,mapping,saved);mutex_unlock(&mnt->write_lock);
            rntfs_buffered_release_batch(b);
        } else saved=rntfs_buffered_commit(mapping,b);
    }
    mutex_unlock(&mnt->buffered_wb_lock);
    memalloc_nofs_restore(nofs);
    return saved?saved:error;
}
static const struct address_space_operations rntfs_buffered_aops = {
    .read_folio=rntfs_buffered_read_folio,
    .write_begin=rntfs_buffered_write_begin,
    .write_end=rntfs_buffered_write_end,
    .dirty_folio=filemap_dirty_folio,
    .writepages=rntfs_buffered_writepages,
};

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
    struct rntfs_file_data *data;
    struct rntfs_dir_data *dir;
    bool unlink = operation != 0;
    bool directory = inode && S_ISDIR(inode->i_mode);
    bool cross = !unlink && new_parent != parent;
    atomic_t *opens;
    u8 *blocks = NULL, *scratch = NULL, *index_work = NULL, attempted = 0;
    u64 time100ns = 0;
    int rc = -ENOMEM;

    if (!mnt->journal || sb_rdonly(sb) || !inode || (!directory && !S_ISREG(inode->i_mode)) || (cross && directory) ||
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
    blocks = kvmalloc(4 * RNTFS_SCRATCH, GFP_NOFS);
    scratch = kvmalloc(rntfs_metadata_workspace_size(unlink || cross ? 4 : 3), GFP_NOFS);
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
        if (!n || n > RNTFS_MAX_UNLINK_LARGE_CLUSTERS || inode->i_blocks != n * (RNTFS_SCRATCH / 512) ||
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
        if (rc == -EOPNOTSUPP && !attempted && n <= 11) {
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
    if (cross)
        rc = rntfs_namespace_move(sb, mnt->parser, mnt->journal, mnt->upcase,
                parent->i_ino, parent->i_generation, new_parent->i_ino, new_parent->i_generation,
                inode->i_ino, inode->i_generation, dest->d_name.name, dest->d_name.len,
                time100ns, blocks, scratch, &attempted);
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
    if(!data||!data->resident||!parent->i_nlink||
       inode->i_nlink!=(unlink?2:1)){
        rc=-EOPNOTSUPP;goto unlock;
    }
    rc=rntfs_hardlink_change(sb,mnt->parser,mnt->journal,mnt->upcase,
        parent->i_ino,parent->i_generation,inode->i_ino,inode->i_generation,
        name->name,name->len,time100ns,unlink,blocks,work,&attempted);
    if(rc){if(attempted)WRITE_ONCE(mnt->write_failed,true);goto unlock;}
    inode_set_ctime_to_ts(inode,rntfs_ntfs_timestamp(time100ns));
    if(unlink)drop_nlink(inode);
    else{inc_nlink(inode);ihold(inode);d_instantiate(dest,inode);}
unlock:
    mutex_unlock(&mnt->write_lock);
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
	.listxattr = NULL,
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

static ssize_t rntfs_redo_read_iter(struct kiocb *iocb, struct iov_iter *to)
{
    struct inode *inode = file_inode(iocb->ki_filp);
    struct super_block *sb = inode->i_sb;
    struct rntfs_sb *mnt = sb->s_fs_info;
    struct rntfs_file_data *data = inode->i_private;
    size_t count = iov_iter_count(to), done = 0;
    loff_t pos = iocb->ki_pos;
    u8 *buffer;
    int rc = 0;
    if (iocb->ki_flags & (IOCB_NOWAIT | IOCB_DIRECT | IOCB_HIPRI))
        return -EOPNOTSUPP;
    if (pos < 0)
        return -EINVAL;
    if (!count)
        return 0;
    buffer = kzalloc(RNTFS_SCRATCH, GFP_NOFS);
    if (!buffer)
        return -ENOMEM;
    mutex_lock(&mnt->write_lock);
    if (mnt->write_failed || mnt->redo_closing) {
        rc = -EIO;
        goto out;
    }
    while (done < count) {
        size_t n = min_t(size_t, count - done, RNTFS_SCRATCH), copied;
        if (data->compression_unit) {
            /* Compressed streams can never be redo targets. Keep existing
             * checked decompression reader under the same writer lock. */
            mutex_lock(&data->compression_lock);
            rc = rntfs_read_compressed(sb, mnt->parser, data->parser, pos,
                    buffer, n, data->compression_scratch, data->compression_output,
                    data->compression_unit, &data->compression_cached);
            mutex_unlock(&data->compression_lock);
        } else {
            rc = rntfs_redo_cached_read(sb, mnt->parser, data->parser, data->resident,
                    mnt->redo, mnt->redo_cache, pos, buffer, n);
        }
        if (rc <= 0) {
            if (rc == -EUCLEAN) {
                rntfs_latch_write_failed_locked(mnt);
                errseq_set(&sb->s_wb_err, rc);
            }
            break;
        }
        if (rc > n || pos > MAX_LFS_FILESIZE - rc) {
            rc = -EIO;
            break;
        }
        copied = copy_to_iter(buffer, rc, to);
        done += copied;
        pos += copied;
        if (copied != rc) {
            rc = -EFAULT;
            break;
        }
        rc = 0;
    }
    if (done)
        iocb->ki_pos = pos;
out:
    mutex_unlock(&mnt->write_lock);
    kfree(buffer);
    return done ? (ssize_t)done : rc;
}
static ssize_t rntfs_read_iter(struct kiocb *iocb, struct iov_iter *to)
{
	struct rntfs_sb *mnt = file_inode(iocb->ki_filp)->i_sb->s_fs_info;
	ssize_t rc;
    if (mnt->redo_buffered) {
        if (iocb->ki_flags & (IOCB_NOWAIT|IOCB_DIRECT|IOCB_HIPRI))return -EOPNOTSUPP;
        if (READ_ONCE(mnt->write_failed)||READ_ONCE(mnt->redo_closing))return -EIO;
        return generic_file_read_iter(iocb,to);
    }
    if (mnt->redo_async) {
        return rntfs_redo_read_iter(iocb, to);
    }
	if (false)
		return generic_file_read_iter(iocb, to);
	/* Initial journal mode has no mmap or splice. Serial read/write
	 * visibility, including refusal after an unresolved journal failure. */
	if (iocb->ki_flags & (IOCB_NOWAIT|IOCB_DIRECT|IOCB_HIPRI))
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
	if (true)
		return -EOPNOTSUPP;
	return filemap_splice_read(file, ppos, pipe, len, flags);
}

static int rntfs_mmap_prepare(struct vm_area_desc *desc)
{
	const struct rntfs_sb *mnt = file_inode(desc->file)->i_sb->s_fs_info;
	if (true)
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

/* No exposed worker may survive cache/state/parser lifetime. Normal
 * kill_sb already stops it; pre-exposure failure paths never schedule. */
/* Allocate the reusable BIO and full independent source pages at mount,
 * before attach can recover/write anything, not per-file I/O and never
 * holding bh locks or reserving general mempool entries. */
static int rntfs_redo_alloc_log_work(struct rntfs_sb *mnt)
{
    size_t i;
    struct rntfs_redo_log_work *work = kzalloc(sizeof(*work), GFP_NOFS);
    if (!work)
        return -ENOMEM;
    mnt->redo_log_work = work;
    work->bio = bio_kmalloc(RNTFS_REDO_PAYLOAD_PAGES, GFP_NOFS);
    if (!work->bio)
        return -ENOMEM;
    for (i = 0; i < ARRAY_SIZE(work->pages); i++) {
        work->pages[i] = alloc_page(GFP_NOFS | __GFP_ZERO);
        if (!work->pages[i])
            return -ENOMEM;
    }
    return 0;
}
static int rntfs_redo_alloc_multi_work(struct rntfs_sb *mnt)
{
    size_t i,j;struct rntfs_redo_multi_work *w=kvzalloc(sizeof(*w),GFP_NOFS);
    if(!w)return -ENOMEM;
    mnt->redo_multi_work=w;
    for(i=0;i<ARRAY_SIZE(w->span);i++){
        struct rntfs_redo_span_io *s=&w->span[i];
        s->bio=bio_kmalloc(RNTFS_REDO_PAYLOAD_PAGES,GFP_NOFS);if(!s->bio)return -ENOMEM;
        for(j=0;j<ARRAY_SIZE(s->pages);j++){
            s->pages[j]=alloc_page(GFP_NOFS|__GFP_ZERO);if(!s->pages[j])return -ENOMEM;
        }
    }return 0;
}
static void rntfs_redo_free_resources(struct rntfs_sb *mnt)
{
    if (mnt->redo_wq) {
        cancel_delayed_work_sync(&mnt->redo_work);
        destroy_workqueue(mnt->redo_wq);
        mnt->redo_wq = NULL;
    }
    if(mnt->extent_io){
        kvfree(mnt->extent_io);mnt->extent_io=NULL;
    }
    kvfree(mnt->census_current);mnt->census_current=NULL;
    kvfree(mnt->census_saved);mnt->census_saved=NULL;
    mnt->census_len=0;mnt->census_valid=0;
    kvfree(mnt->time_folio);mnt->time_folio=NULL;
    if(mnt->buffered_work) {
        if(mnt->buffered_work->borrowed)pr_info("S_BORROW_WAIT count=%lld\n",(long long)atomic64_read(&mnt->borrowed_waits));
        WARN_ON_ONCE(mnt->buffered_work->count || mnt->buffered_work->nr);
        kvfree(mnt->buffered_work);mnt->buffered_work=NULL;
    }
    kvfree(mnt->redo_epoch_bundle_work); mnt->redo_epoch_bundle_work = NULL;
    if(mnt->redo_multi_work){
        size_t i,j;for(i=0;i<ARRAY_SIZE(mnt->redo_multi_work->span);i++){
            struct rntfs_redo_span_io *w=&mnt->redo_multi_work->span[i];
            WARN_ON(w->refs||w->locked||w->initialized);
            kfree(w->bio);for(j=0;j<ARRAY_SIZE(w->pages);j++)if(w->pages[j])__free_page(w->pages[j]);
        }kvfree(mnt->redo_multi_work);mnt->redo_multi_work=NULL;
    }
    if (mnt->redo_log_work) {
        size_t i;
        /* All synchronous BIO completions waited before caller exit;
         * workqueue already joined. Every initialized bio was uninit'd. */
        kfree(mnt->redo_log_work->bio);
        for (i = 0; i < ARRAY_SIZE(mnt->redo_log_work->pages); i++)
            if (mnt->redo_log_work->pages[i])
                __free_page(mnt->redo_log_work->pages[i]);
        kfree(mnt->redo_log_work);
        mnt->redo_log_work = NULL;
    }
    kvfree(mnt->redo_epoch_rmw_work); mnt->redo_epoch_rmw_work = NULL;
    kvfree(mnt->redo_borrow_work); mnt->redo_borrow_work = NULL;
    kvfree(mnt->redo_merge_work); mnt->redo_merge_work = NULL;
    kvfree(mnt->redo_snapshot_cache); mnt->redo_snapshot_cache = NULL;
    kvfree(mnt->redo_snapshot); mnt->redo_snapshot = NULL;
    kvfree(mnt->redo_cache); mnt->redo_cache = NULL;
    kfree(mnt->redo_scratch); mnt->redo_scratch = NULL;
    kvfree(mnt->redo); mnt->redo = NULL;
}
static void rntfs_put_super(struct super_block *sb)
{
	struct rntfs_sb *mount = sb->s_fs_info;
	if (mount) {
        if (mount->group_commit) {
            WARN_ON(mount->group_busy || mount->group_pending || mount->group_probe);
            pr_info("RNTFS_GROUP pairs=%lld attempted=%lld committed=%lld unmerged=%lld solo=%lld adaptive_direct=%lld adaptive_learned=%lld adaptive_hint=%lld\n",
                    atomic64_read(&mount->group_pairs),
                    atomic64_read(&mount->group_attempted),
                    atomic64_read(&mount->group_committed),
                    atomic64_read(&mount->group_unmerged),
                    atomic64_read(&mount->group_solo),
                    atomic64_read(&mount->group_adaptive_direct),
                    atomic64_read(&mount->group_adaptive_learned),
                    atomic64_read(&mount->group_adaptive_hint));
        }
        if (mount->redo_epoch_queue) {
            WARN_ON(mount->epoch_queue_busy || !list_empty(&mount->epoch_ready) ||
                    mount->epoch_ready_count || atomic_read(&mount->epoch_active));
            pr_info("RNTFS_REDO_EPOCH_QUEUE h1=%llu h2=%llu h3=%llu h4=%llu h5=%llu h6=%llu h7=%llu h8=%llu fallback=%llu terminal=%llu max_ready=%u max_active=%d ticket_waits=%lld\n",
                    (unsigned long long)mount->epoch_queue_hist[1],
                    (unsigned long long)mount->epoch_queue_hist[2],
                    (unsigned long long)mount->epoch_queue_hist[3],
                    (unsigned long long)mount->epoch_queue_hist[4],
                    (unsigned long long)mount->epoch_queue_hist[5],
                    (unsigned long long)mount->epoch_queue_hist[6],
                    (unsigned long long)mount->epoch_queue_hist[7],
                    (unsigned long long)mount->epoch_queue_hist[8],
                    (unsigned long long)mount->epoch_queue_fallback,
                    (unsigned long long)mount->epoch_queue_terminal,
                    mount->epoch_max_ready, atomic_read(&mount->epoch_max_active),
                    atomic64_read(&mount->epoch_ticket_waits));
        }
        if (mount->redo_epoch_queue_adaptive)
            pr_info("RNTFS_REDO_EPOCH_ADAPTIVE direct=%llu gathered=%llu hint=%llu\n",
                    (unsigned long long)mount->epoch_adaptive_direct,
                    (unsigned long long)mount->epoch_adaptive_gathered,
                    (unsigned long long)mount->epoch_adaptive_hint);
        if (mount->redo_epoch_queue_partial)
            pr_info("RNTFS_REDO_EPOCH_PARTIAL members=%llu rmw_blocks=%llu\n",
                    (unsigned long long)mount->epoch_queue_partial_members,
                    (unsigned long long)mount->epoch_queue_rmw_blocks);
        WARN_ON_ONCE(mount->redo_wq);
        rntfs_redo_free_resources(mount);
		kvfree(mount->upcase);
		kfree(mount->journal);
		kfree(mount->retired);
		kfree(mount->parser);
		if (mount) kvfree(mount->sp_crc);
	if (mount) kvfree(mount->profile);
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
static int rntfs_redo_sync_fs(struct super_block *sb, int wait)
{
    struct rntfs_sb *mnt = sb->s_fs_info;
    int rc = 0;
    if (!mnt || !mnt->redo_async)
        return mnt && mnt->typed_ready && READ_ONCE(mnt->write_failed)?-EIO:0;
    mutex_lock(&mnt->write_lock);
    if (mnt->write_failed)
        rc = -EIO;
    else if (wait && !mnt->redo_commit_fence) {
        /* Marker is already durable on each successful write; sync does
         * not need final home checkpoint. Clean native handoff at unmount. */
        rc = blkdev_issue_flush(sb->s_bdev);
        if (rc) {
            rntfs_latch_write_failed_locked(mnt);
            errseq_set(&sb->s_wb_err, rc);
        }
    }
    mutex_unlock(&mnt->write_lock);
    return rc;
}
static int rntfs_redo_freeze(struct super_block *sb)
{
    const struct rntfs_sb *mnt = sb->s_fs_info;
    return mnt && (mnt->redo_async||mnt->typed_ready) ? -EOPNOTSUPP : 0;
}
static void rntfs_redo_kill_sb(struct super_block *sb)
{
    struct rntfs_sb *mnt = sb->s_fs_info;
    if(mnt&&mnt->typed_ready)typed_shutdown(sb);
    if (mnt && mnt->redo_async && mnt->redo_wq) {
        int rc = 0;
        /* VFS final shutdown normally syncs pagecache later. In buffered
         * mode explicitly finish it BEFORE closing the only WAL worker,
         * while journal admission remains available. No mount lock held. */
        if(mnt->redo_buffered) {
            rc=sync_filesystem(sb);
            if(rc) {
                mutex_lock(&mnt->write_lock);
                rntfs_redo_checkpoint_error_locked(mnt,rc);
                mutex_unlock(&mnt->write_lock);
            }
        }
        mutex_lock(&mnt->write_lock);
        WRITE_ONCE(mnt->redo_closing, true);
        WRITE_ONCE(mnt->redo_progress_epoch, mnt->redo_progress_epoch + 1);
        wake_up_all(&mnt->redo_wait);
        if (mnt->redo_epoch_queue)
            wake_up_all(&mnt->epoch_queue_wait);
        mutex_unlock(&mnt->write_lock);
        cancel_delayed_work_sync(&mnt->redo_work);
        mutex_lock(&mnt->write_lock);
        if (!mnt->write_failed)
            rc = rntfs_redo_checkpoint_locked(mnt);
        else
            rc = -EIO;
        mutex_unlock(&mnt->write_lock);
        if (rc)
            pr_err("rustntfs: redo unmount not clean (%d); explicit recovery required\n", rc);
        pr_info("RNTFS_REDO_CHECKPOINT skipped=%llu\n",
                (unsigned long long)rntfs_redo_skipped(mnt->redo));
        if (mnt->redo_overlap)
            pr_info("RNTFS_REDO_OVERLAP appends=%llu home_acks=%llu prefixes=%llu suffix=%llu waits=%llu\n",
                    (unsigned long long)mnt->redo_overlap_appends,
                    (unsigned long long)mnt->redo_overlap_home_acks,
                    (unsigned long long)mnt->redo_overlap_prefixes,
                    (unsigned long long)mnt->redo_overlap_suffix,
                    (unsigned long long)mnt->redo_overlap_waits);
        if (mnt->redo_merge)
            pr_info("RNTFS_REDO_MERGED omitted=%llu batches=%llu\n",
                    (unsigned long long)mnt->redo_merge_omitted,
                    (unsigned long long)mnt->redo_merge_batches);
        if (mnt->redo_borrow)
            pr_info("RNTFS_REDO_BORROW full=%llu partial=%llu scratch=%llu\n",
                    (unsigned long long)mnt->redo_borrow_full,
                    (unsigned long long)mnt->redo_borrow_partial,
                    (unsigned long long)mnt->redo_borrow_scratch);
        if (mnt->redo_marker_fua)
            pr_info("RNTFS_REDO_FUA_MARKERS count=%llu\n", (unsigned long long)mnt->redo_fua_markers);
        if (mnt->redo_log_bio_multi)
            pr_info("RNTFS_REDO_MULTI_BIO epochs=%llu spans=%llu blocks=%llu fallback=%llu failed=%llu\n",
                    (unsigned long long)mnt->redo_multi_epochs,(unsigned long long)mnt->redo_multi_spans,
                    (unsigned long long)mnt->redo_multi_blocks,(unsigned long long)mnt->redo_multi_fallback,
                    (unsigned long long)mnt->redo_multi_failed);
        if (mnt->redo_log_bio_enabled)
            pr_info("RNTFS_REDO_LOG_BIO spans=%llu blocks=%llu fallback=%llu failed=%llu\n",
                    (unsigned long long)mnt->redo_log_spans,
                    (unsigned long long)mnt->redo_log_blocks,
                    (unsigned long long)mnt->redo_log_fallbacks,
                    (unsigned long long)mnt->redo_log_failures);
        if (mnt->redo_epoch)
            pr_info("RNTFS_REDO_EPOCH groups=%llu members=%llu\n", (unsigned long long)mnt->redo_epoch_groups,
                    (unsigned long long)mnt->redo_epoch_members);
        if (mnt->redo_epoch_bundle)
            pr_info("RNTFS_REDO_EPOCH_BUNDLE bundles=%llu large=%llu\n",
                    (unsigned long long)mnt->redo_epoch_bundles,
                    (unsigned long long)mnt->redo_epoch_bundle_large);
        if (mnt->redo_buffered)
            pr_info("RNTFS_BUFFERED calls=%lld bytes=%lld wb_epochs=%llu wb_members=%llu wb_pages=%llu errors=%llu max_pages=%llu max_members=%llu capacity=%zu full_new=%lld short_fix=%lld fill_reads=%lld\n",
                atomic64_read(&mnt->buffered_calls),atomic64_read(&mnt->buffered_bytes),
                (unsigned long long)mnt->buffered_epochs,(unsigned long long)mnt->buffered_members,
                (unsigned long long)mnt->buffered_pages,(unsigned long long)mnt->buffered_errors,
                (unsigned long long)mnt->buffered_max_pages,(unsigned long long)mnt->buffered_max_members,
                mnt->buffered_work?mnt->buffered_work->capacity:0,
                atomic64_read(&mnt->buffered_full_new),atomic64_read(&mnt->buffered_short_fix),atomic64_read(&mnt->buffered_fill_reads));
        if (mnt->redo_packed_fuse)
            pr_info("RNTFS_REDO_PACKED_FUSION fusions=%llu\n",(unsigned long long)mnt->redo_packed_fusions);
        if (mnt->redo_packed && !mnt->redo_arena)
            pr_info("RNTFS_REDO_PACKED_POLICY highwater=%u dir_trigger=%u payload_trigger=%u\n",mnt->redo_packed_highwater,
                    mnt->redo_packed_highwater?12:7,mnt->redo_packed_highwater?193:129);
        if (mnt->redo_arena)
            pr_info("RNTFS_REDO_ARENA peak_epochs=%llu peak_members=%llu peak_payload=%llu epochs=%llu headers=%llu payload=%llu retires=%llu precommit_drains=%llu\n",
                    (unsigned long long)rntfs_redo_packed_stat(mnt->redo,0),(unsigned long long)rntfs_redo_packed_stat(mnt->redo,1),
                    (unsigned long long)rntfs_redo_packed_stat(mnt->redo,2),(unsigned long long)rntfs_redo_packed_stat(mnt->redo,3),
                    (unsigned long long)rntfs_redo_packed_stat(mnt->redo,4),(unsigned long long)rntfs_redo_packed_stat(mnt->redo,5),(unsigned long long)rntfs_redo_packed_stat(mnt->redo,6),
                    (unsigned long long)mnt->arena_precommit_drains);
        if (mnt->redo_packed && !mnt->redo_arena)
            pr_info("RNTFS_REDO_PACKED peak_epochs=%llu peak_members=%llu peak_payload=%llu epochs=%llu headers=%llu payload=%llu retires=%llu\n",
                    (unsigned long long)rntfs_redo_packed_stat(mnt->redo,0),(unsigned long long)rntfs_redo_packed_stat(mnt->redo,1),
                    (unsigned long long)rntfs_redo_packed_stat(mnt->redo,2),(unsigned long long)rntfs_redo_packed_stat(mnt->redo,3),
                    (unsigned long long)rntfs_redo_packed_stat(mnt->redo,4),(unsigned long long)rntfs_redo_packed_stat(mnt->redo,5),(unsigned long long)rntfs_redo_packed_stat(mnt->redo,6));
        if (mnt->redo_epoch_multiowner)
            pr_info("RNTFS_REDO_EPOCH_MULTIOWNER groups=%llu\n",
                    (unsigned long long)mnt->redo_epoch_multiowner_groups);
        destroy_workqueue(mnt->redo_wq);
        mnt->redo_wq = NULL;
    }
    kill_block_super(sb);
}
static const struct super_operations rntfs_super_ops = {
	.evict_inode = rntfs_evict_inode,
	.put_super = rntfs_put_super,
    .sync_fs = rntfs_redo_sync_fs,
    .freeze_fs = rntfs_redo_freeze,
	.statfs = rntfs_statfs,
};

static int rntfs_setup_journal(struct super_block *sb, struct rntfs_sb *mnt,
			       const struct rntfs_context *opt)
{
	u8 *dir = NULL, *file = NULL, *work = NULL, *aux = NULL, *block = NULL;
	size_t work_size = opt->experimental_redo ? rntfs_redo_workspace_size() : rntfs_journal_workspace_size();
    size_t state_size = opt->experimental_redo ? rntfs_redo_state_size() : rntfs_journal_state_size();
	int rc = -ENOMEM;
	if (!mnt->experimental_overwrite && (opt->experimental_journal || opt->experimental_redo))
		return -EROFS;
    if (opt->redo_arena) {
        if(work_size != RNTFS_ARENA_WB_BYTES || !state_size || state_size>256*1024)
            return -EINVAL;
    } else if (!work_size || work_size > 131072 || !state_size || state_size > (opt->experimental_redo ? 128*1024 : 4096))
        return -EINVAL;
	dir = opt->redo_packed ? kzalloc(RNTFS_SCRATCH,GFP_NOFS) : kmalloc(RNTFS_SCRATCH,GFP_NOFS);
	file = opt->redo_packed ? kzalloc(RNTFS_SCRATCH,GFP_NOFS) : kmalloc(RNTFS_SCRATCH,GFP_NOFS);
	work = opt->redo_packed ? kvzalloc(work_size,GFP_NOFS) : kvmalloc(work_size,GFP_NOFS);
	if (!dir || !file || !work)
		goto out;
    if (opt->experimental_redo) {
        aux = kzalloc(RNTFS_SCRATCH, GFP_NOFS);
        block = kzalloc(RNTFS_SCRATCH, GFP_NOFS);
        mnt->redo = kvzalloc(state_size, GFP_NOFS);
        if (!aux || !block || !mnt->redo)
            goto out;
        if (mnt->redo_async) {
            size_t cache_size = rntfs_redo_cache_size();
            if (cache_size != (mnt->redo_arena?RNTFS_ARENA_WB_BYTES:RNTFS_PACKED_POOL*RNTFS_SCRATCH)) { rc = -EINVAL; goto out; }
            mnt->redo_cache = kvzalloc(cache_size, GFP_NOFS);
            mnt->redo_scratch = kzalloc(RNTFS_SCRATCH, GFP_NOFS);
            if (mnt->redo_buffered) {
                size_t cap=mnt->redo_arena?RNTFS_ARENA_WB_PAGES:
                    mnt->redo_buffered_max?RNTFS_BUFFERED_MAX_PAGES:
                    mnt->redo_buffered_wide?RNTFS_BUFFERED_WIDE_PAGES:RNTFS_BUFFERED_MEMBER_PAGES;
                size_t bytes;
                if (check_mul_overflow(cap,(size_t)RNTFS_SCRATCH,&bytes) ||
                    bytes>(mnt->redo_arena?RNTFS_ARENA_WB_BYTES:1024*1024)) {rc=-EINVAL;goto out;}
                mnt->buffered_work=kvzalloc(struct_size(mnt->buffered_work,data,bytes),GFP_NOFS);
                if(!mnt->buffered_work)goto out;
                mnt->buffered_work->capacity=cap;
                mnt->buffered_work->member_capacity=mnt->redo_arena?RNTFS_ARENA_WB_MEMBERS:RNTFS_REDO_SLOTS;
            }
            if (mnt->redo_epoch_queue_partial) {
                mnt->redo_epoch_rmw_work = kvzalloc(RNTFS_REDO_SLOTS * RNTFS_BATCH, GFP_NOFS);
                if (!mnt->redo_epoch_rmw_work)
                    goto out;
            }
            if (mnt->redo_epoch_bundle || mnt->redo_log_bio_multi) {
                mnt->redo_epoch_bundle_work = kvzalloc(RNTFS_BATCH, GFP_NOFS);
                if (!mnt->redo_epoch_bundle_work)
                    goto out;
            }
            if (mnt->redo_borrow) {
                mnt->redo_borrow_work = kvzalloc(RNTFS_BATCH, GFP_NOFS);
                if (!mnt->redo_borrow_work)
                    goto out;
            }
            if (mnt->redo_overlap) {
                size_t snapshot_size = rntfs_redo_snapshot_size();
                if (!snapshot_size || snapshot_size > 128*1024) { rc = -EINVAL; goto out; }
                mnt->redo_snapshot = kvzalloc(snapshot_size, GFP_NOFS);
                mnt->redo_snapshot_cache = kvzalloc(cache_size, GFP_NOFS);
                if (!mnt->redo_snapshot || !mnt->redo_snapshot_cache)
                    goto out;
                if (mnt->redo_merge) {
                    mnt->redo_merge_work = kvzalloc(RNTFS_BATCH, GFP_NOFS);
                    if (!mnt->redo_merge_work)
                        goto out;
                }
            }
            mnt->redo_sb = sb;
            INIT_DELAYED_WORK(&mnt->redo_work, rntfs_redo_worker);
            mnt->redo_wq = alloc_workqueue("rntfs_redo", WQ_UNBOUND | WQ_MEM_RECLAIM, 1);
            if (!mnt->redo_cache || !mnt->redo_scratch || !mnt->redo_wq)
                goto out;
            if (mnt->redo_log_bio_enabled) {
                rc = rntfs_redo_alloc_log_work(mnt);
                if (rc)
                    goto out;
            }
            if(mnt->redo_log_bio_multi){rc=rntfs_redo_alloc_multi_work(mnt);if(rc)goto out;}
        }
        rc = rntfs_redo_attach(sb, mnt->parser, mnt->upcase, dir, file, work,
                              aux, block, mnt->redo, opt->initialize_redo, mnt->redo_epoch,
                              &mnt->journal_number);
        if (!rc && (mnt->redo_marker_fua || mnt->redo_log_bio_enabled || mnt->redo_arena))
            rc = rntfs_redo_anchor_info(mnt->redo, &mnt->redo_anchor_base,
                                       &mnt->redo_anchor_limit, &mnt->redo_anchor_sequence);
        goto out;
    }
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
				  aux, block, mnt->journal, opt->initialize_journal, &mnt->journal_number);
out:
	if (rc) {
		kfree(mnt->journal);
		mnt->journal = NULL;
        rntfs_redo_free_resources(mnt);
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

/* SPDX-License-Identifier: GPL-2.0-only
 * Clean enrolled fixture only: the external object is just a trusted digest.
 * Resolve the profile bytes through NTFS root index and native file reader,
 * check the pin before trusting ANY profile field, then existing native census.
 * One module instance binds exactly one immutable baseline, not a general
 * untrusted-volume enrollment or recovery provider.
 */
#include <crypto/sha2.h>
#define MAX_ENROLLED_VOLUMES 16u
static u8 en_pin[MAX_ENROLLED_VOLUMES][SHA256_DIGEST_SIZE] __ro_after_init;
static unsigned int enrolled_count __ro_after_init;
static int __init en_load(void)
{
 struct file *f=filp_open("/roadntfs-test-pin",O_RDONLY|O_NOFOLLOW,0);
 loff_t at=0;ssize_t n;int rc=-EINVAL;
 if(IS_ERR(f))return PTR_ERR(f);
 if(S_ISREG(file_inode(f)->i_mode)){
  loff_t size=i_size_read(file_inode(f));
  if(size>0&&size<=sizeof(en_pin)&&size%SHA256_DIGEST_SIZE==0){
   n=kernel_read(f,en_pin,size,&at);
   if(n==size){enrolled_count=size/SHA256_DIGEST_SIZE;rc=0;}else rc=n<0?n:-EIO;
  }
 }
 filp_close(f,NULL);return rc;
}
static int en_native_bind(struct super_block *sb,const struct rntfs_info *root)
{
 static const u8 name[]="lab-control.bin";
 struct rntfs_sb *m=sb->s_fs_info;u8 *dir=NULL,*file=NULL,*work=NULL,*p=NULL;
 size_t ws=rntfs_index_workspace_size(),at;struct en_state *candidate=NULL;
 struct rntfs_info info={};u64 ino=0;u8 digest[SHA256_DIGEST_SIZE];int rc=-ENOMEM;
 if(!m||!m->parser||!root||!root->directory||!ws||ws>(1U<<20))return -EOPNOTSUPP;
 dir=kmalloc(EN_B,GFP_NOFS);file=kmalloc(EN_B,GFP_NOFS);
 work=kvmalloc(ws,GFP_NOFS);p=kvmalloc(EN_LEN,GFP_NOFS);candidate=kvzalloc(sizeof(*candidate),GFP_NOFS);
 if(!dir||!file||!work||!p||!candidate)goto out;
 rc=rntfs_index_lookup(sb,m->parser,5,root->sequence,m->upcase,name,sizeof(name)-1,dir,file,work,ws,&ino,&info);
 if(rc!=1){rc=rc<0?rc:-ENOENT;goto out;}
 if(info.directory||info.reserved[0]||info.size!=(u64)JOINT_CONTROL_PAGES*EN_B){rc=-EOPNOTSUPP;goto out;}
 for(at=0;at<EN_LEN;){
  size_t n=min_t(size_t,EN_B,EN_LEN-at);
  rc=rntfs_file_read(sb,m->parser,ino,info.sequence,16ULL*EN_B+at,p+at,n,file,EN_B);
  if(rc!=n){rc=rc<0?rc:-EIO;goto out;}at+=n;
 }
 sha256(p,EN_LEN,digest);
 {unsigned int slot=0;while(slot<enrolled_count&&memcmp(digest,en_pin[slot],sizeof(digest)))slot++;
  if(slot==enrolled_count){rc=-EKEYREJECTED;goto out;}}
 rc=en_parse(candidate,p);if(rc)goto out;
 if(candidate->id[2]!=ino||candidate->seq[2]!=info.sequence){rc=-EUCLEAN;goto out;}
 /* Explicit ordinary clean native primary+mirror guards on every admission:
  * this narrower path does not install a recovery handler. */
 for(at=0;at<2;at++){
  rc=rntfs_read_disk(sb,at?candidate->mm:candidate->dm,file,EN_B);
  if(rc||memcmp(file,candidate->guards+at*EN_B,EN_B)){rc=rc?rc:-EOPNOTSUPP;goto out;}
 }
 if(m->profile){rc=-EUCLEAN;goto out;}
 m->profile=candidate;candidate=NULL;rc=0;
 pr_info("NATIVE_ENROLLMENT_LOOKUP ino=%llu seq=%u bytes=%u groups=%u mount_local=1\n",ino,info.sequence,EN_LEN,m->profile->count);
out:
 kvfree(candidate);kvfree(p);kvfree(work);kfree(file);kfree(dir);return rc;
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
    opt->filled_super = true;
	sb->s_flags |= SB_NOATIME;
    if ((opt->redo_coalesce || opt->redo_commit_fence || opt->redo_batch_payload || opt->redo_overlap || opt->redo_borrow || opt->redo_marker_fua) && !opt->redo_async)
        return -EINVAL;
    if (opt->redo_merge && (!opt->redo_async || !opt->redo_overlap || !opt->redo_coalesce))
        return -EINVAL;
    if ((opt->redo_marker_fua || opt->redo_log_bio_enabled) && PAGE_SIZE != RNTFS_SCRATCH)
        return -EOPNOTSUPP;
    if (opt->redo_log_bio_enabled && (!opt->redo_async || !opt->redo_batch_payload || opt->redo_epoch_bundle))
        return -EINVAL;
    if (opt->redo_log_bio_multi && (!opt->redo_log_bio_enabled || !opt->redo_epoch || !opt->group_commit || opt->group_adaptive || BITS_PER_LONG!=64))
        return -EINVAL;
    /* Arena-only experimental redo binary. No old packed or fixed
     * redo mode can reinterpret even a blank arena anchor. Legacy
     * non-redo driver choices unchanged. */
    if (opt->experimental_redo && (!opt->redo_packed || !opt->redo_arena))
        return -EOPNOTSUPP;
    if (opt->redo_arena!=opt->redo_packed || opt->redo_buffered!=opt->redo_arena ||
        ((opt->redo_packed_highwater||opt->redo_packed_fuse)&&!opt->redo_packed) ||
        ((opt->redo_buffered_wide || opt->redo_buffered_max || opt->redo_buffered_full_page) && !opt->redo_buffered))
        return -EINVAL;
    if (opt->redo_arena && (!opt->experimental_redo || !opt->redo_epoch || !opt->redo_async ||
        !opt->redo_commit_fence || !opt->redo_batch_payload ||
        opt->redo_overlap || opt->redo_merge || opt->redo_coalesce || opt->redo_borrow ||
        opt->redo_marker_fua || opt->redo_log_bio_enabled || opt->redo_log_bio_multi ||
        opt->redo_epoch_bundle || opt->redo_epoch_multiowner || opt->redo_epoch_queue ||
        opt->redo_epoch_queue_partial || opt->redo_epoch_queue_adaptive ||
        opt->group_commit || opt->group_adaptive || opt->redo_packed_highwater ||
        opt->redo_packed_fuse || opt->redo_buffered_wide || opt->redo_buffered_max))
        return -EINVAL;
    if (opt->redo_arena && (PAGE_SIZE!=RNTFS_SCRATCH || BITS_PER_LONG!=64 ||
        rntfs_redo_epoch_vector_abi_size()!=sizeof(struct rntfs_epoch_member)))return -EOPNOTSUPP;
    /* A1 uses only default ordered group-certificate publication. v2-only
     * marker BIO guard and borrow counters are not reinterpreted. */
    if (opt->redo_epoch && (!opt->redo_async || opt->redo_marker_fua || opt->redo_borrow))
        return -EINVAL;
    if (opt->redo_epoch_bundle && (!opt->redo_epoch || !opt->redo_batch_payload ||
                                  !(opt->group_commit || opt->group_adaptive)))
        return -EINVAL;
    if (opt->redo_epoch_multiowner && (!opt->redo_epoch || (!opt->group_commit && !opt->group_adaptive)))
        return -EINVAL;
    if ((opt->redo_epoch_queue_partial || opt->redo_epoch_queue_adaptive) && !opt->redo_epoch_queue)
        return -EINVAL;
    if (opt->redo_epoch_queue && (!opt->redo_epoch || !opt->group_commit || opt->group_adaptive))
        return -EINVAL;
    if (opt->redo_epoch_queue && (BITS_PER_LONG != 64 ||
        rntfs_redo_epoch_vector_abi_size() != sizeof(struct rntfs_epoch_member)))
        return -EOPNOTSUPP;
    if (opt->experimental_redo && (sb_rdonly(sb) || opt->experimental_journal ||
        opt->batch_alloc || opt->batch_data || opt->batch_old_data ||
        (!opt->redo_async && (opt->group_commit || opt->group_adaptive)))) {
        return -EINVAL;
    }
	if (((struct rntfs_context *)fc->fs_private)->group_commit &&
	    ((struct rntfs_context *)fc->fs_private)->group_adaptive)
		return -EINVAL;
    if ((opt->batch_alloc || opt->batch_data || opt->batch_old_data) &&
        (sb_rdonly(sb) || !opt->experimental_journal))
        return -EINVAL;
    if ((opt->group_commit || opt->group_adaptive) &&
        (sb_rdonly(sb) || (!opt->experimental_journal && !opt->redo_async))) {
        return -EINVAL;
    }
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
	rc = rntfs_open_recovery(sb, state, bdev_nr_bytes(sb->s_bdev), scratch, RNTFS_SCRATCH);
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
    mount->redo_async = opt->redo_async;
    mount->redo_coalesce = opt->redo_coalesce;
    mount->redo_commit_fence = opt->redo_commit_fence;
    mount->redo_batch_payload = opt->redo_batch_payload;
    mount->redo_overlap = opt->redo_overlap;
    mount->redo_merge = opt->redo_merge;
    mount->redo_borrow = opt->redo_borrow;
    mount->redo_marker_fua = opt->redo_marker_fua;
    mount->redo_log_bio_enabled = opt->redo_log_bio_enabled;
    mount->redo_log_bio_multi = opt->redo_log_bio_multi;
    mount->redo_epoch = opt->redo_epoch;
    mount->redo_packed = opt->redo_packed;
    mount->redo_buffered=opt->redo_buffered;
    mount->redo_arena=opt->redo_arena;
    mount->redo_buffered_wide=opt->redo_buffered_wide;
    mount->redo_buffered_max=opt->redo_buffered_max;
    mount->redo_buffered_full_page=opt->redo_buffered_full_page;
    mutex_init(&mount->buffered_wb_lock);
    atomic64_set(&mount->buffered_calls,0);atomic64_set(&mount->buffered_bytes,0);
    atomic64_set(&mount->buffered_full_new,0);atomic64_set(&mount->buffered_short_fix,0);atomic64_set(&mount->buffered_fill_reads,0);
    mount->redo_packed_highwater = opt->redo_packed_highwater;
    mount->redo_packed_fuse = opt->redo_packed_fuse;
    mount->redo_epoch_bundle = opt->redo_epoch_bundle;
    mount->redo_epoch_multiowner = opt->redo_epoch_multiowner;
    mount->redo_epoch_queue = opt->redo_epoch_queue;
    mount->redo_epoch_queue_partial = opt->redo_epoch_queue_partial;
    mount->redo_epoch_queue_adaptive = opt->redo_epoch_queue_adaptive;
    sema_init(&mount->epoch_tickets, RNTFS_EPOCH_TICKETS);
    INIT_LIST_HEAD(&mount->epoch_ready);
    init_waitqueue_head(&mount->epoch_queue_wait);
    atomic_set(&mount->epoch_active, 0);
    atomic_set(&mount->epoch_max_active, 0);
    atomic64_set(&mount->epoch_ticket_waits, 0);
    init_waitqueue_head(&mount->redo_wait);
	mount->batch_alloc = ((struct rntfs_context *)fc->fs_private)->batch_alloc;
	mount->batch_data = ((struct rntfs_context *)fc->fs_private)->batch_data;
	mount->batch_old_data = ((struct rntfs_context *)fc->fs_private)->batch_old_data;
    mount->group_adaptive = ((struct rntfs_context *)fc->fs_private)->group_adaptive;
    mount->group_commit = ((struct rntfs_context *)fc->fs_private)->group_commit || mount->group_adaptive;
    mutex_init(&mount->group_lock);
    atomic64_set(&mount->group_pairs, 0);
    atomic64_set(&mount->group_attempted, 0);
    atomic64_set(&mount->group_committed, 0);
    atomic64_set(&mount->group_unmerged, 0);
    atomic64_set(&mount->group_solo, 0);
    atomic64_set(&mount->group_adaptive_direct, 0);
    atomic64_set(&mount->group_adaptive_learned, 0);
    atomic64_set(&mount->group_adaptive_hint, 0);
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
	sb->s_xattr = NULL; /* disable raw metadata readers */
	sb->s_fs_info = mount;
    rc=en_native_bind(sb,&root_info);if(rc)goto fail;
	rc = rntfs_setup_journal(sb, mount, fc->fs_private);
	if (rc)
		goto fail;
    rc=swap_mount(sb);if(rc)goto fail;
    rc=typed_buffered_setup(sb);if(rc)goto fail;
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
		mount->typed_ready ? "EXPERIMENTAL typed buffered / single-active MFT handoff" :
		mount->redo_buffered ? "EXPERIMENTAL buffered DATA / durable packed writeback" :
        mount->redo_async ? "EXPERIMENTAL redo DATA asynchronous checkpoint" :
            mount->redo ? "EXPERIMENTAL redo DATA synchronous checkpoint" :
            mount->journal ? "EXPERIMENTAL undo-journal overwrite" :
		mount->experimental_overwrite ? "EXPERIMENTAL overwrite-only" : "read-only",
		(unsigned long long)rntfs_record_count(state));
	return 0;
fail:
	pr_info("rustntfs: mount refused (%d)\n", rc);
    if (mount) {
        rntfs_redo_free_resources(mount);
    }
	sb->s_fs_info = NULL;
	kfree(scratch);
	kfree(state);
	kvfree(table);
	if (mount) {
		kfree(mount->journal);

		kfree(mount->retired);
	}
	if (mount) kvfree(mount->sp_crc);
	if (mount) kvfree(mount->profile);
	kfree(mount);
	return rc;
}

static int rntfs_get_tree(struct fs_context *fc)
{
    struct rntfs_context *opt = fc->fs_private;
    struct super_block *sb;
    const struct rntfs_sb *mnt;
    int rc;
    if ((opt->redo_coalesce || opt->redo_commit_fence || opt->redo_batch_payload || opt->redo_overlap || opt->redo_borrow || opt->redo_marker_fua) && !opt->redo_async)
        return -EINVAL;
    if (opt->redo_merge && (!opt->redo_async || !opt->redo_overlap || !opt->redo_coalesce))
        return -EINVAL;
    if ((opt->redo_marker_fua || opt->redo_log_bio_enabled) && PAGE_SIZE != RNTFS_SCRATCH)
        return -EOPNOTSUPP;
    if (opt->redo_log_bio_enabled && (!opt->redo_async || !opt->redo_batch_payload || opt->redo_epoch_bundle))
        return -EINVAL;
    if (opt->redo_log_bio_multi && (!opt->redo_log_bio_enabled || !opt->redo_epoch || !opt->group_commit || opt->group_adaptive || BITS_PER_LONG!=64))
        return -EINVAL;
    /* Arena-only experimental redo binary. No old packed or fixed
     * redo mode can reinterpret even a blank arena anchor. Legacy
     * non-redo driver choices unchanged. */
    if (opt->experimental_redo && (!opt->redo_packed || !opt->redo_arena))
        return -EOPNOTSUPP;
    if (opt->redo_arena!=opt->redo_packed || opt->redo_buffered!=opt->redo_arena ||
        ((opt->redo_packed_highwater||opt->redo_packed_fuse)&&!opt->redo_packed) ||
        ((opt->redo_buffered_wide || opt->redo_buffered_max || opt->redo_buffered_full_page) && !opt->redo_buffered))
        return -EINVAL;
    if (opt->redo_arena && (!opt->experimental_redo || !opt->redo_epoch || !opt->redo_async ||
        !opt->redo_commit_fence || !opt->redo_batch_payload ||
        opt->redo_overlap || opt->redo_merge || opt->redo_coalesce || opt->redo_borrow ||
        opt->redo_marker_fua || opt->redo_log_bio_enabled || opt->redo_log_bio_multi ||
        opt->redo_epoch_bundle || opt->redo_epoch_multiowner || opt->redo_epoch_queue ||
        opt->redo_epoch_queue_partial || opt->redo_epoch_queue_adaptive ||
        opt->group_commit || opt->group_adaptive || opt->redo_packed_highwater ||
        opt->redo_packed_fuse || opt->redo_buffered_wide || opt->redo_buffered_max))
        return -EINVAL;
    if (opt->redo_arena && (PAGE_SIZE!=RNTFS_SCRATCH || BITS_PER_LONG!=64 ||
        rntfs_redo_epoch_vector_abi_size()!=sizeof(struct rntfs_epoch_member)))return -EOPNOTSUPP;
    /* A1 uses only default ordered group-certificate publication. v2-only
     * marker BIO guard and borrow counters are not reinterpreted. */
    if (opt->redo_epoch && (!opt->redo_async || opt->redo_marker_fua || opt->redo_borrow))
        return -EINVAL;
    if (opt->redo_epoch_bundle && (!opt->redo_epoch || !opt->redo_batch_payload ||
                                  !(opt->group_commit || opt->group_adaptive)))
        return -EINVAL;
    if (opt->redo_epoch_multiowner && (!opt->redo_epoch || (!opt->group_commit && !opt->group_adaptive)))
        return -EINVAL;
    if ((opt->redo_epoch_queue_partial || opt->redo_epoch_queue_adaptive) && !opt->redo_epoch_queue)
        return -EINVAL;
    if (opt->redo_epoch_queue && (!opt->redo_epoch || !opt->group_commit || opt->group_adaptive))
        return -EINVAL;
    if (opt->redo_epoch_queue && (BITS_PER_LONG != 64 ||
        rntfs_redo_epoch_vector_abi_size() != sizeof(struct rntfs_epoch_member)))
        return -EOPNOTSUPP;
    if (!(fc->sb_flags & SB_RDONLY) && !opt->experimental_overwrite)
        return -EROFS;
    if (opt->experimental_redo && ((fc->sb_flags & SB_RDONLY) ||
        opt->experimental_journal || opt->batch_alloc || opt->batch_data ||
        opt->batch_old_data ||
        (!opt->redo_async && (opt->group_commit || opt->group_adaptive))))
        return -EINVAL;
    if (opt->group_commit && opt->group_adaptive)
        return -EINVAL;
    opt->filled_super = false;
    rc = get_tree_bdev(fc, rntfs_fill_super);
    if (rc)
        return rc;
    sb = fc->root->d_sb;
    mnt = sb->s_fs_info;
    /* Existing active SB cannot silently bypass/alter new redo mode,
     * reuse an old undo marker, or rerun initialization on a live volume.
     * get_tree_bdev holds s_umount on success. */
    if ((mnt->redo || opt->experimental_redo) &&
        (((fc->sb_flags ^ sb->s_flags) & SB_RDONLY) ||
         !!mnt->redo != opt->experimental_redo ||
         mnt->redo_async != opt->redo_async ||
         mnt->redo_coalesce != opt->redo_coalesce ||
         mnt->redo_commit_fence != opt->redo_commit_fence ||
         mnt->redo_batch_payload != opt->redo_batch_payload ||
         mnt->redo_overlap != opt->redo_overlap ||
         mnt->redo_merge != opt->redo_merge ||
         mnt->redo_borrow != opt->redo_borrow ||
         mnt->redo_marker_fua != opt->redo_marker_fua ||
         mnt->redo_log_bio_enabled != opt->redo_log_bio_enabled ||
         mnt->redo_log_bio_multi != opt->redo_log_bio_multi ||
         mnt->redo_epoch != opt->redo_epoch ||
         mnt->redo_packed != opt->redo_packed ||
         mnt->redo_buffered != opt->redo_buffered ||
         mnt->redo_arena != opt->redo_arena ||
         mnt->redo_buffered_wide != opt->redo_buffered_wide ||
         mnt->redo_buffered_max != opt->redo_buffered_max ||
         mnt->redo_buffered_full_page != opt->redo_buffered_full_page ||
         mnt->redo_packed_highwater != opt->redo_packed_highwater ||
         mnt->redo_packed_fuse != opt->redo_packed_fuse ||
         mnt->redo_epoch_bundle != opt->redo_epoch_bundle ||
         mnt->redo_epoch_multiowner != opt->redo_epoch_multiowner ||
         mnt->redo_epoch_queue != opt->redo_epoch_queue ||
         mnt->redo_epoch_queue_partial != opt->redo_epoch_queue_partial ||
         mnt->redo_epoch_queue_adaptive != opt->redo_epoch_queue_adaptive ||
         mnt->group_commit != (opt->group_commit || opt->group_adaptive) ||
         mnt->group_adaptive != opt->group_adaptive ||
         !!mnt->journal != opt->experimental_journal ||
         (opt->initialize_redo && !opt->filled_super))) {
        dput(fc->root);
        fc->root = NULL;
        deactivate_locked_super(sb);
        return -EBUSY;
    }
    return 0;
}
static int rntfs_reconfigure(struct fs_context *fc)
{
    return -EOPNOTSUPP;
	/* Never switch a live filesystem between RO and experimental RW. */
	if ((fc->sb_flags_mask & SB_RDONLY) &&
	    ((fc->sb_flags ^ fc->root->d_sb->s_flags) & SB_RDONLY))
		return -EROFS;
	if (((struct rntfs_context *)fc->fs_private)->experimental_overwrite ||
        ((struct rntfs_context *)fc->fs_private)->experimental_redo ||
        ((struct rntfs_context *)fc->fs_private)->redo_coalesce ||
        ((struct rntfs_context *)fc->fs_private)->redo_commit_fence ||
        ((struct rntfs_context *)fc->fs_private)->redo_batch_payload ||
        ((struct rntfs_context *)fc->fs_private)->redo_overlap ||
        ((struct rntfs_context *)fc->fs_private)->redo_merge ||
        ((struct rntfs_context *)fc->fs_private)->redo_borrow ||
        ((struct rntfs_context *)fc->fs_private)->redo_marker_fua ||
        ((struct rntfs_context *)fc->fs_private)->redo_log_bio_enabled ||
        ((struct rntfs_context *)fc->fs_private)->redo_log_bio_multi ||
        ((struct rntfs_context *)fc->fs_private)->redo_epoch ||
        ((struct rntfs_context *)fc->fs_private)->redo_packed ||
        ((struct rntfs_context *)fc->fs_private)->redo_buffered ||
        ((struct rntfs_context *)fc->fs_private)->redo_arena ||
        ((struct rntfs_context *)fc->fs_private)->redo_buffered_wide ||
        ((struct rntfs_context *)fc->fs_private)->redo_buffered_max ||
        ((struct rntfs_context *)fc->fs_private)->redo_buffered_full_page ||
        ((struct rntfs_context *)fc->fs_private)->redo_packed_highwater ||
        ((struct rntfs_context *)fc->fs_private)->redo_packed_fuse ||
        ((struct rntfs_context *)fc->fs_private)->redo_epoch_bundle ||
        ((struct rntfs_context *)fc->fs_private)->redo_epoch_multiowner ||
        ((struct rntfs_context *)fc->fs_private)->redo_epoch_queue ||
        ((struct rntfs_context *)fc->fs_private)->redo_epoch_queue_partial ||
        ((struct rntfs_context *)fc->fs_private)->redo_epoch_queue_adaptive ||
	    ((struct rntfs_context *)fc->fs_private)->batch_data ||
	    ((struct rntfs_context *)fc->fs_private)->batch_old_data ||
	    ((struct rntfs_context *)fc->fs_private)->group_commit ||
        ((struct rntfs_context *)fc->fs_private)->group_adaptive)
		return -EOPNOTSUPP;
	return 0;
}

static int rntfs_parse_param(struct fs_context *fc, struct fs_parameter *p)
{
    if(strcmp(p->key,"experimental_overwrite"))return -ENOPARAM;
	struct rntfs_context *opt = fc->fs_private;
    if (!strcmp(p->key, "experimental_redo_epoch_queue_adaptive")) {
        if (p->type != fs_value_is_flag) return -EINVAL;
        opt->redo_epoch_queue_adaptive = true;
        return 0;
    }
    if (!strcmp(p->key, "experimental_redo_epoch_queue_partial")) {
        if (p->type != fs_value_is_flag) return -EINVAL;
        opt->redo_epoch_queue_partial = true;
        return 0;
    }
    if (!strcmp(p->key, "experimental_redo_epoch_queue")) {
        if (p->type != fs_value_is_flag) return -EINVAL;
        opt->redo_epoch_queue = true;
        return 0;
    }
    if (!strcmp(p->key, "experimental_redo_epoch_bundle")) {
        if(p->type!=fs_value_is_flag)return -EINVAL;
        opt->redo_epoch_bundle=true;
        return 0;
    }
    if (!strcmp(p->key, "experimental_redo_epoch_multiowner")) {
        if(p->type!=fs_value_is_flag)return -EINVAL;
        opt->redo_epoch_multiowner=true;
        return 0;
    }
    if (!strcmp(p->key,"experimental_redo_buffered_arena")){
        if(p->type!=fs_value_is_flag)return -EINVAL;
        opt->redo_arena=true;return 0;
    }
    if (!strcmp(p->key,"experimental_redo_buffered_full_page")){
        if(p->type!=fs_value_is_flag)return -EINVAL;
        opt->redo_buffered_full_page=true;return 0;
    }
    if (!strcmp(p->key,"experimental_redo_buffered_wide")){
        if(p->type!=fs_value_is_flag)return -EINVAL;
        opt->redo_buffered_wide=true;return 0;
    }
    if (!strcmp(p->key,"experimental_redo_buffered_max")){
        if(p->type!=fs_value_is_flag)return -EINVAL;
        opt->redo_buffered_max=true;return 0;
    }
    if (!strcmp(p->key,"experimental_redo_buffered")){
        if(p->type!=fs_value_is_flag)return -EINVAL;
        opt->redo_buffered=true;return 0;
    }
    if (!strcmp(p->key,"experimental_redo_packed_fuse")){
        if(p->type!=fs_value_is_flag)return -EINVAL;
        opt->redo_packed_fuse=true;return 0;
    }
    if (!strcmp(p->key,"experimental_redo_packed_highwater")){
        if(p->type!=fs_value_is_flag)return -EINVAL;
        opt->redo_packed_highwater=true;return 0;
    }
    if (!strcmp(p->key,"experimental_redo_packed")){
        if(p->type!=fs_value_is_flag)return -EINVAL;
        opt->redo_packed=true;return 0;
    }
    if (!strcmp(p->key, "experimental_redo_epoch")) {
        if(p->type!=fs_value_is_flag)return -EINVAL;
        opt->redo_epoch=true;
        return 0;
    }
    if (!strcmp(p->key,"experimental_redo_log_bio_multi")){
        if(p->type!=fs_value_is_flag)return -EINVAL;
        opt->redo_log_bio_multi=true;return 0;
    }
    if (!strcmp(p->key, "experimental_redo_log_bio")) {
        if(p->type!=fs_value_is_flag)return -EINVAL;
        opt->redo_log_bio_enabled=true;
        return 0;
    }
    if (!strcmp(p->key, "experimental_redo_marker_fua")) {
        if (p->type != fs_value_is_flag)
            return -EINVAL;
        opt->redo_marker_fua = true;
        return 0;
    }
    if (!strcmp(p->key, "experimental_redo_borrow_input")) {
        if (p->type != fs_value_is_flag)
            return -EINVAL;
        opt->redo_borrow = true;
        return 0;
    }
    if (!strcmp(p->key, "experimental_redo_merge_checkpoint")) {
        if (p->type != fs_value_is_flag)
            return -EINVAL;
        opt->redo_merge = true;
        return 0;
    }
    if (!strcmp(p->key, "experimental_redo_overlap_checkpoint")) {
        if (p->type != fs_value_is_flag)
            return -EINVAL;
        opt->redo_overlap = true;
        return 0;
    }
    if (!strcmp(p->key, "experimental_redo_batch_payload")) {
        if (p->type != fs_value_is_flag)
            return -EINVAL;
        opt->redo_batch_payload = true;
        return 0;
    }
    if (!strcmp(p->key, "experimental_redo_coalesce_checkpoint") ||
        !strcmp(p->key, "experimental_redo_commit_fence")) {
        if (p->type != fs_value_is_flag)
            return -EINVAL;
        if (!strcmp(p->key, "experimental_redo_coalesce_checkpoint"))
            opt->redo_coalesce = true;
        else
            opt->redo_commit_fence = true;
        return 0;
    }
    if (!strcmp(p->key, "experimental_redo_async") ||
        !strcmp(p->key, "experimental_redo_async_init")) {
        if (p->type != fs_value_is_flag)
            return -EINVAL;
        opt->experimental_overwrite = true;
        opt->experimental_redo = true;
        opt->redo_async = true;
        if (!strcmp(p->key, "experimental_redo_async_init"))
            opt->initialize_redo = true;
        return 0;
    }
    if (!strcmp(p->key, "experimental_redo") || !strcmp(p->key, "experimental_redo_init")) {
        if (p->type != fs_value_is_flag)
            return -EINVAL;
        opt->experimental_overwrite = true;
        opt->experimental_redo = true;
        if (!strcmp(p->key, "experimental_redo_init"))
            opt->initialize_redo = true;
        return 0;
    }
	if (!strcmp(p->key, "experimental_adaptive_group_commit")) {
        if (p->type != fs_value_is_flag)
            return -EINVAL;
        opt->group_adaptive = true;
        return 0;
    }
    if (!strcmp(p->key, "experimental_group_commit")) {
        if (p->type != fs_value_is_flag)
            return -EINVAL;
        opt->group_commit = true;
        return 0;
    }
    if (!strcmp(p->key, "experimental_batch_old_data")) {
		if (p->type != fs_value_is_flag)
			return -EINVAL;
		opt->batch_old_data = true;
		return 0;
	}
	if (!strcmp(p->key, "experimental_batch_data")) {
		if (p->type != fs_value_is_flag)
			return -EINVAL;
		opt->batch_data = true;
		return 0;
	}
	if (!strcmp(p->key, "experimental_batch_alloc")) {
		if (p->type != fs_value_is_flag)
			return -EINVAL;
		opt->batch_alloc = true;
		return 0;
	}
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
	.kill_sb = rntfs_redo_kill_sb,
	.fs_flags = FS_REQUIRES_DEV,
};

static int __init rntfs_init(void) { int err=en_load();return err?err:register_filesystem(&rntfs_type); }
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
