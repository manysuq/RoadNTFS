# Direct resident-to-multi-cluster promotion and large-map extension (55/56)

Experimental custom-journal writer only; native read-only default. Strict
ordinary ASCII-named, singly linked, unnamed, uncompressed/nonsparse DATA;
4 KiB clusters, 1 KiB FILE records, existing strict resident I30 parent leaf.
Kind55 atomically converts an existing resident FILE (0..512 logical bytes)
straight into 2..12 physical clusters (up to 49152 bytes) for `ftruncate`,
an extending `pwrite` or an actual single `O_APPEND` write. A first large
write to a newly created empty resident FILE takes the same path. There is
no intermediate commit of a one-cluster allocation. Kind56 extends existing
5..11-cluster maps into a larger 6..12-cluster map. The original physical
prefix can be fragmented; the new free suffix must be a contiguous run in
one physical native volume `$Bitmap` block. Kind46 retains its original
1..4-cluster starting-map limits. Small earlier operation kinds unchanged.

Plan `[dirty, N initialized data blocks, volume Bitmap, target FILE, parent
I30 FILE]`, 6..16 physical blocks, 128 KiB old/new heap workspace. All
pre-existing resident bytes or old initialized mapped bytes preserved except
explicit write range; gaps and newly allocated physical slack zeroed even
if former free contents nonzero. Old resident DATA instance remains the
same, with checked mapping pairs, all logical/initialized/allocated sizes,
SI/FN timestamps and parent I30 duplicate metadata. Preflight checks old
inode mapping/resident cache bytes, all bitmap bits and identity of active
physical owners before restricting new allocations to proven free space.
The current operation holds inode and mount lock, preallocates all new and
cache work buffers, invalidates cached pages and verifies the durable
new physical map before cache publication. Existing inode/FD remains valid.

Forward protocol: old/new checksummed payload, PREPARED, durable dirty
marker, all data and flush, reserve bitmap bits and flush, FILE/parent and
flush, COMMITTED, clear dirty/CLEAN. Exact recovery validation uses the
logged old overlay, with source geometry validated by kind before any
writes; undo restores old target/parent mapping before releasing newly
reserved bits, then restores every original physical byte including free
space. A CRC-valid old kind46 header cannot authorize a larger old map
or resident source. Failure after PREPARED latches I/O until remount/recovery.
No native NTFS `$LogFile` claim, no production or Windows certification.

## Verification

106 runnable combined Rust models/unit tests pass; two prior ignored.
Includes before/after/torn write/barrier cuts in serial and batched-payload
models for both new kinds, repeated undo, strict kind ranges, and bounds.

Fresh real guest suite completed exit 0. Ten successful workloads: direct
resident→2 ftruncate, resident→5 actual append and extending pwrite, first
large write to a newly created file→8, resident→11 and→12 pwrite, and
5→8 pwrite, fragmented 8→12 append and pwrite, 11→12 ftruncate. Actual live
FD/inode identity, oversize refusal, exact initialized data and stale free
physical bytes, stock ntfs3 remount/statfs, independent raw owner/bitmap and
runlist/FN/I30, ntfscat, ntfsfix -n all agree. The previous narrow guest test
expected a resident write past one cluster to fail; its limit was updated to
49153 before the complete fresh verified run.

44 actual live failure points (42 exact whole-volume rollback/finalization
checks plus 2 failed PREPARED publications). Two interrupted rollback and
two synthetic mixed old/new physical sector cases. 28 corrupt/dishonest-log,
forged kind, false bitmap bit or physical owner aliases refused untouched
(full SHA identical). Verified temporary phases removed after proof to
minimize disk. Tests run only on private regular QEMU images on Arch kernel
7.3.8, not host devices/mounts/modules/real user files. Reproduce with
`RNTFS_CPUSET=8-9 python3 scripts/promote-test.py` with locally valid affinity.
Evidence: `results/promote-bulk-checks.txt`, `results/promote-model-tests.txt`.
