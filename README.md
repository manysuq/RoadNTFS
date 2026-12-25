# rustntfs — experimental in-kernel Rust NTFS reader

A real Linux filesystem module, **read-only by default**, with a separate
opt-in overwrite-only experiment. Not FUSE and not a replacement
for the production ntfs3 driver. Built and tested on Arch Linux,
kernel 7.3.8-arch1-1, Rust 1.100.1, GCC 16.2.1, x86-64.
The test workflow never loads this module into the host kernel.

## Design

- `parser.rs`: no_std Rust for NTFS 3.1 volume geometry, MFT records, USA
  fixups, attribute parsing, nonresident runlists, resident data, sparse
  extents, explicit initialization boundaries and volume-provided Unicode
  `$UpCase` case folding. Checked offsets and fixed upper bounds; no
  dynamic Rust allocations or panicking index operations in the kernel.
- Real `$I30` directory root/index-allocation/bitmap traversal. Indexed
  lookup follows matching ranges, including adjacent equal folded
  separators, then checks the target MFT sequence and live FILE_NAME.
  Read-only VFS directory iteration uses resumable offsets and bounded
  immutable packed per-mount I30 snapshots (4096 entries/1 MiB name arena, 4 MiB mount budget); journal/RW namespaces do not cache
  mutable directory snapshots. Exact live MFT target/sequence checks
  remain. Bounded contiguous MFT prefetch and exact volume-UpCase ASCII
  fast paths improve cold lookups.
- `vfs.c`: external module glue for superblocks, dentries, inodes,
  folios, mmap, and block I/O. Data mapping parsed once per open inode;
  Linux page cache and directly mapped asynchronous BIOs into locked
  folios, batch up to 512 KiB with a per-file sequential readahead window.
  Immutable nonresident uncompressed RO mappings permit 64 KiB folios.
  Completion/unload drains and real read fault tests cover the lifetime.
  Sparse, cross-extent, resident and EOF cases retain the checked fallback. The parser/VFS boundary uses narrow
  synchronous FFI. Requires the matching Linux headers with Rust enabled.
- RW requires the explicit experimental_overwrite mount flag. The normal
  path is read-only. Reconfigure cannot toggle mode; dirty volumes are refused.
  Bounded resident file creation, extending write, grow/shrink and truncate
  exist only in custom journal mode. Bounded same-directory rename and
  closed resident-file unlink, bounded mkdir/rmdir and nested directories
  are also available there.
- On the experimental path, the Rust verifier proves a plain fully
  initialized nonresident file's physical mapping, checks every active
  MFT record for crosslinks and verifies NTFS allocation bitmap bits.
  Writes are through synchronous block buffers with a flush per syscall;
  Linux clean pagecache mappings are invalidated before the write.

## Build and test

On the tested Arch environment (shell as normal user, **no sudo**), from
this checkout:

```sh
make -j2
RNTFS_CPUSET=0-3 make test
RNTFS_CPUSET=0-3 make bench
RNTFS_CPUSET=0-3 make rw-test
RNTFS_CPUSET=0-3 make journal-test
RNTFS_CPUSET=0-3 make resident-test
RNTFS_CPUSET=0-3 make create-test
RNTFS_CPUSET=0-3 make resize-test
RNTFS_CPUSET=0-3 make nameedit-test
RNTFS_CPUSET=0-3 make diredit-test
RNTFS_CPUSET=0-3 make moveedit-test

RNTFS_CPUSET=0-3 make index-create-test
RNTFS_CPUSET=0-3 make index-resize-test
RNTFS_CPUSET=0-3 make index-name-test
RNTFS_CPUSET=0-3 make readstress
```

Omit `RNTFS_CPUSET` if pinning is not wanted. Prerequisites: matching
kernel image/headers (CONFIG_RUST=y, CONFIG_MODULES=y), matching system
`/usr/bin/rustc`, GCC, binutils, Python 3, QEMU, cpio, gzip, mkntfs/ntfscp/ntfscluster/ntfscat
(ntfs-3g tools), stock ntfs3 module, and coreutils. On other distributions,
set `RNTFS_KERNEL_IMAGE` to the image matching the running kernel and
ensure virtio-blk/devtmpfs support is built into that image. Not tested on
other kernel versions or architectures.

Tests generate new **regular files** under this checkout's ignored
`images/` directory, using mkntfs/ntfscp and the independent stock ntfs3
driver in a disposable QEMU guest. The stock native driver creates the seed. The overwrite and fault
tests write only fresh temporary regular-file clones; originals and
unsupported-write clones are independently checksummed. The guest runs
with no networking, no host shares, no PCI pass-through, no host block
devices. All RO test/benchmark drives are readonly and checksummed before/after.
Writable clones live in private temporary guest directories and the entire
Rust-written image is checked byte-for-byte against an independently
computed expected image. The wrapper rejects root,
symlinked directories and non-private/non-regular image paths. Logs
are saved to ignored `tmp/`. Run in a fresh checkout if partial fixture
creation failed; never substitute a real partition. **Do not insmod or
mount this experimental module on the host.**

Native NTFS LZNT1 compressed ordinary data, bounded attribute-list split
DATA (including compressed), nonresident I30 bitmap and split MFT bootstrap
are supported on RO paths; real independent stock QEMU fixtures PASS.
Listed MFT/root volumes and non-512-byte BPB sectors explicitly refuse
experimental RW. Read-only 1024/2048/4096-byte logical sectors, listed
directories and validated relative Microsoft symlinks are
verified with native fixtures. See COMPRESSION.md, ATTRLIST.md, I30BITMAP.md,
MFTLIST.md, SECTORS.md, DIRLIST.md, REPARSE.md and scripts/*-test.py. Directory
snapshot cache falls back to full list resolution when needed.
Read-only virtual NTFS DOS flags and validated raw legacy/modern Windows
security descriptors are exposed with the explicit limits in SECURITY_METADATA.md.
RO directory B-tree block sizes through 64KiB use bounded graduated workspace;
see INDEX_GEOMETRY.md for native comparisons and mutable-mount refusals.
RO initialized MFT count is independent of the original strict writer limit;
see MFT_COUNT.md for the real 70,000-file native verification.

The compressed synthetic true-sparse fixture in `tests/fixtures/` is
independent of user data and prior checkouts. Its 32 MiB NTFS volume
contains a 4 MiB sparse.bin with four allocated 4 KiB clusters separated
by 255-cluster holes. Uncompressed SHA256:
`bc860c693cb558a70a35000a6255454e843f4c65359416c559221dbe6db710c7`.

## Verified result

Fresh source-only reproduction, 2026-12-25:

- Real external rust_ntfs.ko linked via Kbuild and loaded in an isolated
  Linux VM. No kernel panic/warning during successful guest runs.
- Twenty-eight Rust parser, namespace and journal/metadata tests passed with overflow checks enabled, including
  thousands of deterministic malformed metadata/index inputs, true
  sparse holes, fragments, checked USA fixup, all 180 indexed names
  and their uppercase spellings, nested Unicode, corrupted INDX,
  deliberately unallocated bitmap bits and physically crosslinked files.
- Real guest `ls`, `cat`, `sha256sum`, cross-cluster reads and EOF,
  Unicode lookup, refusal of RW mount/create/open-for-write/remount,
  clean unmount and unload. Deliberately damaged boot/MFT USA/runlist
  and dirty volume returned EINVAL/EIO/EIO/EUCLEAN. All SHA256 matched
  expected contents; volume image hashes unchanged.
- Stock ntfs3 and rustntfs both mounted read-only in a second identical
  QEMU environment: identical payload hashes for bench.bin,
  fragment.bin, nested Unicode data, non-ASCII names and sparse.bin.
  Guest checked real sparse-hole zeros and readonly mmap.
- Source-only fresh test and benchmark wrappers both pass.

### Same-guest benchmark against in-tree ntfs3

i5-12400F host, 2 virtual CPUs, 768 MiB QEMU TCG guest, both drivers
loaded in the same VM; identical cloned synthetic volumes, raw cache=none.
Three repeats per driver/workload, alternating order; cold means **guest**
cache dropped, warm means immediate repeat. Not a real hardware/disk
throughput benchmark. Host background load and TCG may influence times.
All sample checksums agree. Median elapsed time, lower is better:

| Workload | rustntfs cold (ms) | ntfs3 cold (ms) | rustntfs warm (ms) | ntfs3 warm (ms) |
|---|---:|---:|---:|---:|
| Sequential read 64 MiB | 40.68 | 80.42 | 17.58 | 20.27 |
| Random aligned 4 KiB × 2,048 | 336.78 | 329.96 | 4.32 | 4.59 |
| List 180-entry directory × 10 | 3.75 | 12.36 | 0.63 | 2.99 |
| stat 180 files | 7.15 | 7.53 | 0.90 | 0.89 |
| Open/read/close 180 small files | 10.98 | 15.89 | 1.77 | 1.73 |

Latest integrated cold sequential ~1573 MiB/s versus ~796 MiB/s
(stock ntfs3), almost 2x in this VM; four of five cold workloads ahead,
random ~2% slower. Warm stat/small nearly equal. Cold listing benefits
from an immutable snapshot, enabled only for RO; data integrity checks
are unchanged. Genuine queue/folio/read-ahead optimization, not a
mock or chosen subset of operations. Multiple independently measured
baseline/optimization trials are retained in results/readperf and
results/largefolio (READPERF.md and LARGEFOLIO.md); actual integrated
60 samples are `results/bench-main-largefolio.csv`.
Original RO benchmark ~285 MiB/s retained in bench-fresh.csv, 512 KiB
synchronous stage ~433 MiB/s in bench-direct512.csv. No physical disk
throughput or universal superiority claim.

## Scope and known limitations

This is a proof of concept for supported **clean, plain NTFS 3.1**
volumes. It supports 512-byte logical sectors, power-of-two 512–65536-byte
clusters, up to 4096-byte file/index records, 32 extents per mapping,
up to 65,536 MFT records, up to eight index levels and 8192 index blocks
with resident bitmap. It supports bounded ordinary/compressed DATA attribute-list extensions,
nonresident I30 bitmap and split MFT read bootstrap; does not support
all attribute-list/extension layouts or encrypted data, compressed writes,
reparse points, arbitrary
case-sensitive NTFS namespaces, journal replay, complete Windows
security descriptors/ACL, alternate data streams, accurate physical
allocation counts, real file timestamps/ownership, or all legal volume
layouts. Unimplemented formats return errors where recognized.
Directory-only/full-volume consistency is not certified: lookup does
not scrub all unvisited branches. No kernel sanitizers, memory
allocation fault-injection, concurrent filesystem stress suite or Windows chkdsk
verification have been performed. There is no claim of production safety.

## Experimental existing-data overwrite

The opt-in mount option is **experimental_overwrite**. Do not mount real
volumes with it. The only supported write is a synchronous byte-offset overwrite,
from 1 byte up to a 128 KiB effective aligned span, of existing initialized allocated data in an
ordinary, uncompressed, unencrypted, nonresident user file,
at most 1 GiB. Every requested byte must be initialized and every touched
physical 4 KiB block must already be allocated. Existing allocated ranges
in sparse files and the final incomplete allocated block are supported;
any request touching an unallocated hole is refused entirely before I/O.
Partial blocks are read/modified/written, preserving other bytes and slack.
No append, extend, shrink, resident write (except explicit journal mode below), metadata change,
O_DIRECT, shared writable mmap, named stream write, create or delete (except bounded journal mode below).
Attribute-list layout on the volume prevents the conservative ownership
audit. Before first write per inode, Rust scans all initialized active
MFT records, including extension records, refuses any attribute list,
checks all physical runs for overlap with the target and checks all
target clusters against the volume allocation bitmap. Writes to boot/
MFT/system data, sparse hole allocation and unsupported layouts are refused. The audit
is not a full consistency checker.

The write-through C glue takes an inode lock and mount-wide writer mutex,
invalidates affected clean file pages/mappings (pinned pages may cause a
pre-I/O refusal), copies only verified kernel buffers through cached block
heads (read-modify-write for partial blocks), waits for completion and
issues a device flush. User data is copied before cache lock acquisition
to avoid self-mmap deadlock. Invalid user buffers fail before any data I/O. Any I/O/flush failure
latches writes off and reports failure; a completed durable prefix can be
reported as a short write. No NTFS metadata, timestamps or journaling are
changed. The prototype deliberately does *not* guarantee atomic
multi-sector writes or recovery of torn user data after a power loss.

`make rw-test` verifies actual write/read/cache coherence, private mmap,
reopen, refusal cases, sparse allocated-cluster writes/hole refusal, incomplete
final block write, fragmented allocation overwrite,
native ntfs3 remount of the Rust-written disk and independently
calculated hashes. The independent Python checker obtains physical
mapping pairs with ntfscluster and actual contents with ntfscat, computes
expected payloads and reconstructs the full expected raw image. In a
fresh reproduction every byte of the 256 MiB Rust image matched,
including unchanged MFT/bitmap/journal. Independent whole-image proof
also passes for the sparse and odd-sized file volumes, including holes
and unmodified trailing slack. QEMU blkdebug additionally
injects a real device write EIO: write and fsync fail, subsequent writes
are refused, cached read returns original data, and the fault image
hash is unchanged on unmount/unload. A second injection fails the second
4 KiB block of an 8 KiB request: the syscall returns the durable first
4 KiB, the suffix remains original, and the complete raw image differs
only in the expected successful prefix. Two concurrent writers on each
driver perform 64 byte-offset writes and immediate verification on a
single inode; full raw-image proof passes.

### Experimental overwrite benchmark

Same guest, identical writable seed clones, three alternating repeats,
O_DSYNC on both, explicit fsync after each workload, verified payloads.
Median times (fresh reproduction):

| Workload | rustntfs (ms) | stock ntfs3 (ms) |
|---|---:|---:|
| Sequential 4 MiB (32 × 128 KiB) | 155.49 | 151.64 |
| Random 512 KiB (128 × 4 KiB) | 404.46 | 497.43 |

This is ~25.7 vs ~26.4 MiB/s and ~316 vs ~257 synchronous IOPS. Native
latency varies with host load and flush behavior; measurements are not
filesystem-wide performance rankings. The Rust prototype
does not update metadata, and does not provide equivalent full NTFS write
semantics. No claim of general performance superiority. See
`results/overwrite-v2-bench.csv`; earlier result retained in overwrite-bench.csv.

## Experimental undo-journal mode

For a **specially prepared disposable image** with the reserved ordinary
file `.rustntfs-journal` (exactly 256 KiB, one contiguous initialized
allocated run; ownership and NTFS allocation bitmap verified), the
explicit `experimental_journal_init` option may initialize zero headers
once. Subsequent mounts use `experimental_journal`. The journal file is
hidden from this mode, ordinary RO/overwrite modes refuse the reserved
name, and mmap/splice are disabled in this first journal phase.

This is a non-native experimental **undo log, not NTFS $LogFile**.
Each transaction prewrites old blocks and flushes, publishes an
alternating CRC32C-checked PREPARED generation header and flushes,
writes new payload blocks and flushes, then publishes a CLEAN
generation header and flushes. Recovery validates the volume serial,
journal location, target MFT sequence, independent live allocation
mapping and all old payload CRCs before restoring any old block.
Rollback is idempotent while PREPARED remains durable.
Failed transaction returns EIO with a mount-wide failure latch; no
subsequent read/write through journal mode until recovery. Successful ordinary-data transactions do not modify any NTFS metadata.
Do not mount an interrupted custom journal volume with stock ntfs3,
ntfs-3g or Windows before explicit recovery.

`make journal-test` used actual QEMU file-backed block devices and the
stock ntfscp-created journal file. Successful commit/read/reopen/native
read matched expected raw image bytes outside the reserved journal.
Three separate real QEMU blkdebug failures (PREPARED header, third
target block, CLEAN commit header) and a rollback I/O failure interrupted
the guest. The wrapper killed only its own QEMU process after the
pending failure marker, without guest sync/umount, then booted a
separate recovery guest. All recoveries succeeded; independent parser
checked header states, every byte outside the journal region matched the
expected clean image, and stock ntfs3 remount read exact original data.
Original seed image hashes unchanged. Pure-Rust tests additionally
exercise 36 transaction cut/tear scenarios and 18 interrupted recovery
scenarios, tampered payload and invalid target/identity refusals.
Actual physical power loss and native NTFS journal compatibility are
not claimed. See `results/journal-suite-checks.txt`.

### Resident metadata overwrite with dirty-marker transaction

Journal v2 adds a separate resident same-length overwrite path. An ordinary
plain resident data value may be changed only if its live MFT record lies
within a single verified 4 KiB MFT block, distinct from the block containing
the journal anchor record, root and NTFS volume flags record. No file
growth or allocation. Rust decodes and validates USA, preserves other
attributes and all neighboring MFT records, adjusts only the requested
resident bytes, and serializes USA with a fresh marker.

The resident protocol is PREPARED → flush NTFS volume dirty flag →
flush target MFT block → COMMITTED → restore original clean volume
flag block → CLEAN, each publish/order boundary durable. Recovery of
PREPARED restores the original target before clearing dirty; COMMITTED
verifies the new target CRC and only finalizes dirty flag. Explicit
journal recovery can defer the normal dirty check, but validates the
original MFT/volume record structure, exact allowed raw byte differences,
physical plan, old images and new target CRC before I/O, and verifies
a clean volume + reserved journal ownership before exposing a mount.

`make resident-test` used an independent Python raw MFT/USA oracle and
real QEMU block faults at: dirty flag write, target record write,
COMMITTED header, clearing dirty flag and CLEAN header, plus rollback
I/O failure. The harness abruptly killed each own VM without guest
unmount/sync. Independent oracle confirmed native NTFS dirty flag while
pending (ntfsinfo without force refused dirty volumes), exact expected
raw image on every pending/finalized transition, restored old resident
data for PREPARED failures and preserved the committed new data for
COMMITTED failures. Each recovered volume was mounted with stock ntfs3,
which returned exact expected payload/size. Original images unchanged.
The pure protocol additionally checks 51 metadata cut/tear scenarios and
a tampered committed target CRC. No native $LogFile interop or physical
power-loss guarantee. See `results/resident-suite-checks.txt`.

### Bounded empty resident file creation

The journal mode now supports creation inside an existing ordinary
resident leaf I30 directory (not root) using a **free initialized MFT
record** and an existing nonresident MFT allocation bitmap. No MFT,
directory-index or cluster allocation/growth is performed. Strictly
ASCII Win32-safe names of up to 32 bytes, no replacement, no casefolded
duplicates, synthetic 0644 file mode (other modes refused). Only parent
72-byte standard-information records with existing nonzero security ID;
this prototype reuses that ID, not full Windows ACL inheritance.
Journal anchor, mutable directory, target, dirty flag and bitmap blocks
must be physically distinct. Layout collisions return an error.

Four metadata blocks are logged with both old and new full images:
dirty marker, target MFT block, MFT bitmap block and parent resident
index block. Rust builds a valid empty resident FILE record and sorted
FILE_NAME key, modifies exactly one verified free MFT bitmap bit,
resizes the resident I30 attribute within existing MFT space, and seals
USA for both records. During recovery the stored new operation is
independently reconstructed from the old blocks, new record name/time,
parent sequence/security and bitmap and compared byte-for-byte; current
blocks must be old/new mixtures. PREPARED rollback and COMMITTED
finalization follow the existing dirty-marker protocol.

`make create-test` used native ntfs3 to prepare the sandbox and free
initialized MFT slots, then created files in reverse alphabetical order,
verified empty files, case-insensitive lookup, duplicate/invalid/root
and permission refusals. Stock ntfs3 remounted and read the exact
directory/files. Actual QEMU failures at bitmap, parent, COMMITTED,
dirty-clear and CLEAN header, plus rollback interruption and abrupt
VM cuts, recovered in a separate guest. Independent Python raw MFT,
USA, I30 key/order, bitmap single-bit and dirty-marker oracle validated
the operation, and the complete expected raw volume outside journal
matched after each recovery/finalization. 75 pure protocol cut/tear
scenarios also passed. No source volumes modified. See
`results/create-suite-checks.txt`.

Creation produces an empty resident file. Its bounded growth/resize is
supported by the journal path below. Bounded rename/unlink is described
below. MFT/index growth and general extent allocation are still unsupported;
incorrect layouts fail closed.

### Bounded resident write extension / truncate

A singly-linked ordinary resident file in an existing resident leaf I30
parent may grow/shrink or be written beyond EOF up to a 512-byte final
resident size **subject to available MFT record slack**. Extension writes
zero-initialize gaps; ftruncate growth zero-initializes tail, shrink and
O_TRUNC remove old data. No nonresident conversion or cluster allocation.
Custom journal v3 records new size and write range in the header and
logs three old/new metadata blocks (dirty marker, target MFT resident
DATA and FILE_NAME size/time, parent duplicate I30 FILE_NAME key).
Recovery reconstructs the operation using checked old data and only
declared write bytes/zero gap, validates exact new blocks and current
old/new mixtures, then rolls back PREPARED or finalizes COMMITTED.
Inode resident mapping, size and cache are updated only after commit.

`make resize-test` used actual VFS create/write/pwrite, extending zero
gap, ftruncate shrink/grow, O_TRUNC, same-size overwrite, oversize refusal,
reopen and independent native ntfs3 remount. Parent/COMMITTED/
dirty-clear/CLEAN write failures and interruption during rollback were
injected by blkdebug and abrupt own-QEMU process kills. Every recovery
produced exact expected raw image outside reserved journal. Independent
Python oracle confirmed DATA, FILE_NAME allocated/real sizes, parent I30
duplicate key and dirty marker. All original fixtures unchanged.
66 additional pure journal cut cases and full previous regressions pass.
See `results/resize-suite-checks.txt`.

### Bounded rename and unlink

Journal mode supports same-parent rename (no replacement, no cross-parent
move) of plain, singly linked resident files in an existing resident leaf
I30 directory. The FILE_NAME attribute is resized, its duplicate key is
removed and reinserted in exact volume-UpCase order; data and sequence
remain unchanged. The inode stays valid across rename, including open file
handles. A closed file may be unlinked: parent key removed, FILE_FLAGS
in-use and link count cleared, MFT sequence advanced and its allocation
bitmap bit cleared. All other attributes, link layouts, names and index
geometries fail closed. No general POSIX deferred deletion: open-unlink
returns EBUSY, and retired MFT numbers are not reused until remount so no
stale VFS inode may alias newly created data. Case-only renames may be a
VFS no-op because dentries are case-insensitive. No full ACL inheritance,
parent timestamps or native $LogFile semantics.

The 3-block rename and 4-block unlink each use old/new logged images,
dirty→target metadata→COMMITTED→dirty-clear→CLEAN. Recovery independently
reconstructs the exact edit and checks all current bytes against old/new
payload before writes. `make nameedit-test`: actual VFS rename with open
fd, longer/shorter names, closed unlink, refusal of replacement/cross-dir/
reserved/open-unlink, same-mount inode retirement, and stock ntfs3 remount.
Nine real injected transaction failures and two interrupted-recovery cases
passed exact whole-image raw verification; independent MFT/FILENAME/I30/
bitmap checks and native remount succeeded. 168 pure cut/tear scenarios,
31/31 host Rust tests. See `results/nameedit-suite-checks.txt`.

### Bounded regular-file move and broader rename

Journal mode can move a plain singly-linked resident or nonresident
regular file between two existing resident leaf I30 directories, subject
to distinct physical MFT blocks for both parents, target, dirty marker and
journal anchor. No root changes, replacement, cross-parent directory moves,
hardlinks, named streams, sparse/compressed/encrypted/listed metadata or
index growth. Same-parent rename additionally permits plain nonempty
resident-I30 directories. Open regular file handles retain inode and data
across a move. Legacy native 48-byte SI and in-record security descriptor
are accepted only for rename/move and their unrelated bytes preserved.
NTFS duplicated filename timestamps/sizes can legitimately lag DATA: the
old I30 key must match exact parent/name/namespace/flags/reference, but
rename re-synchronizes its size fields from verified live DATA. Unlink and
resize still require the previous strict exact key match.

Four old/new metadata blocks (dirty, target MFT, source parent, destination
parent) with journal kind 11; all distinct, validated, independently
reconstructed in recovery. `make moveedit-test` native 8 KiB plain nonresident
same-parent rename and cross-parent move/back, legacy security attribute
byte preservation, actual resident open-FD cross-parent move/back, nonempty
directory same-parent rename, native reopen and nine actual batched write
fault ordinals + engineered torn retry and impossible-byte refusal: full
raw image oracle PASS. Pure protocol cut cases and strict-versus-relaxed
key identity tests; see `results/moveedit-suite-checks.txt`.

### Bounded mkdir and rmdir

In journal mode, a resident leaf parent can acquire a new empty directory
using a validated free initialized MFT slot, MFT bitmap bit, single
FILE_NAME, standard information and the native resident `$I30` root with
terminal leaf entry. Real nested mkdir/create/write/unlink/rmdir are
supported; rmdir is limited to empty plain resident-I30 directories.
Nonempty and open directory removal fail, retired record numbers are not
reused until remount, and removed directory references cannot reopen or
create children. Directory mode is synthetic 0755, link counts approximate
(2 at iget, adjusted for same-mount creations and removals), and ACL
inheritance, index growth and complex native directory layouts are not
implemented. No root-directory mutation. Directory creation/removal each
uses four separately verified old/new image blocks and the same dirty,
COMMITTED and CLEAN barriers; replay reconstructs exact empty native index
and parent duplicate key/bitmap mutation.

`make diredit-test` real nested tree creation, file data, nonempty/open
refusal, unlink/removal, inode retirement, clean reopen/stock remount.
Ten actual injected metadata-write failures and two interrupted-recovery
cases, independent MFT/FN/empty I30/parent key/bitmap oracle, full raw image
rollback/finalization checks PASS. 168 new pure namespace protocol cut/tear
scenarios. 35/35 Rust host tests at this milestone.
See `results/diredit-suite-checks.txt`.

The next stage is broader rename and general allocation only after proving
allocation/bitmap and MFT/index updates, NTFS durability ordering,
journaling/recovery semantics, crash injection and independent cross-driver
verification. The current restriction protects data; exposing these
operations before their consistency is proven would be irresponsible.

License: GPL-2.0-only. The Linux kernel and stock ntfs3 are not vendored.

### Additional measured improvements

`results/packed-dirperf/summary.md` records three matched VM runs and native
6000-file workload: 1200-entry directory cold list 29.45 vs 72.57 ms, stat
35.49 vs 58.44 ms, small reads 79.12 vs 109.55 ms (Rust vs ntfs3); bounded
packed directory snapshots. `results/journalperf/summary.md` records nine
samples/workload and six VM runs using identical durable O_DSYNC workloads.
Contiguous old image capture, CRC32C and grouped logged data writes retain
the four custom journal barriers; large writes improved ~1.40x vs own
serial implementation (128 KiB x32 647.54→461.35 ms), but stock ntfs3 was
89.58 ms. Small writes remain much slower than native; the custom undo
transaction contract is stricter than native data writeback semantics.
No speed claim for writes against stock. Actual independent fragmented
write and pre-PREPARED read failure verified full raw image.

Integrated one-cluster allocation: [ALLOCATION.md](ALLOCATION.md).

Existing one-cluster positive resize and append: [GROW_ONE.md](GROW_ONE.md).

Truncate-to-zero / one-cluster deallocation: [FREE_ONE.md](FREE_ONE.md).

Allocated-I30 bounded empty-file insertion is an experimental journal-only
path; see [INDEXWRITE.md](INDEXWRITE.md) for strict validation, limitations,
stack audit and full QEMU recovery results.

Combined dynamic-cache/index branch integration (bounded allocation through four data clusters): [INTEGRATION_ALLOC.md](INTEGRATION_ALLOC.md).

Physical multi-cluster truncate/release: [RELEASE_MANY.md](RELEASE_MANY.md).

Atomic closed nonresident unlink: [UNLINK_NONRESIDENT.md](UNLINK_NONRESIDENT.md).

Atomic closed nonresident unlink from allocated I30: [UNLINK_INDEX_NONRESIDENT.md](UNLINK_INDEX_NONRESIDENT.md).

Bounded one-transaction allocation growth through twelve clusters: [BULK_GROWTH.md](BULK_GROWTH.md).

Large mapped allocation lifecycle and real trailing release: [LARGE_LIFECYCLE.md](LARGE_LIFECYCLE.md).

Direct resident-to-multi-cluster promotion and larger mapped allocation extension: [PROMOTE_BULK.md](PROMOTE_BULK.md).

Opt-in ordered allocation phase/payload batching and reproducible native comparison: [ALLOC_BATCH.md](ALLOC_BATCH.md).
See [SMALL_MAP_BATCH.md](SMALL_MAP_BATCH.md) for the corresponding opt-in smaller ordinary-mapped-file phase batching and verification.

Grouped MFT ownership audit reads with exact old-overlay equivalence, profile and full pwrite comparison: [AUDIT_GROUP.md](AUDIT_GROUP.md).

Local kind57 atomic closed ordinary larger mapped last-link unlink (4..11 clusters): [LARGE_UNLINK.md](LARGE_UNLINK.md).
See [INDEX_LARGE_UNLINK.md](INDEX_LARGE_UNLINK.md) for the separately bounded local indexed nonresident unlink extension.
See [INDEX_UNLINK_BENCH.md](INDEX_UNLINK_BENCH.md) for the honest same-guest durable unlink comparison, and [NIGHT_KERNEL_SUMMARY.md](NIGHT_KERNEL_SUMMARY.md) for the local branch checkpoint.

Optional ordinary fragmented same-size DATA grouping, correctness tests and preliminary native comparison: [FRAGMENT_WRITE_GROUP.md](FRAGMENT_WRITE_GROUP.md).

Optional exact old-image DATA capture grouping, fail-before-PREPARED tests and measured first-write comparison: [DATA_READ_BATCH.md](DATA_READ_BATCH.md).

Bounded optional two-caller adjacent ordinary synchronous group commit, same journal format, actual prior recovery and matched comparison: [GROUP_COMMIT_DESIGN.md](GROUP_COMMIT_DESIGN.md).

Bounded learning-based optional group rendezvous with direct cold single path, measured controls and unchanged durability: [ADAPTIVE_GROUP_DESIGN.md](ADAPTIVE_GROUP_DESIGN.md).
