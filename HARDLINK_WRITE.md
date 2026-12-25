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
