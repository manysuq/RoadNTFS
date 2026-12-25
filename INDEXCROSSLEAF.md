# Experimental same-parent cross-leaf rename (kind 25)

Rename a plain single-link resident file between two distinct existing
allocated I30 leaves of one non-root parent. The source must have its
exact live FILE_NAME/sequence duplicate key and retain at least one key
after removal; the destination must have space for the new entry.
No replacement, hardlinks, open-unlink, cross-directory move, index
rebalance, separator mutation, directory rename across leaves or
nonresident data are implied.

The full old tree and live MFT references are checked twice (source and
destination), including strict in-order collation, child VCNs, bitmap
membership, equal leaf depths and no duplicate names. Source and
destination resolve to distinct physical blocks owned exclusively by the
parent's named index allocation. The MFT and dirty blocks must likewise
have their expected unique owners; all plan addresses distinct and
excluded from journal/root metadata storage. The existing bounded
global streaming ownership and volume-bitmap proof is reused.

The target FILE record retains its number, sequence, resident data and
the rest of its metadata, changing only FN name/change time and SI change
time, with exact USA reconstruction. The exact source leaf duplicate
key is removed and the new key inserted in the independently routed
destination leaf in sorted order. No parent separator/key changes.
Open handles remain attached to the same VFS inode.

Journal plan: `[dirty MFT3, source INDX, target FILE block, destination
INDX]`. Forward removal, FILE rename, and destination publication each
flush before the next, then durable COMMITTED, restore dirty and CLEAN.
PREPARED rollback restores destination, target, then source with
individual flushes before the original dirty flag. Recovery uses old
and new complete payloads, current byte checks, old-record and both
old-leaf overlays, independently proves source/destination routing and
re-derives exact transaction images before any writes. A later real
native mount is permitted only after custom journal recovery.

`make index-crossleaf-test`: actual kernel VFS operations on private
synthetic QEMU NTFS images, independent raw whole-image oracle, native
ntfs3 reopen and injected I/O/power cuts. Boundary test creates actual
full destination and singleton source leaves and verifies no-op hashes.
Experimental prototype only; never use on real important volumes.

Verified on actual Arch 7.3.8 QEMU guests:
- Native parent with 80 original files: true cross-leaf rename with
  open inode handle, pwrite through same original fd, reverse and
  repeat move, refusal of replacement/reserved name. Clean Rust
  reopen and stock ntfs3 remount all original files + one renamed
  resident file and its contents exact.
- All 16 real blkdebug write ordinals and abrupt VM cuts with
  independent exact whole-block source remove/target FILE rename/
  destination insert and whole-image recovery, stock remount.
  Two interrupted reverse rollbacks, mixed-sector FILE/two INDX
  torn recovery, CRC-valid swapped-target forgery refused.
- Active crosslinks to source and destination leaf refused unchanged.
- Actual singleton source and full destination refusal verified with
  independent old-tree geometry and complete image/journal hashes.
- Full integrated Rust tests 58/58 (84 additional model cut/tear
  scenarios), baseline RO QEMU suite and source hashes PASS.
