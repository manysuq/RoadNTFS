# Experimental allocated directory promotion (journal kind 17)

A plain, existing non-root resident `$I30` directory whose leaf entries
no longer fit inside its FILE record can be promoted to a single allocated
4 KiB INDX leaf. This is a separate structural transaction: the original
O_CREAT is retried through the allocated-leaf insertion path *after* the
promotion is durable. A later create failure therefore does not roll back
an already-successful structural promotion. No splitting or arbitrary
index growth is implied by this path.

Eligibility is deliberately narrow: 512-byte sectors, 4 KiB clusters,
1 KiB FILE records, bounded volumes, no attribute lists or reparse points,
ordinary resident I30 leaf with strict collation and all live references
proved, available pre-initialized MFT slot for the requested file, and a
free candidate cluster. A streaming scan checks every active MFT record,
the MFT bitmap and all physical attribute runs (including named streams,
system metadata, journal, and BadClus); the candidate must have no active
owner, and all touched allocated metadata have exactly their expected
owner. The volume bitmap mapping and selected bit are independently
checked. The directory cannot alias root, journal-anchor, dirty record,
volume bitmap or allocated cluster. Unsupported cases fail closed.

The old resident leaf entries (including terminal entry) are moved without
changing their keys, identities, or order into a fresh sealed INDX block.
The new resident INDEX_ROOT is internal with one terminal child VCN 0;
the named INDEX_ALLOCATION is nonresident with a one-cluster run, and the
named I30 bitmap is resident with exactly bit 0 set. The volume bitmap sets
only the candidate cluster bit. Existing MFT record attributes and
unrelated bytes are preserved. No new timestamp, ACL, native LogFile
recovery or file data changes are introduced by this structural operation.

Journal v3 plan: `[dirty MFT3, new INDX cluster, volume Bitmap block,
parent MFT block]`. Each forward step is durable before the next:
dirty → initialized INDX → reserve volume cluster → publish parent →
COMMITTED → restore dirty → CLEAN. PREPARED rollback reverses publication,
bitmap reservation, and old free-cluster bytes with separate flushes before
restoring the original dirty state. COMMITTED validates all journal
payloads/current bytes and finishes dirty-clear. Recovery reads the old
parent/MFT/volume bitmap through an explicit logged overlay and rederives
the exact mutation from the logged old leaf plus independently validated
free cluster. It does not trust a logged arbitrary physical target. Torn
current bytes must be individually old or new. The journal is custom and
must be recovered by this driver before native mounting; never use on
real or important volumes.

`make index-promote-test` uses private regular synthetic images only,
native ntfs3 fixture generation, actual kernel VFS operations and stock
read-only remounts. The independent Python oracle constructs exact
whole-block NTFS images rather than accepting the Rust mutation as truth.
The pure Rust journal tests include write/flush before/after/torn cuts.

Verified on Arch kernel 7.3.8 in QEMU:
- native prepared 64 MiB image, 5 resident entries, sixth creation
  promoted, total 25 empty entries created; clean Rust reopen and stock
  ntfs3 remount, exact membership/size, exactly one extra volume cluster.
- all 16 real blkdebug write ordinals, each abrupt VM stop, independent
  exact non-journal bytes before/after recovery and native read-only
  verification. Two interrupted reverse-rollbacks and mixed-sector torn
  FILE/INDX/bitmap recovery also recovered byte-for-byte.
- free candidate with a forged active physical DATA owner refused; entire
  image and journal remained unchanged.
- 40/40 complete Rust host tests including 96 pure promotion cut/tear
  cases; complete baseline read-only QEMU guest suite passed and source
  images remained byte-identical.
