# Marker-free raw buffered window: independent VM evidence

Separate explicit data-only mode (732fb97, tests 9b28d06), no custom journal or atomic/undo guarantees; readonly default, original sync overwrite and strict journal/deferred remain separate. Existing allocated nonresident data only, no timestamp/metadata parity claim with stock NTFS3. 3 independent matched same-guest QEMU TCG runs ×3 repetitions, rotating 3 driver order, identical synthetic regular file clones, 2vCPU/768MiB CPU6–7. Timing includes buffered pwrite plus final fsync for all; O_DSYNC per-request additionally for final workload. Every raw custom image byte and native payload exactly expected, original seeds unchanged.

All 135 raw latency samples retained.

| Workload | sync raw (ms) | buffered raw (ms) | stock ntfs3 (ms) | own sync/buffered | native/buffered |
|---|---:|---:|---:|---:|---:|
| odsync4k64 | 141.824 | 153.517 | 159.956 | 0.92× | 1.04× |
| partial257x128 | 281.851 | 3.018 | 3.357 | 93.39× | 1.11× |
| random4k128 | 286.318 | 19.991 | 8.272 | 14.32× | 0.41× |
| seq4k256 | 591.306 | 17.260 | 9.859 | 34.26× | 0.57× |
| window-random4k256 | 650.341 | 42.722 | 8.702 | 15.22× | 0.20× |

Raw buffering dramatically improves own synchronous prototype. Partial adjacent writes narrowly faster than native in this specific VM; O_DSYNC near parity, not a robust general win. Other workloads native still faster, wider random gaps and repeated window copies are optimization opportunities. The native driver updates standard NTFS metadata and has much broader functionality, so no equivalence beyond measured data durability cadence.

## Actual raw crash/error/visibility
- 18 independently raw-verified modes + reserved marker refusal. Explicit mode conflicts/RO/no silent shared superblock switch, unsupported metadata modifications and no direct/mmap/splice/NOWAIT; cut before flush and close alone exact entire image identity. Read/crossing may submit unsynced data; only exact old/new mixtures at known planned target bytes allowed, all outside bytes exact. Successful fsync/syncfs/umount/O_DSYNC/RWF_DSYNC/synchronous mount, tail/slack and four concurrent writers all exact.
- Actual blkdebug flush_to_disk fault armed only after first target WRITE. Read drained buffer and returned exact data without hitting durability flush. Explicit fsync then reached injected hardware flush error, write/read/syncfs latched EIO. Actual target WRITE failure similarly permitted only planned target mixtures. Native NTFS3 RO mount independently confirmed readable original layout/files after errors/unsynced drain; no undo guarantee. Actual stage RMW read error returns synchronously and prior accepted pending bytes still committed successfully.
- 40/40 parser/RO/malformed smoke, ordinary RW short-write/fault, data journal read/merged errors/undo, strict deferred regression, readstress and compression suites all PASS. No parser panic references, no host devices/mounts/modules.
