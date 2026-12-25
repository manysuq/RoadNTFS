# Bounded cross-parent directory moves (journal kind 45)

Native and driver-created plain single-FILE_NAME directories with a resident
$I30 leaf can move between distinct non-root resident-leaf parent directories,
including a nonempty subtree and existing open directory/child descriptors.
The moved directory record and both parent records must lie in three distinct
4KiB MFT blocks outside the dirty/root/journal-anchor regions. Root changes,
replacement, index allocation/growth on a move, attribute lists, reparse
points, unsupported security/EA geometry and any uncertain identity fail
closed. No general directory rebalance or native NTFS log integration.

The destination and source parent chains are independently validated up to
the immutable root (bounded 32 ancestors): exact live sequence, one
FILE_NAME carrying directory type and parent, reciprocal sorted resident
leaf membership at each step, and root full-tree membership plus collation
routed lookup. A visited-number array rejects loops; neither path may
contain the directory being moved. During replay inspect the authenticated
old blocks as an overlay so even a torn source/destination FILE record
cannot hide ancestry. Root isn't a transaction target. The original shared
metadata ownership proof is also required before any replay write. A
canonical stock ntfs3 resident POSIX EA tuple is recognized for native
directories and preserved byte-for-byte, never edited.

Plan [dirty,target FILE,old parent FILE,new parent FILE]. PREPARED and
durable dirty marker precede removing the source key, updating target
FILE_NAME/ctime, then publishing destination key, each flushed in order.
COMMITTED precedes restoring the original clean dirty-block image. Undo
removes destination, restores target parent, then restores source key with
a flush after each dependency. Child $I30, other attrs, other FILE records,
data and bitmap remain unchanged. The VFS maintains parent nlink counters
for the live inode; directory link counts still use this driver's existing
synthetic convention rather than general native subdirectory counting.

## Actual verification

- 93 runnable Rust tests + 2 explicitly ignored fixture cases, including
  before/after/torn forward and repeated undo dependency model cuts.
- Native stock-created nonempty subtree with nested file: actual forward,
  reverse, sibling destination sharing source parent as ancestor, move
  again; original directory and nested open FD/openat retain exact
  inode/data, separate-name replacement and descendant-cycle refusal.
  Clean Rust reopen and stock ntfs3 remount verify exact payload.
- All 10 observed actual write ordinals via blkdebug plus no-fault ordinal
  11, exact independent old/new parent FILE_NAME and child I30/EA raw
  bytes, full-volume normalized rollback/finalization, engineered
  mixed/torn PREPARED, interrupted undo and impossible-byte rejection.
- Corrupt untouched ancestor parent reference after durable PREPARED and
  inconsistent native directory EA mode are independently refused;
  full-image SHA unchanged. Original fixture SHA unchanged throughout.

Only regular disposable files in isolated QEMU; no host filesystem mount.
