# Data-only journal I/O performance

Baseline e920efc (b3ea2f0 + harness only), batch write 1080fb6, final 38bafa5 adds contiguous old-run capture and table CRC32C. All are local experiments; no host filesystem mount or module load. Only newly generated 32MiB regular synthetic images in a private QEMU guest, 2vCPU/768MiB, CPU6–7. Native kernel NTFS3 and Rust operated on separate identical clones in the same VM, alternating driver order. All writes O_DSYNC; custom driver performs four explicit durable barriers per data transaction, native O_DSYNC does not provide the same custom data undo semantics. Do not equate latency or crash guarantees. The timing includes pwrite only; final fsync and independent exact data verification are outside the timed interval for both. Host flush latency had substantial outliers; none omitted.

## Median of 9 samples per final/baseline workload and driver (ms)

| Workload | baseline Rust | baseline native | batch Rust (3 samples) | final Rust | final native | baseline/final Rust |
|---|---:|---:|---:|---:|---:|---:|
| seq128k32 | 647.538 | 93.478 | 496.682 | 461.345 | 89.579 | 1.40× |
| seq16k64 | 664.615 | 178.184 | 545.570 | 697.542 | 177.903 | 0.95× |
| rand4k128 | 1487.636 | 371.725 | 1101.873 | 1479.179 | 367.973 | 1.01× |
| partial257x128 | 1514.395 | 371.953 | 1479.699 | 1498.906 | 374.426 | 1.01× |

All 7 VM benchmark runs passed, including independent ntfscat on both filesystems, precise computed expected bytes, custom journal CLEAN and whole raw Rust image comparison excluding only reserved log. Native data writes remain faster; 128KiB transaction throughput improved 1.4× against original custom journal. No measured improvement on smaller transaction workloads; do not cherry-pick only seq results.

## Safety regression

- 20/20 parser/unit tests, including CRC32C reference equivalence over up to 128KiB, all 8 masks of arbitrary persisted 3-block target writes, complete and torn writes (16 combinations), exact undo.
- Actual journal blkdebug write failures in payload, PREPARED, merged target and CLEAN, plus interrupted rollback on designed mixed non-prefix completion, independent raw comparison and actual native read after recovery. Old-data READ fault before log writes independently proves identity of every raw image byte. All original seeds unchanged.
- Actual resident metadata state machine/fault suite PASS; ordinary overwrite/fault suite PASS with exact short-write prefix preserved. RO smoke and malformed-image refusal PASS. No kernel panic/warning observed except expected injected I/O errors and normal VM diagnostics; parser.o has no unresolved panic symbol.
- Actual fragmented data mapping [(logical 0, physical 202715136, length 65536), (logical 65536, physical 33988608, length 327680)] supports three writes spanning physical run boundary and partial edge blocks, custom reopen and independent native RO, ntfscat and every-byte image verification.
- No claim of native NTFS journal compatibility or real hardware benchmark.
