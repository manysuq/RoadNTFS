# Local kind57: atomic closed ordinary large nonresident last-link unlink

Experimental local branch from verified grouped-audit `f0dd109`. Extends
only the existing resident-I30-parent closed-file deletion: 1..3 clusters
continue as legacy kind35, **4..11** clusters use local kind57. Native 4 KiB
clusters, 1 KiB FILE records, existing strict ASCII-named single-link FILE
with unnamed fully initialized, nonsparse, uncompressed DATA. All released
physical LCNs may be fragmented but their volume allocation bits must occupy
one physical native `$Bitmap` block. Exact canonical resident stock POSIX
UID/GID/regular-mode EA tuple is recognized for the new closed whole-FILE
kind only (same strict validator already used by prior indexed deletion).
No arbitrary EA mutation, hardlink/open unlink, sparse/ADS/encryption or
larger allocated-I30 deletion here. A valid 12-cluster source is explicitly
unsupported because the old/new witness plan would require 17 blocks; no
journal workspace/format bound changed. No partial truncate then later
unlink. No secure-erase claim: deleted physical bytes remain unchanged and
future allocation initializes them before exposure.

**Local kind ID 57** is reserved only in this isolated branch. Reconcile
with any other independent branches before integration; it may conflict
with IDs elsewhere. Do not mount real/user volumes with this prototype.
Old kinds35 and43 retain exact prior header-count bounds. Unknown pending
kind57 must fail closed in older modules, not fall back to old clean state.
No native NTFS `$LogFile` writer or Windows certification claim.

Plan `[dirty, parent I30 FILE, victim FILE, native MFT bitmap, volume
Bitmap, N immutable DATA witnesses]`, N=4..11, total 9..16 physical blocks.
Uses existing 128 KiB old/new heap recovery workspace, existing private
journal and serial forward/undo protocol. The new kind does not opt into
extra allocation batching or modify fsync/initialization. Before mutation,
closed VFS and mount locks, exact live/cache map, single FILE_NAME and
record identity, all native MFT/data allocation bits, every claimed data
owner, bitmap/MFT physical owner and journal exclusion checked; aligned
physical old data pictures captured. Forward order: complete old/new log
payload and PREPARED, durable dirty marker, remove exact parent name entry,
retire FILE/advance sequence, clear native MFT in-use bit, clear all native
volume bits; individual metadata durability barriers preserved; COMMITTED,
clear dirty/CLEAN. Immutable DATA witnesses are never written in live or
undo. Undo reserves volume bits first, then MFT bit, restores original FILE
mapping and parent reference. Recovery independently reconstructs exact
old/new plan and immutable pictures using old overlay and global metadata
ownership proof; no unchecked CRC-only acceptance. Postcommit FILE
readback precedes tombstoning cached map; same-mount inode retirement
prevents stale reference reuse; ambiguous IO latches writes/read errors
until recovery. Existing narrow writer and RO default unchanged.

## Verification on disposable QEMU images only

Arch 7.3.8 guest, independent stock `ntfs3` and `ntfscat`/`ntfsfix -n`
checks, exact raw header/index/FILE/MFT/volume bitmap reconstruction and
full-byte comparisons outside the private journal. The native source at
eight clusters includes the exact stock POSIX EA tuple. The eleven-cluster
source has actual separate physical runs `[292,294..303]`. Valid deletion
at 4, 5, 8 and 11 clusters, open-FD `EBUSY`, same-mount inode retirement
and reuse with fresh initialized data. Valid 12-cluster source and a
256 MiB native volume with the last extent relocated to a different
bitmap block both mount, return `EOPNOTSUPP`, and have unchanged full SHA.

Fresh checked-overflow Rust models: **111 passed, 2 prior ignored**. Fresh
Kbuild and full guest suite exit zero: **20 actual transaction cuts + 2
PREPARED publication failures**, two interrupted undo sequences and two
mixed-sector old/new recovery cases spanning all five mutable blocks.
**37 malformed/forged pictures** (including wrong-type native EA, both
bitmaps, touched MFT or data aliases, CRC-correct dishonest last witness,
legacy-kind count forgery) refused with full SHA unchanged.

The first real pending-recovery run exposed a kernel stack guard panic
in the deep bitmap/runlist decoding chain, although live unlink smoke
had succeeded. The fix separates placement and audit calls so large
bitmap runlists are not simultaneously retained in the recovery frame;
header/placement are passed by reference. In the actual Kbuild object
`objdump` shows the recovery local frame 3944→1384 bytes and the audit
helper 504→1784 bytes, a combined reduction of 1280 bytes (callee-saved
registers excluded). The untouched original failing pending image was
cloned again; the fixed guest actually recovered, stock ntfs3 remounted,
and every byte outside the journal matched the original. The entire
full sweep then passed on fresh images. This is measured x86_64 stack
usage on this build, not a proof for every kernel/compiler configuration.
See `results/unlink-large57-stack-regression.txt`,
`results/unlink-large57-checks.txt`, and `results/unlink-large57-model-tests.txt`.

Fresh regressions on this exact change: existing kind35 full old 1..3
cluster fault/refusal suite (`--skip-wide`) and existing kind43 indexed
1/2-cluster native/raw smoke both exit zero. The earlier isolated
kind35/43 valid 256 MiB multi-bitmap refusal evidence remains documented.
See `results/unlink-large57-legacy-regressions.txt`.
