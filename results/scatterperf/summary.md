# Raw-only bounded scatter: independent VM evidence

8736564 + tests 3136d21, separate from strict journal and raw contiguous window baseline. Marker-free fixed existing allocated data only; no undo, atomicity or native metadata timestamp parity. 3 independent matched same-VM runs ×3 repetitions, rotating three drivers, synthetic regular-file NTFS clones, QEMU TCG 2vCPU/768MiB CPU6–7. Timing includes pwrite and final fsync for all, O_DSYNC per operation where indicated. Every byte of both custom images equals independently computed final raw image; native file payload exact; all original seeds unchanged.

All 135 raw latency samples retained; independent previous raw window medians from 0e802ab.

| Workload | previous raw window (ms) | sync raw (ms) | scatter raw (ms) | stock ntfs3 (ms) | previous window/scatter | native/scatter |
|---|---:|---:|---:|---:|---:|---:|
| odsync4k64 | 153.517 | 141.181 | 144.474 | 163.978 | 1.06× | 1.14× |
| partial257x128 | 3.018 | 279.759 | 2.957 | 3.551 | 1.02× | 1.20× |
| random4k128 | 19.991 | 297.733 | 8.417 | 8.351 | 2.38× | 0.99× |
| seq4k256 | 17.260 | 598.954 | 15.078 | 9.811 | 1.14× | 0.65× |
| window-random4k256 | 42.722 | 601.730 | 14.652 | 9.336 | 2.92× | 0.64× |

Full-span random buffered+fsync reaches native parity in this bounded synthetic workload; window-random improves ~2.9× over prior own window, sequential modest improvement. Adjacent partial writes and O_DSYNC modestly faster than stock here, which additionally maintains standard metadata, no general native parity claim. Native still faster on sequential/window-random. No outliers omitted.

## Actual raw scatter proof
- All previous 18 marker-free raw durability/mode/error/stress cases plus marker refusal PASS, including actual flush fault after read drained without durability flush and explicit fsync triggered real EIO.
- 12 widely disjoint block writes before abrupt cut: entire raw volume identical, no crossing submits within available 32 slots. Same set +fsync: exact full raw new. 33 distinct slots: first32 may persist old/new-only at exact independent target blocks, 33rd untouched. Actual discontiguous batch write fault: latch EIO and only known old/new target mixtures; independent native RO opens without any undo claim.
- True sparse fixture: two separately allocated islands 1 MiB apart, hole and crossing-hole writes refused, before flush entire raw image identical, fsync exact changes only allocated island bytes, hole zeros and independent native ntfscat full payload. Original fixture SHA unchanged.
- Raw scatter active heap reduced to one128KiB buffer + bounded slots/coverage arrays. Strict deferred journal remains contiguous two128KiB buffers +4KiB scratch. Shared C batch physical bounds/distinctness checks and wait-all, raw slot Rust revalidation and logical cache invalidation; no metadata mutation.
- Broad 40/40 parser/RO/malformed refusal, ordinary sync RW/short-write/fault, data journal actual read/merged errors/undo, strict deferred regression, readstress and compression PASS. No parser panic references, no host device/module/mount.
