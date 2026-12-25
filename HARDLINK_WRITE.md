# Same-parent two-link resident files (experimental journal)

Actual VFS `link(2)` and `unlink(2)` can add a second name to a singly-linked
plain resident file and remove either of its two names, leaving the same
inode/data and the remaining name intact. Both names share the VFS inode
and file cache; a same-length journaled resident overwrite via either name
is visible through the other. Removing one of two links while an FD remains
open is safe because no inode or cluster is freed. The remaining singly
linked file can then use ordinary truncate/rename/unlink. Last-link open
unlink remains explicitly refused.

Bounded scope: same existing resident leaf parent, ordinary generated
resident SI72 + one or two precise FILE_NAME + DATA attributes, ASCII
Win32-safe names, no attribute lists, DOS alias creation, third link,
nonresident link creation, multi-link resize/rename, root/anchor/physical
block collisions, or allocated-leaf links yet. No ACL/permission widening.
VFS link permission checks apply. The actual ctime SI update is also
published to the live cached inode. File data and other timestamp values
unchanged.

Kinds33/34 plan [dirty MFT block, target FILE block, parent FILE/I30 block].
Prove every target reference in the old sorted I30 leaf exactly matches its
FILE_NAME key with correct parent+sequence; permit exactly the known one or
two distinct names. Add/remove the exact attr and index entry with bounds,
monotonic new attribute instance ID, correct FILE link count, size and
resealed update-sequence array. No MFT bitmap/volume allocation changes.
Old/new recovery derives the changed name by exact key difference and
reconstructs both original-to-new blocks; all current bytes must be old/new
mixtures and the shared old-overlay ownership audit must succeed before
replay. Existing custom journal durability ordering, not native NTFS log.

Evidence: full nonignored Rust host tests/RO guest passed (64 tests on this
branch; one fixture-specific DOS ignored). Actual native smoke: create
second link, same inode and DATA via either name, refusal of third/duplicate
and unsupported multi-link ops, clean native ntfs3 remount with two links,
open FD retained when unlinking original, singly-linked resize, relink
original name, unlink secondary and native final reopen. All nine actual
write fault ordinals each ADD and REMOVE, independent exact raw FILE_NAME
insert/remove including USA/instance ID/nlink, I30 leaf entry insertion/
removal, ctime and dirty block reconstruction; actual rollback interruption
and torn/impossible history. Two CRC-consistent dishonest creation-time
edits refused before replay SHA-identically. All original fixtures
unchanged; no host loads or real devices.


## Cross-parent bounded resident hardlinks (kinds 39/40)

The same two-link restricted regular-file operation now supports distinct
resident-leaf parent directories. The affected parent and target FILE
record are in separate journal target blocks; the other parent must be
physically distinct from every target, journal anchor and root. Its
current exact FILE_NAME key, parent reference/sequence and sorted leaf
route are independently verified during the forward edit and recovery.
The new hardlink records the correct new parent, and removal selects
by both parent and case-insensitive name. Same basename in two directories
is allowed; only a maximum of two links, resident plain files, non-root
resident leaves and sufficient record space. No new support for
nonresident hardlinks or deletion of a last still-open link.

Actual QEMU: same-number aliases in two native-prepared directories,
open descriptor, both directions, unlink and remaining file data,
native ntfs3 remount, 9 real write ordinals each ADD/REMOVE including
interrupted undo/torn/impossible-byte tests with exact independent
FILE/INDX proof. Checksum-consistent dishonest creation-time edits in
both operation types refused unchanged. Separate PREPARED fixture
changes only a timestamp in the untouched source parent's validly
sealed I30 key; recovery refuses, entire image SHA unchanged.


## Nonresident DATA hardlinks (kinds 49–52)

The same bounded one↔two FILE_NAME operation supports ordinary plain
fully initialized nonresident DATA of one through four 4KiB clusters.
Same-parent and cross-parent resident leaf directories, read/write access
through both names, one-link removal even with an open FD. Adding a third
link, multi-link resize/rename, compressed/sparse/attribute-list mappings,
large maps and last-open victim deletion remain unsupported. The DATA
attribute and runlist, native volume and MFT bitmaps, all physical data
bytes are unchanged by a link operation. New FILE_NAME duplicate sizes
are reconstructed from actual allocated/logical DATA sizes, not stale
native FN numbers. Native stock POSIX EA tuple is recognized strictly
and preserved exactly; no EA editing.

Prior to metadata publication and recovery, parse the entire bounded map
and re-use the joint full MFT/volume bitmap ownership proof on all mapped
clusters, including native system/named attributes and the original
FILE-block overlay. A valid bit is not sufficient: each physical block
must have precisely the target unnamed DATA owner, no other mapping or
metadata alias. The old/new exact reconstruction additionally proves
DATA attribute unchanged, parent references, keys, link count, instance
and SI ctime. For native nonresident index keys only known duplicated
size/time staleness is accepted; identity/name/parent/flags remain exact.
Other parent independently proved and outside all touched blocks.

Actual private QEMU:
- Rust-created one, two, four-cluster cross-directory smoke, two-cluster
  same-parent smoke; native stock-created two-cluster EA file smoke;
  resident hardlink regression. Existing source/alias FDs share data,
  same inode, cross-cluster overwrites restored through other name,
  single-link shrink/regrow (Rust-created), stock ntfs3 remount exact.
- 9 actual write ordinals each Rust-created same-parent ADD/REMOVE;
  9 each cross-parent ADD/REMOVE; 8 each independently native-created
  cross-parent ADD/REMOVE (different physical payload coalescing).
  All actual cuts and no-fault sentinels, interrupted recovery, mixed
  torn and impossible-byte images with independent whole-volume exact
  old/new reconstruction. 52 actual forward fault ordinals total.
- For each of the Rust-same, Rust-cross and native-cross geometries:
  corrupt active file owner in clean mount, untouched owner alias in
  a durable PREPARED image, CRC-consistent dishonest DATA allocation
  size. Each refused whole-image SHA unchanged. Native geometry's
  actual PREPARED ordinal was selected dynamically on repeat, not
  assumed equal to another layout.
- 92 runnable host tests, two explicitly ignored fixture cases.
