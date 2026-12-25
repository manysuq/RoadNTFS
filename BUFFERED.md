# Experimental raw buffered data-only (separate VM experiment)

**Not journaled, not atomic, no undo/recovery guarantee.** Default remains
read-only and ordinary `experimental_overwrite` stays write-through.
Explicit `experimental_buffered_data` opts into writable existing-data
buffering only on supported **marker-free** volumes. It is rejected with
custom journal/deferred flags, on RO, or when the reserved custom journal
marker exists. Do not mount real important volumes with this prototype.
Primary strict `experimental_deferred_data` on custom-journal volumes is a
separate mode with its existing durable undo guarantees.

## Durability and visibility

The raw-only scatter variant holds at most 128 KiB (32 distinct complete
logical blocks) of one existing, verified, allocated nonresident file,
regardless of spacing. The active heap buffer is one 128 KiB allocation
plus bounded slot arrays; no separate merge/undo buffer in raw mode.
Overlapping writes coalesce, partial slots preserve exact old bytes, and
holes between separately validated allocated clusters are not touched.
No metadata, allocation growth, file creation, unlink, rename, resize or hole
fill is newly supported. No mmap/direct/splice/NOWAIT; no timed background
writeback worker. Close does not force durability.

A read, other inode or 32-slot capacity crossing drains the pending slots via verified
physical full-block buffer-head writes and waits all completions. It
**does not issue a durability flush**. Read-after-write therefore sees
latest accepted data, but the device may persist any submitted subsets
before fsync. Pending in-memory data can be lost on power cut. A failed
raw batch can leave arbitrary torn/partial target bytes; no undo log
or recovery is promised. The fault latch and mapping writeback error
report errors through subsequent access and fsync/syncfs.

Explicit fsync/fdatasync, syncfs, unmount, O_DSYNC/O_SYNC, RWF_DSYNC/RWF_SYNC
or synchronous mount perform durable hardware flush after relevant writes.
Raw buffered mode preserves existing synchronous ordinary overwrite
short-write path for O_SYNC requests. Like Linux, unmount teardown itself
cannot guarantee return of every writeback error; explicitly call fsync or
syncfs to observe it. Shared active superblocks reject mismatched buffering
or synchronous flags; remount cannot silently toggle the mode.

The physical write batch touches only independently validated complete
blocks of the same existing allocated file, waits all results, and retains
buffer-head cache coherence. It may return EIO after arbitrary completion
because buffered writes had been accepted earlier; the old ordinary
synchronous write-through prefix semantics are unchanged. The mode cannot
bypass the reserved custom journal marker.

## Validation

Tests use private regular synthetic images in a QEMU guest. The raw-image
oracle compares every byte outside exact planned physical targets, accepts
old/new mixtures only at unsynced or failed target bytes and requires exact
computed new content after successful durability events. Native NTFS3 RO
reopen independently confirms readable NTFS metadata/files after failure;
no native journal or atomic-write guarantee is asserted. Match buffered
pwrite plus final fsync and O_DSYNC benchmark semantics against stock ntfs3,
not against an artificially weaker fsync cadence.
