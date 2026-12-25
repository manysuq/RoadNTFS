# Atomic closed last-link deletion (KIND35)

Experimental custom-journal writer only; native read-only mount remains the
default. Closed, singly linked, ordinary ASCII-named regular file with one
unnamed nonresident uncompressed, nonsparse DATA attribute, exactly 1–3
physical 4 KiB clusters, 1 KiB FILE records and a strict resident I30 parent
leaf. All released native allocation bits must occupy one physical volume
`$Bitmap` block. Four-cluster delete would exceed the eight-block transaction
cap and is intentionally refused, not truncated in a separate transaction.
Other unsupported namespace/attribute/geometry layouts fail closed.
Open files return EBUSY and their original name and bytes remain intact.

One transaction removes the exact parent I30 duplicate key, retires the
FILE record (clear in-use/link count, bump nonzero sequence, preserve inactive
attribute bytes), clears the native `$MFT::$BITMAP` bit and the volume
`$Bitmap` bits. Mapping is never published while free: the full old physical
map, target and parent identity, native bitmap state, and unique owner of each
physical block are proved. The ownership scan compares all initialized MFT
record in-use flags with the old MFT bitmap, detects every active overlapping
attribute run including named streams and native metadata, and confirms the
exact touched physical MFT data, MFT allocation bitmap and volume bitmap owner.
The old-overlay MFT bitmap is essential during recovery after FILE and MFT
bit have already been cleared. The old native data clusters are immutable
witnesses, never written in the transaction or undo. This is not secure erase;
subsequent allocation zeros all exposed bytes.

Plan `[dirty FILE, resident parent I30 FILE, target FILE, MFT bitmap,
volume bitmap, N data witnesses]` requires N+5 blocks, max eight, i.e. 64 KiB
old/new recovery workspace. PREPARED and dirty durable before removing the
name, then the parent removal, FILE retirement, MFT allocation bit clear,
and volume allocation bits clear are each separate durable phases. COMMITTED
then clear dirty and CLEAN. Undo reserves the old volume bits before MFT bit,
restores exact target mapping then parent reference, then clear dirty/CLEAN.
No separate truncate, no optimistic allocation reuse, no open unlink. Every
new block is independently reconstructed from logged exact old blocks; live
bytes must match old/new (witnesses must match both exactly). After commit a
readback of the retired FILE is checked before the dynamic cached run map is
invalidated in place. VFS locks prevent an open/data read racing physical
release; the retired FILE number cannot be reused in the same mount.

## Evidence

73/73 host model tests passing, including all 1/2/3 forward serial/batched
before/after/torn write/barrier cuts, repeated interrupted rollback, and
changed witness rejection. Actual guest four success workloads: 1/2/3-cluster
closed deletion, open FD refusal preserving exact old bytes, native statfs
exactly N clusters released, stock ntfs3 remount and independent native/raw
FILE, sequence, I30, MFT bitmap and volume bitmap/owner verification. A fourth
workload creates a new file in the same mount, never reuses retired FILE,
then allocates formerly released LCN 292; gap/slack zeroed, other released
294/296 witnesses verified unchanged. Independent
`ntfscat` and `ntfsfix -n` pass (not Windows certification).

Full fault suite: 13 distinct actual live write failures and one interrupted
rollback; exact whole-volume rollback/finalization outside reserved journal
bytes for all stages, including commit boundary for one/two and all critical
writes for three clusters. 15 actual dishonest CRC-valid log, changed live
witness, old/pending MFT/volume bitmap and data run alias, and false allocation
bit fixtures refused byte-identically. Valid multi-bitmap geometry also
refused without changing the existing name or data. No host block devices,
mounts, modules, system settings or real file data touched. All QEMU images
are regular, disposable, independently generated synthetic files. The private
journal is not native NTFS `$LogFile`.

Run: `RNTFS_CPUSET=8-9 python3 scripts/unlink-many-test.py` with suitable local
CPU affinity (can omit the variable), see `results/unlink-many-suite-checks.txt`
and `results/unlink-many-model-tests.txt`.
