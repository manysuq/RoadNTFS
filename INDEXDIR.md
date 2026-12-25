# Experimental directory edits through allocated I30 leaves

Journal kinds 22 (mkdir), 23 (rmdir), 24 (same-leaf directory rename).
Existing bounded namespace rules apply: plain single-link non-root
directories, supported ASCII bounded names, verified NTFS geometry,
initialized unused MFT records, no attribute lists, no replacement.
The parent may have an allocated I30 tree; full-tree ordered traversal
and each live FILE_NAME/sequence reference are checked before mutation.
The directory itself is a plain resident-index record made by the
existing native-compatible directory constructor.

Mkdir creates SI/FN/resident empty directory I30 with exact directory
flags, seals the new FILE record, sets its MFT allocation bit and inserts
the exact same duplicate FN key in one independently routed leaf.
The create path may also use the already tested resident promotion
or direct-root split before retrying directory creation. Those structural
transactions remain durable separately.

Rmdir supports empty resident-root directories only, independently
revalidates their terminal empty index, removes the exact duplicate key
from an allocated parent leaf, refuses a last leaf key, clears in-use
and link count, advances the sequence and releases its MFT bit.
VFS open handles refuse removal; recently retired MFT numbers remain
reserved until remount. Parent VFS link count is adjusted only after
durable success. Nonempty directories are not removed.

Same-parent same-leaf rename is supported for a plain directory with a
resident I30 (including a nonempty directory). It preserves the directory
inode/sequence and root contents, changes its FN name/change time and SI
change time, removes/reinserts the leaf's exact duplicate key, and
preserves the directory type flag. Both names must independently route
to the same allocated leaf; no target replacement or directory moves.
Allocated child-directory roots and internal separators remain unsupported.

Journal plans retain the existing namespace layout:
- mkdir: dirty, new FILE block, MFT bitmap, chosen INDX;
- rmdir: dirty, chosen INDX, retired FILE block, MFT bitmap;
- directory rename: dirty, target FILE block, chosen INDX.

Forward writes are each flushed after the durable dirty marker, then
COMMITTED and dirty-clear/CLEAN. PREPARED rollback reverses target order
with each flush; the original dirty block is last. Recovery reads old
and new complete payloads, accepts only logged old/new bytes on disk,
uses an old-record and old-leaf overlay to re-route, and reconstructs
the exact operation including directory type and emptiness.
No native $LogFile interpretation or general NTFS safety is asserted.

`make index-dir-test` uses private synthetic NTFS volumes in QEMU,
native ntfs3 remount, independent whole-block oracle, actual injected
I/O failures and interrupted/torn recovery. Never mount important data
with this experimental implementation.

Verified on actual Arch 7.3.8 QEMU guests:
- Native parent with 80 original files: indexed mkdir, parent nlink +1,
  nested child creation/data, nonempty rmdir ENOTEMPTY, same-leaf
  rename of nonempty directory with inode/data preserved, EBUSY on
  open-directory rmdir, empty removal, parent nlink restoration and
  retired inode not reused. Rust and stock ntfs3 remount pass.
- 39 successive mkdirs triggered resident-to-allocated promotion and
  one allocated-leaf split, then rmdir one; all 38 surviving empty
  directories verified by stock ntfs3 with exact two-leaf index.
- 45 real blkdebug write ordinals across mkdir (16), directory rename
  (13), rmdir (16), each with abrupt VM stop and independent exact
  non-journal bytes plus native remount. Three interrupted reverse
  rollbacks and three mixed-sector torn FILE/INDX rollbacks pass.
- Nonempty rmdir and CRC-valid forged regular-file kind on directory
  payload refused with entire image/journal byte-identical.
- Full integrated Rust tests 58/58 (including 252 new model cut/tear
  scenarios), baseline read-only QEMU tests and source hashes PASS.
