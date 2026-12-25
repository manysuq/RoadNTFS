# Experimental bounded allocation, branch alloc-prototype

Historical stage document: follow [GROW_ONE.md](GROW_ONE.md) and [FREE_ONE.md](FREE_ONE.md) for later supported operations.

Separate local prototype based on `8f487e2`, not the upstream project or a
production filesystem. RO remains the default. Actual mutator requires
explicit `experimental_journal` on a specially prepared disposable image.
No host module loading, real block devices, Data, or native NTFS `$LogFile`
compatibility. Never recover a pending custom journal using native ntfs3
or an old module. Clean unmount and independently check first.

## Supported transition

A singly linked ordinary resident file (SI + exactly one FN + unnamed
resident DATA only, old size ≤512) in a supported resident leaf parent can
be extended by pwrite or ftruncate to a final size 513..4096. Requires
4 KiB clusters, 1 KiB FILE records, existing non-list MFT, geometry at
most 2^20 full clusters, no new MFT/INDX record or extent growth. Attr
lists, extension records, named streams/ADS, compressed/encrypted/sparse,
reparse, read-only/system, multilink, unsupported parent geometry refuse.
Existing nonresident growth, deallocation, shrink and O_APPEND remain
unsupported in this snapshot. Ordinary overwrite of bytes in the newly
mapped cluster is supported by the existing journal data path. Files above
one cluster or unsupported geometry return errors, not partial success.

`allocation.rs` selects one clear native `$Bitmap` bit (away from low
reserved/final clusters), proves the actual bitmap mapping and scans
**every initialized MFT slot** against the `$MFT` bitmap and in-use flag.
No exceptions assumed for reserved records. Every active nonresident
attribute's physical runs are checked, including named `$BadClus:$Bad`,
`$MFT`, `$MFTMirr`, `$Boot`, `$Bitmap`, metadata/indexes and the custom
journal. Sparse runs have no physical owner; physically mapped bad-cluster
runs do. Any candidate collision, false free bit, mismatched active slot,
attribute list/extension, bitmap target alias with MFT/journal/root/other
stream, or inconsistent allocation metadata refuses. The target bitmap
block must be owned solely by MFT record 6's checked unnamed data stream;
its and the touched metadata blocks' volume bitmap bits must already be set.
A second ownership proof is done immediately before commit under the
serialized writer lock. The old-data cluster may contain stale free bytes;
initialize all 4096 bytes (including gaps and slack), copy existing logical
resident bytes and supplied input. DATA attr instance preserved, valid
positive signed LCN mapping-pair, alloc=4096, logical/init=requested size;
SI times, FN alloc/logical sizes and times, exact duplicated leaf I30 key
updated, USA rebuilt, other FILE records in the 4 KiB MFT blocks unchanged.

## Journal protocol and proof

V3 custom journal **kind 7**, five distinct aligned targets in plan order:
`[dirty MFT3 block, data cluster, volume Bitmap block, target MFT block,
parent I30 MFT block]`. Header uses resize-style parent number/sequence,
new size, write offset/length; the LCN is derived from the data target and
checked against the new DATA mapping. Full OLD/NEW blocks and checksums
logged (including previously unallocated disk bytes). Flush order:

1. log old/new, flush, publish PREPARED and flush;
2. volume dirty flag and flush;
3. initialized data then flush;
4. allocated native bitmap bit then flush;
5. MFT mapping and parent key then flush;
6. COMMITTED, flush, restore prior dirty block, flush, CLEAN, flush.

PREPARED rollback restores target and parent before flushing, then restores
old bitmap and flushes before restoring the data-cluster's original bytes,
then dirty block and CLEAN. This ordering never frees a still-published
mapping or publishes one without initialized data + bit durable. Repeated
recovery is idempotent until CLEAN. COMMITTED requires exact new mapped
blocks and finalizes dirty clearing only. Every stored block hash, current
old/new byte mixture, independent physical plan, candidate old free bit,
full active-owner proof over OLD MFT overlays, complete deterministic
reconstruction of the old→new image and committed final block bytes verified
before recovery writes. Log CRC is integrity checking, not authentication
against malicious same-volume writers. Checksum-consistent magic-bearing
semantically invalid/unknown headers now fail closed, not fallback to an
older clean slot (checksum-invalid/torn alternating slot can fall back).
Older module does not understand pending kind7; never use older code for
recovery. Recovery workspace explicit API `rntfs_journal_workspace_size()`
40 KiB (≥2×five blocks); index traversal still receives exact INDEX_WORK.

VFS holds inode and mount writer locks, invalidates tiny page cache before
commit. Inode data map is re-read from committed checked record and verified
against the exact new LCN/size/coverage, with all scratch preallocated;
only then publish map, free old resident buffer, set size and allocated
blocks (8×512). Future overwrite re-proves ownership. Fault after commit
but before map refresh latches all reads/writes off until remount/recovery.
Nonresident st_blocks derived from mapped run physical sectors (not rounded
logical size), resident reporting retains prior convention. Resident vs
nonresident branch selected *after* writer lock, avoiding concurrent stale
resident state. Metadata lookup/read serialized by existing journal mutex.
No new page writeback or mmap/splice support.

## Verified in isolated guest

Arch 7.3.8, QEMU TCG, fresh 64 MiB image independent mkntfs/stock ntfs3
prep with preallocated contiguous journal, initialized/free MFT slots and
occupied separate file. Strict active MFT/bitmap comparison passed on real
fixture (records 0..15 active/bit set, 16..23 both clear initially). Prior
free cluster initialized with nonzero pattern after independent proof that
bitmap clear and no physical owner. Actual pwrite at 700 from 4 bytes →708
with zero gap, old open FD reads and overwrites new mapping; ftruncate
other resident file →4096 and end overwrite. Oversize requested size
4097, nonresident extension/shrink/deallocation refused. Rust reopen and
stock kernel ntfs3 RO remount exact data, size and 8 blocks; independent
ntfscat/ntfsfix -n and raw DATA/runlist/bitmap proof. Tests only regular
synthetic files in this checkout, no host devices. Never mistake this for
Windows interoperability/durability on actual power loss.

Actual blkdebug QEMU cuts: failed PREPARED publication leaves original
image outside custom journal, failure at dirty/data/bitmap/target/parent/
COMMITTED publication → exact whole-volume rollback excluding journal;
failed dirty-clear/CLEAN publication → exact whole-volume finalization.
Interrupted rollback after target restored but parent write failed kept
bitmap/data new; subsequent recovery exact old. Independent Python raw
oracle verified all old/new saved 4KiB blocks, physical LCN, single native
bitmap bit, gap/slack zeros, attr fields, SI/FN duplicate I30 and all other
MFT bytes; native ntfs3 RO remount verifies each recovered file. Explicit
corrupt clear volume bit physically owned by ordinary data or named
`$BadClus:$Bad`, active FILE with false MFT bitmap bit, and dishonest
CRC-valid logged new data/slack refused before any writes (full-image
SHA unchanged). Model journal tests simulate before/after/torn write and
flush cuts at every step and repeated interrupted rollback; only old or
fully new reachable, allocated data/bitmap durable before mapping,
rollback never frees still-mapped cluster. Legacy resident resize/create
actual VM suites and native parser tests also run.

```sh
cd ~/projects/rust-ntfs-kernel-alloc
RNTFS_CPUSET=8-9 python3 scripts/allocation-test.py
# optional --keep retains generated disposable fixtures for inspection
# --smoke-only does clean actual promotion + remount only
```

Additional independent checks: success changes exactly two originally
free native Bitmap bits; exactly one active DATA owner each; raw physical
cluster bytes including all slack match expected. Corrupt clear bit in
allocated `$MFT` extent and cross-linked physical `$Bitmap` block owned by
ordinary DATA + `$Bitmap` also refused before mutation. All 31 native unit
tests (12 journal tests incl every modeled interrupted reverse rollback),
legacy real resize and create suites, allocation smoke, nine interrupted
allocation stages (prepared/dirty/data/bitmap/target/parent/commit/
dirty-clear/clean-header), interrupted rollback, and six corruption
refusals PASS. Raw test evidence `results/allocation-*.txt`.

## Post-growth metadata ownership hardening

The shared candidate/bitmap proof now also checks each touched physical
MFT block (dirty, target, parent) is covered exactly once by the checked
record-0 unnamed DATA run and never by any other active data or metadata
attribute. Applies to preparation, commit and OLD-overlay replay for kinds
7 / 12 / subsequent operations. Twelve actual QEMU malformed fixtures
(three corrupt MFT aliases per kind in preflight and pending recovery)
were rejected byte-identically. Full allocation regression, grow smoke
and parser/model suite passed. See [results/mft-ownership-checks.txt](results/mft-ownership-checks.txt).
