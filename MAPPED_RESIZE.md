# Experimental positive-size resize retaining 2–4 allocated clusters

Historical stage document: follow [GROW_MANY.md](GROW_MANY.md) for subsequent bounded growth.

Local isolated Rust NTFS kernel experiment after [GROW_TWO.md](GROW_TWO.md).
Read-only default. Explicit experimental_journal and dedicated disposable
prepared image required for mutation. Not native $LogFile or production
NTFS, never use native or old driver before custom journal recovery.

## Supported scope

Ordinary singly linked plain nonresident file with 2, 3 or 4 allocated
4 KiB clusters (contiguous or fragmented; no sparse holes, compression,
ADS, extension records, attr lists, reparse, hardlinks or unsupported
flags, names, index or geometry). Positive ftruncate 1..allocated capacity,
extending pwrite and O_APPEND within **existing** capacity, including
shrink below one cluster size while retaining every originally allocated
cluster and mapping. No allocation/free in this kind. Multi-cluster
truncate-to-zero and growth beyond current capacity remain unsupported
at this stage; no partial success on unsupported geometry.

Generalized checked ownership scan over every active allocated MFT slot
and all named/unnamed physical runlists. Exact old logical physical map,
distinct aligned non-sparse clusters and each native allocation bit set,
one original file DATA owner, no other physical overlap; touched MFT
blocks exclusively record0 unnamed DATA, checked bitmap mapping. Existing
single-cluster and allocation operations use the same proof, one joint
scan. Old overlay supplies touched MFT records during pending recovery.

Read all full existing data blocks into a contiguous logical work area;
preserve old initialized bytes, zero old slack, zero truncated tail and
new gaps, apply extending input. DATA real and initialized sizes change,
allocated bytes, runlist mapping-pair bytes and attr instance unchanged;
update SI times and duplicated FN/I30 logical/allocated size/key,
recalculate USA, leave other MFT records exact. Inode and mount writer
mutex, preallocated buffers, invalidate file folios before mutation,
refresh committed cache to same checked logical physical list, i_size
and original i_blocks. Actual independent O_APPEND descriptors calculate
EOF under same locks. Cache failure after commit latches mount/read/write.
No new page writeback, mmap/splice/direct-write support.

## Custom journal

V3 kind 20. N retained clusters (2..4), N+3 distinct aligned targets:
[dirty MFT3 block, data N blocks logical order, target MFT block, parent
MFT I30 block]. Header parent number/sequence, new size, write offset/
length. Full old/new block images and CRC, PREPARED flush, dirty flush,
all initialized data flush, target+parent flush, COMMITTED flush, prior
dirty restore flush, CLEAN flush. Undo restores target/parent, flush,
all original data, flush, dirty and CLEAN; repeated idempotent while
PREPARED, no volume allocation bitmap changes. Old/current/new exact
proof, recover only after complete validated independent reconstruction.
COMMITTED requires exact new blocks except dirty flag. Workspace at
most 56 KiB for 7 old/new blocks, bounded inside 64 KiB.

## Verification

Run as unprivileged user in this isolated checkout:
```
RNTFS_CPUSET=8-9 python3 -u scripts/mapped-test.py
rustc --test --edition=2021 -C overflow-checks=yes parser.rs -o tmp/mapped-native-tests
tmp/mapped-native-tests --test-threads=2
```
Actual Arch Linux kernel 7.3.8, QEMU, private 64MiB image. N=2 uses verified
kind19 two-run forward fragmented allocation; N=3/4 independently
prepared by stock ntfs3 RW on a clean custom-journal image, exact
native two-run layouts [(0,292,1),(1,294,N−1)].
Actual shrink300 retains N×8 sectors, ftruncate grows to capacity−8;
zero previous truncated data; two independent concurrent 4-byte O_APPEND
writers, unique EOF ranges; shrink700 and extending pwrite to last cluster,
same inode and cached map, zero gaps. Equal-size ftruncate no-op; zero
and new allocation beyond capacity refused in this stage. All sizes reopen
under Rust and stock ntfs3 RO, native statfs unchanged, independent
ntfscat/ntfsfix -n, exact physical bytes, duplicate FN/I30 and entire
volume bitmap unchanged. Host 44/44 model/parser tests including all
2/3/4 before/after/torn write/flush cuts, repeated rollback and malformed
duplicate/sparse/excessive mapped cluster rejection. Deterministic
controlled QEMU failures, not physical hardware power loss or Windows
NTFS conformance.

Fresh actual QEMU fault suite: all nine transaction write stages for
two-cluster growth plus shrink commit/dirty-clear failures; interrupted
rollback, exact normalized whole-volume rollback/finalization, native
remount. Four additional actual errors on N=3/4 shrink at commit/dirty
clear, exact old/new native replay. Nine malformed log/owner/MFT aliases
including CRC-valid dishonest slack, pending second-owner crosslink,
false bits/aliases on each retained run and MFT crosslinks refused
SHA-identically. Previous 12 allocation/grow crosslink refusals, three
two-cluster allocation layouts, and all four free-one smoke variants
still pass. Results:
[results/mapped-suite-checks.txt](results/mapped-suite-checks.txt),
[results/mapped-model-tests.txt](results/mapped-model-tests.txt),
[results/mapped-regression-checks.txt](results/mapped-regression-checks.txt).

Historical scope: cross-allocation-boundary shrink and truncate-to-zero were refused at this stage. They now use kinds 29/30; see [RELEASE_MANY.md](RELEASE_MANY.md). Kind20 remains same allocation count.
