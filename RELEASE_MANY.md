# Bounded multi-cluster truncate and physical release (kinds 29/30)

Experimental journal-only; read-only remains the default. Ordinary unnamed,
plain nonresident DATA, singly named regular files with exactly 2–4 allocated
4 KiB clusters. All released native `$Bitmap` bits must reside in the same
physical 4 KiB bitmap block. The parser must prove the whole old map and
exclusive ownership of each data, touched MFT and bitmap physical block.
Ambiguous allocation, unsupported attributes/mapping or geometry is rejected
before PREPARED and does not poison the mount. No separate fallback that
silently retains clusters on a cross-boundary shrink. No real device use.

* Kind 29: truncate to zero, including `O_TRUNC`, converts the existing FILE
  record's DATA instance to empty resident storage, clears all 2–4 allocated
  native bits, updates SI/FN/resident I30 metadata, preserves the inode and
  existing FD. Reallocation through the old FD is supported and zeros gaps.
* Kind 30: positive shrink crossing one or more complete cluster boundaries
  actually releases the corresponding physical suffix. Retained DATA has a
  canonical contiguous or signed fragmented mapping; initialized size and
  FN/I30 logical/allocated duplicates match. Zero the retained EOF slack before
  removing the mapping and clear the released bits last. Same-allocation-count
  resize remains kind 20. Both use a maximum eight-block plan, i.e. 64 KiB of
  journal old/new workspace; released physical bytes are immutable witnesses.
  They are not wiped and must not be interpreted as secure erase. Future
  allocation initializes all bytes before exposing them.

## Ordered durability and independent recovery

29 plan: `[dirty, target FILE, parent I30, volume Bitmap, N data witnesses]`.
Forward: publish PREPARED, dirty barrier, target+parent barrier, clear volume
bits barrier, publish COMMITTED, clear dirty, CLEAN. Undo: reserve all old
volume bits first, restore target/parent mapping, clear dirty, CLEAN. Witness
old/new/live bytes must be identical and are never written.

30 plan: `[dirty, N data blocks, volume Bitmap, target FILE, parent I30]`.
Forward: dirty, changed retained data, target/parent, released bitmap bits,
COMMITTED/dirty-clean/CLEAN, with durability barriers between those phases.
Undo: reserve all released bits, restore retained data, restore target/parent
mapping and clean. Old overlay reconstructs the exact prior MFT/volume bitmap
state even after partial physical writes or repeated failed recovery. All
new blocks, including the bitmap's unrelated bits and old released bytes,
are independently reconstructed from logged old data and validated before
replay. Committed target data must match. Cache publication validates the old
and new map against the committed metadata, with preallocated storage and
no stale physical suffix. The experimental private journal is not native
NTFS `$LogFile`; stock interoperability is checked only after clean recovery.

## Verification

70/70 model tests passing, including all 2/3/4 full and tail cluster counts,
serial and batched journal write/cut/tear points and interrupted undo;
immutable witness writes forbidden and changed live witness rejected.
Full guest suite: 7 successful actual workloads, native statfs exact freed
cluster count, Rust reopen plus stock NTFS3 RO remount, independent `ntfscat`,
`ntfsfix -n`, native raw FILE/FN/I30/data/bitmap oracle. Real QEMU fault
injection 26 live cuts plus two second interrupted recoveries, full-volume
byte-exact rollback/finalization outside reserved journal, including every
critical N4 target write and branch boundaries on N2/N3. 18 distinct malformed
bitmap, alias, or CRC-valid unequal-log/witness tests safely refused; both
valid cross-bitmap zero and tail cases returned EOPNOTSUPP with complete
image SHA unchanged. Native four-cluster fragmented sequence 292,294,296,293
released the last two clusters while retaining the first two exactly.
No host mounts or system changes; sparse regular disposable image copies
only. Linux stock NTFS3 and native parser checks are not Windows certification.

Run: `RNTFS_CPUSET=8-9 python3 scripts/release-test.py` (choose a local valid
CPU set; all fixtures private). See `results/release-suite-checks.txt` and
`results/release-model-tests.txt`. Previous same-count resize regression (including 2-cluster full faults and
3/4-cluster committed/old recovery), single-free actual smoke, and all 12
preflight/pending touched-MFT ownership alias tests also PASS. See
`results/release-prior-regression.txt`.
