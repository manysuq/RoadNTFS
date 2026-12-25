# Experimental direct-root allocated I30 leaf split (journal kind 18)

This structural transaction extends the one-leaf promotion experiment.
A bounded ordinary create whose allocated I30 leaf has insufficient
space may split that leaf if it is directly below a resident root.
Only a plain existing non-root directory with validated depth-one
tree, complete initialized allocation, resident bitmap, no holes,
4 KiB clusters/INDX, 512-byte sectors and 1 KiB FILE records is allowed.
No index height growth, nonresident bitmap growth, arbitrary index
allocation, root-directory update, attr-list layout, or MFT growth.

The entire old tree and live FILE_NAME references must pass ordered
validation, every index bitmap bit must be visited exactly once and all
leaves must have equal depth. Only a genuinely full routed leaf qualifies.
A deterministic byte-balanced median moves its exact FILE_NAME key and
file reference to the parent separator. Both resulting leaves remain
nonempty and each fits any subsequently supported create name. The old
leaf remains the left child; the new leaf receives the old upper-bound
separator/terminal's child pointer. The existing upper-bound key stays
in the parent. The median must be a name accepted by the current bounded
ASCII namespace so recovery can independently re-route it.

Exactly one additional cluster is allocated. The resident I30 bitmap
sets the append VCN, the existing nonresident stream appends one runlist
pair with the correct signed delta from the previous run's starting LCN
(including negative deltas), and all allocation/data/initialized sizes
are advanced equally. The parent MFT must have room for the enlarged
root and mapping pairs; no splitting or growing that root. There is a
conservative limit of 8 leaves, typically the 1 KiB FILE record space
limits it more strongly. Existing MFT records, file contents and
unrelated index/metadata bytes are not changed.

The exact same global streaming physical ownership proof as kind 17
is required, additionally proving the existing INDX cluster belongs
exclusively to this directory's named index allocation. Candidate
must have no active physical owner and a clear volume bitmap bit;
old leaf, dirty, parent and bitmap blocks must be allocated and uniquely
owned. All plan blocks are distinct and excluded from root/journal
anchor/journal storage and inappropriate MFT locations.

Journal v3 plan: `[dirty MFT3, new INDX, volume Bitmap,
old INDX, parent FILE block]`. Each forward target is flushed before
proceeding: dirty -> new leaf -> reserve volume bitmap -> shrink old leaf
-> publish parent -> COMMITTED -> restore dirty -> CLEAN. PREPARED
rollback restores parent -> old leaf -> volume bitmap -> free cluster's old
contents, each with a separate durable barrier, then dirty->CLEAN.
The mount mutex excludes concurrent namespace readers during transactions as in
the existing journal-only design; no native mount before custom recovery.
Recovery uses both exact logged images and an old-block overlay; it
independently re-routes the median key as a live FILE_NAME reference to
the old leaf and re-derives the exact tree/bitmap/runlist mutation.
Unknown current bytes are rejected, rather than replaying arbitrary logs.
A successful split is durable separately from its triggering create.

The experimental writer still refuses mutation of keys in internal
separators (such as resize/rename/unlink of the promoted median), and
cannot split a deeper tree or expand a full resident internal root.
Never use this prototype on real or important data.

`make index-split-test` constructs private synthetic NTFS files,
actual kernel guest operations, stock ntfs3 remount, independent
whole-block NTFS image construction and injected crash/failure checks.

Verified on actual Arch 7.3.8 QEMU guests:
- 100 entries: initial promotion, two append-side splits, then a
  nonterminal left-child split, four allocated leaves. Exact Rust
  clean reopen and native ntfs3 remount all entries.
- Independent high-LCN relocated synthetic old leaf forces a negative
  signed runlist delta (420 -> 292), actual create and native remount,
  then PREPARED crash and independently reconstructed exact rollback.
- All 19 serial write ordinals with actual blkdebug EIO and abrupt guest
  process stop. Exact independent whole-image state and recovery,
  plus 3 interruptions of reverse rollback and mixed-sector torn FILE,
  old/new INDX and bitmap rollback.
- Active crosslink to free candidate and active crosslink to old leaf
  both refused; entire image and journal byte-identical.
- Full Rust suite 41/41 including 108 additional model cut/tear cases;
  baseline read-only QEMU suite and hashes PASS. No undefined panic
  or unwrap-failure symbols in kernel parser object.
