# Experimental truncate-to-zero / one-cluster deallocation

Separate local Rust kernel prototype following [ALLOCATION.md](ALLOCATION.md)
and [GROW_ONE.md](GROW_ONE.md). Still read-only by default; mutation requires
explicit experimental_journal and private prepared image. Not native NTFS
$LogFile, not production, no Windows chkdsk compatibility claim. Never use
native NTFS or an older module for pending custom-journal recovery.

## Supported operation

ftruncate(fd, 0) and open(O_TRUNC) on supported ordinary singly-linked
nonresident file with exactly one 4 KiB initialized allocated DATA run,
size 1..4096. Same strict SI/FN/unnamed DATA only, no attr list, named streams,
sparse/compressed/reparse/extension/multiple links, ASCII FN, supported
resident I30 parent, 1 KiB FILE records. Full old ownership scan, matching
active MFT bitmap, existing data bit set and exact single owner; exclusive
volume bitmap block owner and all three touched MFT blocks exclusively
record0 unnamed DATA. Unsafe metadata refuses before any writes.

Create empty resident DATA preserving the attribute instance and verified
record tail, size/allocated size/initialized size zero; update SI times,
duplicated FN and parent I30 sizes/times, recalculate USA, clear precisely
one volume bitmap bit. **Do not wipe the physical data**, no secure erase.
Later allocation initializes all bytes and zeros unused data/gaps, so
ordinary file access cannot reveal old freed bytes. Current one-cluster
deallocation is a bounded action, not an arbitrary extent free or unlink.

VFS holds inode and mount write locks, preallocates data and new resident
cache before committing, invalidates file folios, re-reads verified
committed empty mapping and only then publishes resident memory + i_size=0
+ i_blocks=0. Existing open FD observes same inode and becomes resident,
can subsequently re-promote (same LCN if chosen again). No unsafe page
writeback or mmap/splice support. On commit/refresh error latch mount
write/read access until remount/recovery.

## Custom journal order

V3 kind 13, five distinct aligned targets:
[dirty MFT3 block, target MFT block, parent MFT block, volume bitmap block,
**immutable physical data witness**]. Header parent number and sequence;
argument/write offset/write length all zero. LCN derived from the fifth
target then independently validated against old file record/run and OLD
overlay ownership. Full old/new images and CRCs; fifth old/new picture
must be identical and live witness must exactly equal both. The witness
is logged for validation only and **never written** to its live cluster.

1. Log old/new, flush, publish PREPARED and flush.
2. Dirty block then flush.
3. Target mapping removal and parent update, flush.
4. Clear native volume allocation bit, flush.
5. COMMITTED flush, prior dirty restore flush, CLEAN flush.

PREPARED undo first durably re-reserves the old bitmap bit, then restores
old target mapping and parent key and flushes before dirty/CLEAN. Thus no
old mapping is restored before allocation is reserved; no bit is cleared
before the old mapping is removed. Repeated recovery idempotent while
PREPARED. COMMITTED requires exact new metadata/bitmap and untouched
data witness, only clears dirty and CLEAN. Recovery verifies all old/new
CRC and exact old/new current-byte mixtures, independent placement, old
full MFT/volume bitmap ownership with overlay, deterministic mutation
reconstruction and exact immutable witness *before any replay write*.
CRC is integrity, not authentication. Unexpected data changes or unsupported
layout fail closed, not fallback to an older clean slot. Mount marked dirty
during intermediates; never use native mount before custom recovery.

## Verified testing

Unprivileged isolated guest workflow, Arch Linux 7.3.8, QEMU TCG, newly
independent stock ntfs3 prepared 64 MiB image, class-7 promotion:
```
RNTFS_CPUSET=8-9 python3 -u scripts/free-one-test.py
rustc --test --edition=2021 -C overflow-checks=yes parser.rs -o tmp/free-native-tests
tmp/free-native-tests --test-threads=2
```
Four physical guest smoke cases:
- ftruncate(fd,0), same inode/FD and st_blocks=0, exact empty DATA;
- same FD writes resident data, re-promotes, independently verifies
  exactly the previous freed LCN reused, initialized gap/slack zeros;
- second descriptor O_TRUNC again; same inode and old FD empty;
- write error deliberately armed for live witness sector in blkdebug,
  **no witness write**, transaction succeeds, physical old bytes unchanged.

Each clean scenario Rust reopen and stock ntfs3 RO remount, independent
ntfscat, ntfsfix -n, raw MFT/FN/I30, entire native volume bitmap and
physical data comparison. Native statfs 15408→15409 (one cluster), then
reallocation restores free count. This branch's Rust statfs currently
simple_statfs (not a native free-count implementation); native check is
independent of the mutator. Rust host model 37/37, including before/after/
torn writes and flushes, repeated recovery cuts, no live witness writes,
changed actual witness and dishonest new witness rejected. Actual QEMU
tests simulate controlled abrupt guest failure, not physical hardware
power-loss and not Windows NTFS conformance.

Fresh full QEMU suite: eight actual failure write stages (PREPARED,
dirty, target, parent, bitmap, COMMITTED, dirty-clear and CLEAN), one
interrupted rollback after durable re-reservation, exact normalized
whole-volume rollback/finalization, native verified contents.
Three corrupt data/bitmap log or live witness pictures (valid rebuilt CRCs
where applicable), three pending MFT crosslinks and five preflight
ownership/bitmap corruptions all refused byte-identically.
See [results/free-one-suite-checks.txt](results/free-one-suite-checks.txt)
and [results/free-one-model-tests.txt](results/free-one-model-tests.txt).
