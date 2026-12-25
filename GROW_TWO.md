# Experimental growth from one allocated cluster to two

Historical stage document: follow [GROW_MANY.md](GROW_MANY.md) for subsequent bounded growth.

Local Rust kernel prototype after [FREE_ONE.md](FREE_ONE.md), read-only
default. Explicit experimental_journal and a specially prepared private
image required for mutation. No native $LogFile support, no production or
Windows conformance claim; never recover custom pending logs with native NTFS.

## Scope and implementation

Grow a strictly validated ordinary one-cluster nonresident file (positive
size ≤4096) to 4097..8192 bytes using ftruncate, extending pwrite,
or actual O_APPEND. No resident-to-two direct transition; no multi-cluster
shrink/deallocation or further growth in this stage. Existing ordinary
overwrites across both allocated clusters supported. Same strict single
link SI+FN+unnamed DATA only, no attr list, named streams/ADS, compression,
sparse, reparse, extension, unsupported flag/name/index/geometry. 4 KiB
clusters, 1 KiB FILE records, existing resident leaf parent, bounded
volume/MFT scan. Files beyond supported size/layout refuse before I/O.

Prefer adjacent next physical LCN if native bit clear, otherwise first
available clear bit. Full proof verifies exactly one original physical
DATA owner and old bit set, second candidate clear and **zero physical
owners** among all active file and metadata runlists (including BadClus,
MFT, bitmap, journal). One joint full active-MFT/bitmap scan, not two
redundant separate scans; verify exclusive owner of mutated bitmap and
all touched MFT blocks. Corrupt false-free bits or crosslink fail closed,
not fall back to another candidate. Recheck under serialized writer lock.

Both data blocks form a logical 8 KiB work area. Keep original logical
initialized bytes; zero all old slack and previously free cluster bytes,
insert optional user input crossing boundary, leave new gap/slack zero.
Reserve precisely one new native bitmap bit and rewrite DATA mapping
preserving attr instance and other record bytes. Adjacent LCNs encoded
as one two-cluster run. Noncontiguous second LCN encoded with signed
minimal-width relative mapping-pair delta, including negative values.
Validate exact reconstructed logical mapping and initialized/allocated
size; update SI/FN duplicate I30 and USA.

VFS inode and mount writer locks, invalidate cached file folios, allocate
all buffers before commit, re-read exact committed mapping with no new
allocation after, publish i_size and 16 512-byte i_blocks, reset write proof
before later overwrite. Existing open FD observes same inode, data and new
size. Failure after entering commit latches mount/read/write until recovery.
No shared mmap/splice/direct-write support.

## Custom journal

V3 kind 19, six aligned distinct physical targets:
[dirty MFT3 block, first old data, second new data, volume bitmap,
target MFT block, parent I30 MFT block]. Header parent number/sequence,
new size, user write offset/length. Old/new complete blocks, CRCs.
48 KiB explicit journal workspace for both pictures, within 64 KiB cap.
No new physical target reused, overlap with boot/MFT/parent/root/journal
refused.

Forward: old/new log+flush, PREPARED+flush, dirty+flush, both initialized
data blocks+flush, native new bitmap reservation+flush, target and parent
metadata+flush, COMMITTED+flush, prior dirty restore+flush, CLEAN+flush.
Undo: restore target+parent and flush before clearing new allocation bit,
then flush, restore both original data pictures including previous free
cluster bytes and flush, then dirty/CLEAN. Metadata may be mixed while
volume marked dirty; prevent native access before redo/undo. COMMITTED
requires exact new blocks except original dirty restored; repeated undo
idempotent while PREPARED. Before any recovery writes independently
revalidate plan and both old ownership claims from OLD MFT/bitmap overlay,
all logged block CRCs/current old-new byte mixtures, exact new size and
signed mapping, and deterministic mutation reconstruction of every byte.
CRC is integrity, not hostile-media authentication.

## Verification

Run unprivileged from the isolated checkout:
```
RNTFS_CPUSET=8-9 python3 -u scripts/two-test.py
rustc --test --edition=2021 -C overflow-checks=yes parser.rs -o tmp/two-native-tests
tmp/two-native-tests --test-threads=2
```

Actual QEMU Arch Linux kernel 7.3.8, fresh independently seeded 64 MiB image
with stock ntfs3 and Rust class-7 promotion. Native statfs before/after,
same open inode/cache, exact 16 allocated sectors, ordinary overwrite
across pair, oversize and unsupported multi-cluster shrink refusal,
Rust reopen and stock ntfs3 RO remount, independent ntfscat/ntfsfix -n:
- pwrite crossing boundary, LCN 292→294 (positive noncontiguous delta);
- ftruncate 8192, LCN 292→293 (single contiguous run length two);
- O_APPEND, LCN 293→292 (negative noncontiguous delta).
Independent physical bytes, zero gap/slack, exact one added bitmap bit,
ownership and duplicated FN/I30.

10 actual error stages on forward noncontiguous path: PREPARED, dirty,
first/second data, bitmap, target, parent, COMMITTED, dirty-clear and CLEAN;
one interrupted rollback while old allocation reservation remains; exact
normalized whole-volume rollback/finalization; corrupt logs with rebuilt
CRC (new slack or signed mapping) rejected before writes; old/new owner
crosslinks in pending recovery, false free bits, selected candidate
crosslink, old data crosslink and MFT alias corruptions SHA-identical.
Additional commit and dirty-clear failure on adjacent ftruncate and
negative signed O_APPEND, native RO verified rollback and finalization.
41/41 host model/parser tests including all before/after/torn write and
flush cuts, repeated undo, signed deltas at width boundaries, record tail
relocation for a far negative delta. Deterministic QEMU failures and
native Linux remount, not physical hardware power loss or Windows chkdsk.

Results: [results/two-suite-checks.txt](results/two-suite-checks.txt),
[results/two-boundary-checks.txt](results/two-boundary-checks.txt),
[results/two-model-tests.txt](results/two-model-tests.txt).

Earlier one-cluster allocation and grow MFT crosslink regression (12 actual
fault fixtures), actual concurrent append/grow smoke and all four free
one-cluster smoke variants including native statfs/physical witness still
pass: [results/two-regression-checks.txt](results/two-regression-checks.txt).
