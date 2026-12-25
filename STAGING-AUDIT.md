# Combined staging call-site and lock audit

Integration base: `53e9294` (combined readspan, global ownership audit,
statfs, timestamps, index growth/rename, bounded allocation/release/unlink,
same/cross-parent links). Prior stable staging and optional raw scatter
experiments are retained; their isolated benchmark evidence is not claimed to
be a new full-combined performance measurement. Default capacity32 and strict
journal format/durability remain unchanged.

## Mutation serialization

All staged state is protected by `mnt->write_lock`. The single drain helper
never reacquires the pending inode's `i_rwsem`. A held `igrab` protects its
`i_private`, mapping and pagecache until the old window is detached. Each
caller passes one `struct inode **released` through the entire lock-held
operation and calls `iput` after releasing the mount lock; `write_iter` also
drops the inode lock first. A drain of an already empty window is a no-op (or
latched EIO); no new pending window can appear while a metadata mutation
retains that lock. Never drain while already holding an invalidate lock, since
the pending inode can be the same mapping.

| Path | Drain placement / retained semantics |
|---|---|
| `rntfs_write_iter` ordinary nonresident | Stage only supported non-synchronous data overwrites. O_SYNC/O_DSYNC drains before partial RMW then follows original synchronous path. Raw failed/unsynced writes retain original no-undo semantics. |
| `rntfs_write_iter` resident | After early checks and scratch allocation, before `rntfs_resident_prepare`. |
| `rntfs_alloc_locked`, `rntfs_grow_one_locked`, `rntfs_grow_two_locked` | After geometry/size/no-op validation and all transaction buffers, before alloc/grow/two prepare. Existing ordered commit and mapping refresh unchanged; pending inode released after unlock. |
| `rntfs_resize_mapped_locked`, `rntfs_grow_many_locked` | Same before mapped/many prepare. Validation uses old allocated mappings only after pending writes have committed; refresh resets cached ownership verification. |
| `rntfs_free_one_locked`, `rntfs_free_many_locked`, `rntfs_tail_locked` | Before free/tail prepare and before cache invalidation; old immutable witnesses now contain any staged data already committed. No pending state survives mapping change. |
| `rntfs_resize_locked` resident branch | Before resize prepare, thus before normal commit and indexed/duplicate separator fallback. Dispatch retains new no-op checks and allocation ceiling. |
| `rntfs_set_times_locked` | After explicit timestamp conversion/mask/permission checks and scratch allocation, before `rntfs_times_change`. `rntfs_file_setattr` passes detached reference to either size or time operation. |
| `rntfs_create_entry` | Once before the first create prepare, after permission/mode/parent guards and initial buffers. Covers all subsequent serialized retries: resident I30 promotion, INDX create/mkdir, direct leaf split, root promotion, deep split and final create. |
| `rntfs_namespace_edit` closed nonresident unlink | After open/nlink/geometry guards and allocation of new dedicated buffers, before filemap invalidate lock and `rntfs_unlink_many`. Pending stage's own igrab does not count as an open file handle. No separate truncate; staged prior bytes are committed before native allocation/name retirement. |
| `rntfs_namespace_edit` ordinary | One drain before first move/name-change FFI, covers MOVE, unlink/rmdir, indexed directory/file mutations, cross-leaf and separator rename fallback. |
| `rntfs_hardlink_edit` same/cross-parent | After resident/single-or-double-link permission and geometry guards, before hardlink-change FFI for both add and remove. Pending data may be in another inode; resident link target cannot have a staged nonresident map. |
| `rntfs_read_iter`, file `fsync`, `sync_fs`, `kill_sb` | Staged visibility/durability triggers; drain under mount mutex, release detached inode outside it, raw hardware flush only when promised. Parent readspan/RO/pagecache paths unaffected in non-staged modes. |

Obvious early mode/permission/no-op refusals do not needlessly drain. A later
format-specific/ownership refusal may follow an already completed previous
window, which is independently durable. Any actual drain EIO prevents the
subsequent metadata transaction; never continue using a failed window.
New operations must follow the same prepare/commit ordering, even if they
perform multiple structural transactions before retrying the original request.

## Test entry points

Existing proof commands: `scripts/deferred-test.py`, `scripts/buffered-test.py`,
`scripts/deferred-meta-test.py`, `scripts/stagingnew-test.py`,
`scripts/scatterwide-test.py` and normal `make test`/RW/journal/readstress.
On the new combined branch, open nonresident unlink is an early EBUSY while a
closed single-owner supported allocation can be removed; the early-refusal
fixture checks EBUSY with byte-identical image, rather than assuming all
nonresident unlink remains unsupported.

New `scripts/stagingplus-test.py` uses actual abrupt cut after a staged-data
commit plus each newly supported metadata operation. Independent preexisting
raw oracles now optionally inspect the authenticated previous COMMITTED slot
when the latest header is CLEAN; their ordinary failure-sweep defaults are
unchanged. For mapping changes it constructs a private independent view of
already committed staged bytes; exact final normalized raw image, metadata
and native RO reopen must match. Structural I30 tests inject the first write
of the following transaction after the staged data and first committed
structure, so an independent old/new structure oracle checks exact external
raw bytes and validates the no-new-name state. All writable files are private
synthetic QEMU regular-image clones; no physical host disks/modules/mounts.

## Observed combined regression (base 53e9294)

Kbuild succeeded without compiler warnings. Actual tests: 91 Rust parser tests
passed, 2 existing ignored; RO native/synthetic checks, default32 raw, strict
deferred data, 8 earlier staged metadata actions plus concurrent reader/writer/
metadata stress, 9 expanded staged actions and active-mode/no-op/error guards,
and 24 optional 64/128 raw/sorted expanded cases including true sparse and
native-created fragmented allocation all passed.

The full `STAGINGPLUS_SUITE` passed 22 new actual-guest cases: six same-inode
allocation/grow/resize/release/closed-unlink (19/20/21/29/30/35), actual prior
data-target EIO before closed unlink with exact old recovery, same-inode
explicit timestamps26, same/cross-parent links33/34/39/40, indexed directory
and cross-leaf mutations22/23/24/25 and separator resize/rename27/28, plus
first committed structural transaction then actual following-write EIO for
17/18/31/32 at ordinals21/24/21/27 respectively. Structural checks authenticated
the prior COMMITTED header CRC and each independent reconstructed old/new
block CRC, exact normalized image bytes, native RO and absence of the
unpublished new name. Every original synthetic seed remained unchanged.
See `evidence/staging-full/combined-regression.txt` for exact recorded outcome
lines. These are isolated synthetic Linux guest tests, not validation of a
production NTFS driver or real-volume/Windows compatibility.

Additional targeted allocation group repeated cleanly, including the new
multi-cluster equal-size truncate, both-omitted times, unsupported nonresident
hardlink, out-of-bounds truncate and open unlink: exact entire image identity
after a pending window and abrupt cut. Ordinary RW, data journal, fragmented
journal, readstress and compression suites passed.

One fresh paired read-only benchmark (60 samples) and one paired combined raw
benchmark (225 samples) also passed all exact checks. The current combined
source has approximately 1.99x cold sequential read, 3.49x cold / 4.65x warm
listing, and 1.46x cold small-file read versus native; warm stat/small and some
random workloads remain slightly slower. Combined raw128 won five of nine
matched median data-overwrite workloads in this single boot (small partial,
O_DSYNC, unique random128, long partial and repeated random); other native
workloads remain faster. These are one-boot observations, not the 3-boot
isolated experiments; all samples and losses retained in
`evidence/staging-full/current-*bench*`.
