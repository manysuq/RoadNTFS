# Bounded large-map retain, tail release, and zero truncate (kinds 47/48)

Experimental custom-journal writer only; native read-only default. Existing
strict ordinary ASCII-named singly linked nonresident unnamed DATA, 5–12
physical 4 KiB clusters, 1 KiB FILE records, existing strict resident I30
parent leaf. This extends the lifecycle for files allocated by kind46.
No sparse/compressed/encrypted/listed/ADS or unsupported namespace mutation.
Positive size change within current physical allocation can retain the same
number of clusters or actually release any trailing complete clusters. All
**changed** native volume bitmap bits must occupy a single physical bitmap
block; do not silently retain allocation when a cross-boundary shrink cannot
be proven. A zero truncate releases the entire old allocation only if all
released bits occupy one bitmap block, converts existing DATA to empty
resident, and retains the original inode/FD. `O_TRUNC` supported. Same-count
positive growth/append and shrink expose initialized zeros; normal in-place
overwrite remains the independent existing path. Allocating beyond an already
large physical mapping remains separately unsupported at this milestone.

One transaction with plan `[dirty, N data blocks, volume Bitmap, target FILE,
parent I30 FILE]`, N=5..12 (max 16, 128 KiB old/new heap workspace already
introduced by kind46). For positive size change, retained prefix is exact;
if no physical cluster released, the selected volume bitmap block is a
**read-only immutable witness** and mapping-pairs bytes stay identical. For
tail release the exact retained data is zeroed from new EOF to end of retained
cluster, removed suffix DATA physical blocks remain immutable witnesses.
Full zero truncate treats all data blocks as immutable witnesses. Released
bytes are not wiped and must not be interpreted as secure erase; later
allocation initializes all exposed bytes. The old full physical map, MFT
in-use and allocation bits, exclusive active attribute ownership, target and
parent identities all independently checked. Old/current/new witness bytes
must match exactly, not only checksums, and are never written by transaction
or undo. Old and new data attr instance, SI/FN logical/allocated and duplicate
I30 sizes exact. Cache validates the old physical map before journaling and
new prefix or complete empty resident map after durable readback; existing
FD remains usable, no postcommit buffer allocation.

Forward order: PREPARED, durable dirty marker, retained data and flush,
FILE/parent new mapping and flush, then clear native volume allocation bits
only for released clusters; durable COMMITTED, clear dirty/CLEAN. Undo
reserves old allocation bits first when changed, restores old retained data,
then original FILE/parent mapping; clean. Same-count resize skips physical
bitmap writes in both directions. Zero truncate skips all DATA writes in
both directions. Global metadata ownership audit on exact logged old overlay
before any replay. No separate partial truncate, no optimistic flush removal,
private journal is not native NTFS `$LogFile`.

## Verification

102 runnable combined Rust models/unit tests passing, two prior ignored.
Includes 5/8/12 zero, tail and same-count serial and batched before/after/torn
write/barrier cuts, repeated rollback and changed immutable data or bitmap
witness rejection. Eight fresh actual workloads with stock ntfs3 remount and
exact statfs: same-count shrink/regrow on 5, concurrent two O_APPEND writers on
8 (all 16 atomic tokens once), tail8→2, tail12→6 and12→1, zero5, actual O_TRUNC8,
zero12 followed by same old FD re-promotion and second O_TRUNC. Native raw
mapping/size, exact retained prefix and EOF zero slack, unchanged released
physical witnesses (except the explicitly reallocated group), FILE/FN/I30,
bitmap owner, ntfscat and ntfsfix -n all checked. Native interop, not Windows
certification. All operations on isolated regular disposable QEMU images only,
no host block devices/mounts/modules/system settings/real user files.

Full fresh fault suite passed: 53 actual write failure points, including all
critical forward target writes on the 12-cluster same-count, tail and zero
paths plus 5/8-cluster boundaries. Three actual interrupted rollback and three
mixed old/new physical sector recoveries; whole-volume exact old/new outside
reserved journal bytes. 34 corrupt/dishonest-log/immutable-witness or
active-owner/false-bit refusals, complete SHA unchanged. A valid 256 MiB native
relocation with old data at LCNs292,294..303,33162 spans two physical allocation
bitmap blocks; both tail and zero mount successfully and refuse EOPNOTSUPP
before PREPARED, preserving all named data and full SHA. Evidence in
`results/large-lifecycle-checks.txt` and `results/large-lifecycle-model-tests.txt`.
Run `RNTFS_CPUSET=8-9 python3 scripts/large-life-test.py` with locally valid CPU
affinity. Verified disposable fault phases cleaned individually to limit disk.

Follow-up: kind56 now supports bounded extension beyond the original 5..11 clusters, and kind55 atomically promotes a resident source directly to 2..12 clusters. See [PROMOTE_BULK.md](PROMOTE_BULK.md).
