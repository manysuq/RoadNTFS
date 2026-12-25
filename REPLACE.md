# Bounded atomic rename-over-existing (kind 54)

One transaction replaces an existing closed ordinary singly-linked
resident regular file with another singly-linked resident regular file
in the same existing resident I30 leaf. Source may have an open file
descriptor. Source and victim must have different MFT blocks and both
distinct from parent, dirty marker, root, journal anchor and bitmap.
No replacement directories, cross-parent replacement, open victim,
ADS, sparse/compressed/nonresident streams, multiple links or uncertain
identity. RENAME_NOREPLACE still refuses EEXIST. No native $LogFile or
full general replace semantics.

Plan [dirty,source FILE,parent FILE,victim FILE,MFT bitmap].
Capture and independently prove exact source/victim FILE_NAME/parent
sequence and resident data, source and victim bitmap bits, sorted
parent leaf. New FILE_NAME/ctime preserves source inode and payload,
parent leaf atomically removes both former keys and publishes destination
with source reference, then victim FILE becomes inactive with incremented
sequence and its MFT bit is cleared. Source/parent/victim/bitmap writes
each durably flushed in this order; COMMITTED then old dirty-marker
restore then CLEAN. Undo in exact reverse order re-reserves victim
before restoring its FILE, parent and source. No data bytes are erased,
no source/victim partial unlink-then-rename; retired victim number not
reused until remount. Any pending staged data drains before the metadata
proof and journal publication.

Actual private QEMU:
- Real ordinary VFS rename SRC→existing closed DST, EBUSY with open
  victim, RENAME_NOREPLACE EEXIST, both data intact before replacement,
  same source inode and existing FD, victim number not reused, Rust
  reopen and stock ntfs3 remount exact.
- 105 runnable host tests, 2 explicitly ignored fixture cases, including
  serial/batched before/after/torn and repeated reverse dependency cuts.
- All 11 actual write request ordinals injected with EIO and abrupt guest
  cut, no-fault ordinal12 completed. Independent raw exact reconstruction
  of every byte of source FILE, parent I30, victim inactive FILE, MFT
  bitmap, dirty block; exact whole-volume rollback/finalization outside
  custom journal, engineered mixed/torn PREPARED and interrupted undo.
- CRC-consistent dishonest victim sequence and source allocation bit
  corruption refused without a changed image byte. Original fixture
  hash unchanged. No real disk or host kernel module use.
