# Local kind58: larger closed nonresident unlink in existing allocated I30 leaf

Independent experimental branch from ordinary large unlink `760c2ab`.
Same physical plan and private durability protocol, but the removed
namespace key is in one already allocated **ordinary INDX leaf** rather
than an I30 root resident FILE. Legacy kind43 still accepts only 1..2
clusters. Local kind58 accepts 3..11 plain fully initialized clusters,
including fragmented maps whose physical allocation bits all occupy one
native `$Bitmap` block. Target is singly linked, closed, plain nonresident
ASCII-named file; exact canonical stock resident POSIX EA tuple remains
recognized only when retiring the entire FILE. No arbitrary EA edits,
attribute lists, ADS, sparse/compressed/encrypted maps, hardlink/open
unlink, separator mutation, final key removal, tree balancing or growth.
No journal format, flush or initialization changes. Never real volumes.

**Local kind ID 58** is allocated only in this isolated branch, like kind57.
Reconcile independently developed operation IDs before integration.
Old kind43 retains its original 6–7 block header bound; kind58 has its own
strict 8–16 block header bound and zero unrelated arguments. Older modules
must refuse unknown pending kinds. Valid 12-cluster source needs a
17-block old/new witness plan, beyond the existing 128 KiB recover workspace;
no fallback partial transaction or implicit truncation. No native `$LogFile`
writer, Windows certification, secure deletion or production-driver claim.

Physical plan `[dirty, ordinary INDX leaf, victim FILE, native MFT bitmap,
volume Bitmap, N immutable DATA witnesses]`. All physical targets are
unique, nonjournal and proven in bounds. Before deleting, exact FILE
identity/runlist and same old VFS mapping, single live FILE_NAME, actual
existing route from directory root to leaf, exact matching nonseparator
entry, allocation bitmap bits and complete metadata/data owner audit
checked. Only the new operation uses the wider 16-block index ownership
proof; older index callers retain the 7-block cap. The old/new heap
workspace remains at most 128 KiB. Route, placement and audit are split
into bounded stack frames; no simultaneous retention of both map copies
and large filename/route structures through the deeper recovery chain.

Forward ordering preserved: log old/new pictures and durable PREPARED,
durable DIRTY marker, remove exact ordinary INDX entry, retire FILE and
advance sequence, clear native MFT then volume bits, publish COMMITTED,
clear DIRTY/CLEAN. Immutable data witness blocks are logged and compared,
not written. Undo reserves volume and MFT before restoring FILE then key.
Recovery reruns independent route and physical ownership on the exact OLD
overlay, validates old/new pictures and every witness, then the common
global metadata proof prior to replay. Postcommit real FILE readback
precedes cache retirement; open FD `EBUSY`, ambiguous failure latches.

## Reproduction

`RNTFS_CPUSET=8-9 python3 -u scripts/index-nr-large-test.py --smoke-only`
then the same script without `--smoke-only` for full actual cut/refusal
matrix. These commands create only synthetic disposable regular images
and load modules **inside QEMU**, aborting below 4 GiB free disk space.
The script creates actual files using stock ntfs3, independently checks
raw mapping/INDX path and data using `ntfscat`, and relocates one proven
free cluster on a copy to verify actual fragmented mapping. All success
operations include native remount, statfs delta, exact sibling names/data,
whole-volume byte comparisons outside journal, and both native bitmaps.

## Verified results

Fresh Kbuild, **113 checked-overflow Rust models passed, 2 prior ignored**,
and full actual synthetic guest suite exit zero. Native fixtures at 3, 8,
11 and 12 clusters all created by stock ntfs3 and independently read before
use; all actual sources include canonical native EA. The 11-cluster
fragmented fixture is `[8725..8734,292]`, relocated to independently proven
free space and verified by native `ntfscat`/`ntfsfix -n`. Successful actual
deletions at 3, 8 and 11 clusters retained all other 79 names, exact
sibling content, native free-count delta and passed complete raw image
comparison outside journal. Valid 12-cluster source, 3-cluster internal
separator, and second native 256 MiB fixture with data allocation bits
spanning two bitmap blocks all mount and return `EOPNOTSUPP`, with full
SHA unchanged.

**18 actual transaction stage cuts + 2 PREPARED publication failures**,
two actual interrupted rollback attempts followed by successful repeated
undo, two mixed-sector old/new recovery cases across all five mutable
blocks. **48 malformed/forged variants** refused with unchanged full SHA
(including forged legacy count, CRC-valid dishonest last witness, changed
live last witness, native EA and owner aliases in last and first data
blocks, directory/FILE/bitmap/dirty physical ownership). Every successful
recovery included stock ntfs3 remount and exact full raw outside-journal
comparison against independently reconstructed old or committed picture.

The first real native 3-cluster smoke returned EINVAL before IO: the
existing shared I30 `Overlay` cap7 rejected an 8-block old plan. Full SHA
and CLEAN matched the original. The fix does **not** broaden that shared
cap: for the new larger kind, only the five mutable metadata blocks enter
the old overlay, while the **complete plan** participates in ownership
and exact old/new/live witness checks before any replay write. Immutable
witnesses are never modified at all. The new unit test verifies all
6..16-plan overlay ranges, exact legacy behavior, truncation refusal,
and 17-block refusal. Fresh smoke and complete fault suite now pass.

See `results/index-nr-large58-checks.txt`,
`results/index-nr-large58-model-tests.txt`,
`results/index-nr-large58-overlay-regression.txt`.

Fresh final legacy regressions on this commit: kind43 small 1/2-cluster
full actual fault/refusal suite and separate valid 256 MiB wide case;
kind57 ordinary 4/5/8/11-cluster current native/raw smoke. All exit zero.
See `results/index-nr-large58-legacy-regressions.txt`.
