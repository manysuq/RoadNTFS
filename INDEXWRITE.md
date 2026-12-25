# Experimental bounded allocated-I30 insertion

`experimental_journal` can create ordinary empty resident files in an
existing non-root directory whose `$I30` has allocated 4 KiB leaf blocks.
A separate fallback runs only when the resident-root create path refuses.
No cluster allocation, index split/growth, separator edit, root directory
mutation, cross-directory move, or new ACL inheritance is implemented here.
Only strict ASCII Win32-safe names (same 32-byte cap as resident create),
512-byte BPB sectors, 4 KiB clusters/INDX, initialized MFT slots, unlisted
plain directories/metadata, and a leaf with verified spare space.

## Validation and journal

- Parse and route the entire existing index with a single reusable 4 KiB
  INDX buffer, a bounded eight-level cursor stack, and bitmap/name/record
  scratch. The tree's in-order keys including internal separators and DOS
  aliases must strictly increase under volume `$UpCase`; reject duplicate
  or ambiguous names, cycles/repeated child references, invalid USA/VCN,
  unallocated children, unreachable allocated bitmap bits, differing leaf
  depths, unsupported empty branches, stale MFT sequence/FN references and
  all unsupported attribute lists. Do not select or mutate internal nodes.
- Read the MFT bitmap and compare every initialized record's in-use state.
  Stream all active attribute mapping pairs (including named metadata and
  `$BadClus`) to prove each planned write has exactly one expected owner:
  `$MFT::$DATA`, `$MFT::$BITMAP`, or parent `$I30::$INDEX_ALLOCATION`.
  `$Bitmap` must mark every touched cluster allocated. Fail closed on
  crosslinks, incompatible mappings, bitmap contradictions or unsupported
  layouts. This is a conservative ownership audit, not a full NTFS scrub.
- Journal kind **10**, v3, four ordered old/new blocks: record-3 dirty,
  new target MFT block, MFT allocation bitmap block, chosen INDX leaf.
  Parent record and allocator mappings remain unchanged. The new FILE_NAME
  resident key exactly matches the new allocated leaf entry; insertion
  moves entries in memory, validates fit and reseals USA (including new
  trailer words). All existing unrelated bytes outside modified blocks
  checked unchanged. Parent Security ID is inherited as in the existing
  bounded resident create, not a full Windows ACL implementation.
- Recovery independently derives name, sequence, and time from the logged
  new resident record, reconstructs the physical plan from native metadata,
  verifies every current byte equals old or new, then traverses using the
  logged old leaf overlay, checks volume/MFT bitmaps and active-record
  ownership with old dirty/target/bitmap overlays, and reconstructs the
  exact expected new blocks before any replay. A CRC-valid but wrong leaf
  plan is not accepted. The custom journal is not native `$LogFile`.
- Actual fault testing caught mount stack exhaustion in a prototype using
  by-value run arrays. Final writer streams mapping pairs instead (bounded
  32 runs) and moves previous-name/UTF8 scratch into caller workspace. On
  this kernel, `objdump` local stack frames: strict_tree 0x148, route 0x3c8,
  prove_ownership 0x1e8, recover 0x788 (excludes register saves/callees).
  `nm -u parser.o` has no panic references. Stack guard failure did not
  involve host kernel: all tests execute in disposable QEMU guests.

## Reproduction and evidence

`RNTFS_CPUSET=10-11 make index-create-test` (CPU set optional), normal user,
not sudo. Uses a 64 MiB newly formatted regular file, native stock ntfs3
preparing 80 empty files in four allocated INDX leaves and freed initialized
MFT slots. Journal initialization and writes occur on private clones only.
Guest tests verify actual O_CREAT with exact 80+1 directory membership and
all inode data, duplicate/refused name checks, clean Rust reopen and stock
ntfs3 remount. Independent raw Python oracle reconstructs the new MFT FILE
record, exact selected leaf VCN/sorted insert and USA, single bitmap bit,
dirty record and full volume bytes outside the custom log. All **16** actual
`write_aio` blkdebug fault ordinals (serial metadata path) plus abrupt kills
are tested, including pre-PREPARED no visible mutation, dirty/target/bitmap/
INDX/COMMITTED/dirty-clear/CLEAN, interrupted rollback, mixed-sector torn
FILE and INDX old-overlay recovery, wrong-leaf forged CRC-valid log and
current-byte mismatch fail-closed. Bad leaf USA, cleared index bitmap bit,
and a crosslinked nonresident data run all refuse with the complete affected
clone (including journal) unchanged. Original seed hash never changes.

Focused Rust unit tests include exact streaming run parity, 5000 malformed
mapping-pair byte streams, cross-sector I30 insert, full leaf refusal, bad
USA and duplicate folded name refusal. Pure journal protocol cut simulator
also exercises kind10. `results/index-create-checks.txt` records the actual
VM results after the stack fix. The first stack-failing prototype was never
committed or merged.

This path deliberately does a full bounded index and ownership audit per
mutation; no claim of faster creation than stock ntfs3. Do not use on real
volumes, host block devices, or with native filesystem mounting concurrently.

## Allocated-leaf resident size edits (kind 14)

The same strict old-overlay traversal and physical ownership audit now
support actual bounded resident extending writes and truncation in an
existing allocated I30 leaf. The old FILE_NAME must match exactly one
leaf's old duplicate key (not an internal separator), including sizes and
timestamps. Writes preserve old bytes, zero-fill gaps and tails, update
resident DATA and FILE_NAME size/time plus duplicate I30 key, then reseal
MFT/INDX USA. Limited to 512-byte resident final size and MFT record slack;
no cluster allocation or conversion. Journal plan is `[dirty,target MFT,
INDX leaf]`, 3 old/new blocks, kind14 carries the same new-size/write
range as ordinary resident resize. VFS invalidates file cache before the
transaction and publishes size/resident bytes only after commit; the
original mounted failure latch applies after attempted transaction only.

`RNTFS_CPUSET=10-11 make index-resize-test`: real create → write grow from
zero → pwrite past EOF and zero-gap → ftruncate shrink/grow → O_TRUNC →
write baseline/fsync, native ntfs3 remount verifying all 80 original files.
All 13 serial write fault ordinals, independent full raw MFT/FN/INDX
reconstruction and replay, interrupted rollback, mixed-sector torn FILE
and INDX, and mismatched old duplicate key refusal (complete image incl
journal unchanged) passed. 72 additional pure journal cuts. Final guarded
overlay iteration has no compiler panic references; targeted actual
PREPARED/commit/CLEAN rechecks also passed. Source synthetic images unchanged.
`results/index-resize-checks.txt` contains verified QEMU checks.

## Same allocated leaf rename/unlink (kinds 15/16)

Bounded singly-linked plain resident files can be renamed within their
existing allocated leaf (no replacement, no cross-leaf or cross-directory
move and no internal separator mutation). Source and destination each
independently route through the verified old tree, including exact live
FILE_NAME key for source. Remove and reinsert in one decoded leaf, check
free space after removal, update MFT FILE_NAME and ctime, seal USA. Open
file handles survive rename and data does not change. Closed unlink removes
the exact leaf key, clears in-use/links, advances target sequence, and
clears one MFT bitmap bit. Refuses removing the last key from an allocated
non-root leaf; subtree balancing/removal not supported. Existing VFS
open-handle and retired-slot restrictions are retained. The freed entry
slack in the leaf is zeroed and index allocation/bitmap remain unchanged.
Journal plans: kind15 `[dirty,target MFT,INDX]`, kind16
`[dirty, INDX, target MFT, MFT bitmap]`, old/new verified independently.

`RNTFS_CPUSET=10-11 make index-name-test` passed actual longer/shorter same-
leaf rename, nonreplacement/cross-leaf/reserved/open-unlink refusal,
closed indexed unlink and mount-local inode retirement. All **29** serial
write fault ordinals (13 rename + 16 unlink), interrupted rollback for
both, exact torn-sector old-overlay recovery, independently reconstructed
raw MFT/FN/INDX/bitmap/dirty blocks and native stock ntfs3 remount pass.
Original synthetic images unchanged. Pure unit tests cover last-leaf-key
refusal and sorted rename; journal simulation includes both new kinds.
See `results/index-name-checks.txt`.

`make index-deep-test` also passed a native 1200-file, 128 MiB synthetic
volume with independently verified **at least two allocated INDX levels**.
Actual create, native lookup of every entry, and fault recovery at
ordinals10/14/16 survived the real 16 KiB guest kernel stack and exact raw
image verification. See `results/index-deep-checks.txt`.
