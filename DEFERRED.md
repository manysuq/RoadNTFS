# Experimental deferred journal data (VM prototype)

Default mode remains read-only. Existing `experimental_journal` synchronous
transactions keep their original durability behaviour. The additional explicit
mount flag `experimental_deferred_data` is accepted only with
`experimental_journal` (or explicit `experimental_journal_init`) on a writable
supported geometry with a valid custom journal. It does NOT implement native
NTFS $LogFile or make a normal NTFS mount safe during custom recovery. Never
use it on a real important volume. All testing here uses private synthetic
regular-file disks attached to QEMU.

## Semantics

- A mount holds at most **one 128 KiB full-block pending logical data window**
  of an existing allocated nonresident file (two 128 KiB heap buffers for
  active image plus merge/undo workspace, one 4 KiB scratch, bounded plan).
  No file allocation, growth, or hole filling is introduced by this mode.
- Ordinary buffered writes may return after staging, not after durability.
  Close alone does not force commit, and this prototype has no timed/background
  writeback worker. A power cut before window drain can lose acknowledged
  unsynced writes. A successful explicit flush retains the existing checksummed
  undo journal's durable CLEAN guarantee.
- Adjacent/overlapping or gapped requests within the same bounded allocated
  logical union coalesce; all untouched bytes/slack and previously accepted
  overlapping bytes are preserved. An incompatible request, another inode,
  window overflow, read, any supported metadata mutation, fsync/fdatasync,
  syncfs or unmount drains the pending window using the existing Rust physical
  plan and four-barrier data transaction. Reads are flush-before-read, not
  stale pagecache reads.
- O_SYNC/O_DSYNC, RWF_SYNC/RWF_DSYNC and synchronous mounts are never staged:
  drain any pending window and execute the existing synchronous request.
  Active superblocks cannot be shared with a conflicting deferred or
  synchronous-mount flag; no live option switch.
- mmap, splice, direct IO, NOWAIT and unsupported requests remain refused.
  File lengths stay fixed for staged writes. Resident or namespace mutations
  use existing synchronous journal protocol after drain.
- Deferred commit errors are returned by fsync/syncfs or other drain-triggering
  syscall, recorded in mapping writeback error and mount journal failure latch.
  PREPARED failure remains recoverable through explicit journal recovery.
  Synchronous staging RMW-read failure returns error without accepting the
  new request or discarding a prior intact pending window. As elsewhere in
  Linux, kill_sb/unmount teardown cannot itself promise a returned writeback
  error; use fsync/syncfs explicitly to observe durability or error.

## Lifetime and integration

Every pending inode holds one igrab reference. Storage and pending metadata
protected by mount write_lock, no dirty user-visible VFS folios. The shared
`rntfs_drain_locked(mnt, &released)` revalidates the mapping via the existing
Rust transaction before submitting and invalidates affected clean file cache.
It never acquires the pending inode's i_rwsem, avoiding a cross-inode lock
inversion when a different inode's mutation is holding VFS inode locks. The
caller releases detached inode reference after write_lock unlock; write_iter
also drops its inode lock before iput. sync_fs and kill_sb drain/drop before
generic eviction, and put_super frees all heap buffers.

New mapping/namespace allocation, move or resize operations must invoke this
drain API while holding write_lock **before** changing the mapping or journal
metadata and release the returned ref after unlocking. Do not copy/drop
pending state or allow mutation to bypass this ordering. Existing supported
resident overwrite/growth/truncate/create/rename/unlink/mkdir/rmdir paths
all do this and have independent actual VM power-cut tests.

## Expanded metadata integration (index-integrate 3945b3e)

The shared drain runs after early argument/permission checks and scratch
allocation, but before the first metadata prepare/commit. This includes
resident-to-nonresident allocation, existing one-cluster grow and free,
nonresident cross-parent MOVE and INDX-create/resize/rename/unlink fallback.
A same-inode size/mapping change must never rebuild the cached mapping while
pending data still refers to the previous allocation. A successfully drained
window is independently durable even if the following metadata transaction
later fails. Obvious no-op/permission/unsupported mutation guards do not
needlessly drain; later format-specific refusals may follow a completed
drain. Returning EIO from the drain prevents a new transaction.

Shared active superblocks now reject mismatched RO/RW, plain journal vs
nonjournal, strict deferred or raw buffered options, synchronous-mode
changes on staged mounts, and repeated `experimental_journal_init` even if
all other flags match. Exact matching mount modes may share. Initialization
of a newly filled superblock retains its normal marker validation; the
second mount cannot silently bypass it.

Reproduce the expanded actual-guest checks with
`RNTFS_CPUSET=6-7 python scripts/stagingnew-test.py`. The test generates every
writable NTFS image privately in this checkout, uses only disposable QEMU
regular disk images, and never invokes host mount/load. It verifies nine
staged-data/metadata cuts (+5 generations, exact whole-image normalized
oracle, native ntfs3 RO reopen), an actual injected target EIO that prevents
grow and recovers old data exactly, no-op/permission/unsupported refusals
that keep the image byte-identical, and dual-mount mode isolation (16
conflicting requests refused, five matching shared mounts accepted, exact
complete raw images). No native Windows or real volume compatibility is
claimed.
