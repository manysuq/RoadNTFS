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
